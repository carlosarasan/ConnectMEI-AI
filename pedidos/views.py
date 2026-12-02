from django.contrib import messages
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from busca.servicos import flags_escolha
from catalogo.models import Oferta
from contas.decorators import comerciante_required, fornecedor_required
from grafo.algoritmos import PERFIS

PERFIS_VALIDOS = set(PERFIS) | {"ia"}

from . import servicos
from .carrinho import Carrinho
from .forms import AvaliacaoForm, CheckoutForm
from .models import Pedido


def _voltar(request, padrao="pedidos:carrinho"):
    nxt = request.POST.get("next")
    return redirect(nxt) if nxt and nxt.startswith("/") and not nxt.startswith("//") else redirect(padrao)


# ------------------------------------------------------------------ carrinho
@comerciante_required
def ver_carrinho(request):
    car = Carrinho(request)
    itens = car.itens()
    return render(request, "pedidos/carrinho.html", {"itens": itens, "total": car.total(itens)})


@comerciante_required
@require_POST
def adicionar(request):
    oferta = get_object_or_404(Oferta, pk=request.POST.get("oferta"), ativa=True)
    try:
        q = max(1, int(request.POST.get("quantidade", oferta.pedido_minimo)))
    except ValueError:
        q = oferta.pedido_minimo
    perfil = request.POST.get("perfil") if request.POST.get("perfil") in PERFIS_VALIDOS else "padrao"

    def numero(nome, tipo):
        try:
            v = tipo(request.POST.get(nome))
            return v if v > 0 else None
        except (TypeError, ValueError):
            return None

    pmax, tmax = numero("preco_max", float), numero("prazo_max", int)
    barato, rapido, _, _ = flags_escolha(oferta, request.user.perfil.regiao_id, q, pmax, tmax)
    Carrinho(request).adicionar(oferta, q, barato=barato, rapido=rapido, perfil=perfil, somar=False,
                                pmax=pmax, tmax=tmax)
    messages.success(request, f"{q} × {oferta.produto} de {oferta.fornecedor} no carrinho.")
    return _voltar(request)


@comerciante_required
@require_POST
def atualizar(request):
    car = Carrinho(request)
    for k, v in request.POST.items():
        if k.startswith("q_"):
            try:
                car.definir(int(k[2:]), int(v or 0))
            except ValueError:
                pass
    if "remover" in request.POST:
        car.remover(request.POST["remover"])
    messages.info(request, "Carrinho atualizado.")
    return redirect("pedidos:carrinho")


@comerciante_required
@require_POST
def comprar_de_novo(request, pk):
    """Botão "comprar de novo" (RF18): monta o carrinho com o último pedido."""
    pedido = get_object_or_404(Pedido, pk=pk, comerciante=request.user.perfil)
    car = Carrinho(request)
    adicionados = 0
    for item in pedido.itens.select_related("oferta"):
        o = item.oferta
        if o.ativa and o.estoque >= item.quantidade:
            barato, rapido, _, _ = flags_escolha(o, request.user.perfil.regiao_id, item.quantidade)
            car.adicionar(o, item.quantidade, barato=barato, rapido=rapido, perfil=pedido.perfil_usado, somar=False)
            adicionados += 1
    if adicionados:
        messages.success(request, "Carrinho montado com o seu último pedido. Confira e finalize.")
    else:
        messages.warning(request, "As ofertas do último pedido não estão mais disponíveis. Faça uma nova busca.")
    return redirect("pedidos:carrinho")


# ------------------------------------------------------------------ checkout
@comerciante_required
def checkout(request):
    car = Carrinho(request)
    itens = car.itens()
    if not itens:
        messages.info(request, "Seu carrinho está vazio.")
        return redirect("busca:buscar")
    perfil = request.user.perfil
    form = CheckoutForm(request.POST or None,
                        initial={"endereco_entrega": f"{perfil.nome_negocio} – {perfil.regiao}"})
    if request.method == "POST" and form.is_valid():
        try:
            pedidos = servicos.finalizar_compra(perfil, car.dados, form.cleaned_data["endereco_entrega"],
                                                form.cleaned_data["pagamento"])
        except servicos.ErroCompra as e:
            messages.error(request, str(e))
            return redirect("pedidos:carrinho")
        tarefas = {d["tarefa"] for d in car.dados.values() if d.get("tarefa")}
        if tarefas:
            from agente.servicos import marcar_executadas
            marcar_executadas(perfil, tarefas, pedidos)
        car.limpar()
        nums = ", ".join(f"#{p.pk}" for p in pedidos)
        messages.success(request, f"Pagamento simulado aprovado! Pedido(s) {nums} criado(s). Nenhuma cobrança real foi feita.")
        return redirect("pedidos:meus")
    return render(request, "pedidos/checkout.html", {"form": form, "itens": itens, "total": car.total(itens)})


# ------------------------------------------------------------------ comerciante
@comerciante_required
def meus_pedidos(request):
    pedidos = (Pedido.objects.filter(comerciante=request.user.perfil)
               .select_related("fornecedor__regiao", "avaliacao").prefetch_related("itens__oferta__produto"))
    return render(request, "pedidos/meus.html", {"pedidos": pedidos})


@comerciante_required
def avaliar(request, pk):
    pedido = get_object_or_404(Pedido, pk=pk, comerciante=request.user.perfil)
    if not pedido.pode_avaliar:
        messages.warning(request, "Só é possível avaliar pedidos entregues e ainda não avaliados.")
        return redirect("pedidos:meus")
    form = AvaliacaoForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        servicos.avaliar(pedido, form.cleaned_data["nota"], form.cleaned_data["comentario"])
        messages.success(request, "Obrigado! Avaliação registrada. Ela ajuda outras lojas a escolher e melhora as sugestões para você.")
        return redirect("pedidos:meus")
    return render(request, "pedidos/avaliar.html", {"form": form, "pedido": pedido})


@comerciante_required
@require_POST
def cancelar_meu(request, pk):
    pedido = get_object_or_404(Pedido, pk=pk, comerciante=request.user.perfil)
    try:
        servicos.cancelar(pedido)
        messages.info(request, f"Pedido #{pedido.pk} cancelado e estoque devolvido.")
    except servicos.ErroCompra as e:
        messages.error(request, str(e))
    return redirect("pedidos:meus")


# ------------------------------------------------------------------ fornecedor
@fornecedor_required
def recebidos(request):
    status = request.GET.get("status", "")
    pedidos = (Pedido.objects.filter(fornecedor=request.user.perfil)
               .select_related("comerciante__regiao", "avaliacao").prefetch_related("itens__oferta__produto"))
    if status:
        pedidos = pedidos.filter(status=status)
    return render(request, "pedidos/recebidos.html", {"pedidos": pedidos, "status": status, "STATUS": Pedido.STATUS})


@fornecedor_required
@require_POST
def avancar(request, pk):
    pedido = get_object_or_404(Pedido, pk=pk, fornecedor=request.user.perfil)
    try:
        if request.POST.get("acao") == "recusar":
            servicos.cancelar(pedido)
            messages.info(request, f"Pedido #{pedido.pk} recusado; estoque devolvido.")
        else:
            servicos.avancar_status(pedido)
            messages.success(request, f"Pedido #{pedido.pk} agora está: {pedido.get_status_display()}.")
    except servicos.ErroCompra as e:
        messages.error(request, str(e))
    return _voltar(request, "pedidos:recebidos")
