from django.contrib import messages
from django.core.paginator import Paginator
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.views.decorators.http import require_POST

from contas.decorators import comerciante_required
from pedidos.carrinho import Carrinho

from . import llm
from . import servicos as s
from .conversa import SUGESTOES, responder
from .forms import EstoqueForm, RegraProdutoForm, RegrasForm
from .models import EstoqueInformado, MensagemAgente, RegistroAcao, RegraProduto, TarefaAgente
from .planejador import ciclo


def _contexto_tarefa(t):
    itens = t.dados.get("itens", [])
    return {"t": t, "itens": itens, "total": s.total_tarefa(t)}


@comerciante_required
def painel(request):
    c = request.user.perfil
    try:
        ciclo(c)
    except Exception as e:  # o painel nunca pode cair por causa do ciclo automático
        s.registrar(c, RegistroAcao.SISTEMA, "erro_ciclo", f"Falha na verificação automática: {e}"[:300])
    abertas = TarefaAgente.objects.filter(comerciante=c, status__in=TarefaAgente.ABERTAS)
    cfg = llm.configuracao()
    return render(request, "agente/painel.html", {
        "abertas": abertas, "propostas": [_contexto_tarefa(t) for t in abertas],
        "recentes": TarefaAgente.objects.filter(comerciante=c).exclude(status__in=TarefaAgente.ABERTAS)[:5],
        "mensagens": list(MensagemAgente.objects.filter(comerciante=c).select_related("tarefa")
                          .order_by("-criado_em", "-pk")[:20])[::-1],
        "sugestoes": SUGESTOES, "motor": cfg["nome"] if cfg else None,
        "regras": s.regras(c), "resumo_regras": s.resumo_regras(c),
        "regras_form": RegrasForm(instance=s.regras(c)), "regra_produto_form": RegraProdutoForm(),
        "regras_produto": RegraProduto.objects.filter(comerciante=c).select_related("produto"),
        "estoque": s.estoque(c), "estoque_form": EstoqueForm(),
        "atividade": RegistroAcao.objects.filter(comerciante=c).exclude(acao__startswith="ferramenta:")[:6],
    })


@comerciante_required
@require_POST
def verificar(request):
    novas = ciclo(request.user.perfil, forcar=True)
    if novas:
        messages.success(request, f"Verificação concluída: {len(novas)} nova(s) sugestão(ões).")
    else:
        messages.info(request, "Verificação concluída: nada novo por enquanto.")
    return redirect("agente:painel")


@comerciante_required
@require_POST
def mensagem(request):
    c = request.user.perfil
    texto = request.POST.get("texto", "").strip()
    ajax = request.headers.get("x-requested-with") == "fetch"
    if not texto:
        if ajax:
            return JsonResponse({"erro": "Escreva uma mensagem."}, status=400)
        return redirect("agente:painel")
    resp = responder(c, texto)
    if ajax:
        usuario = MensagemAgente.objects.filter(comerciante=c, papel=MensagemAgente.USUARIO).order_by("-pk").first()
        html = render_to_string("agente/_mensagem.html", {"m": usuario}, request) + \
            render_to_string("agente/_mensagem.html", {"m": resp}, request)
        return JsonResponse({"html": html, "tarefa": resp.tarefa_id})
    return redirect(reverse("agente:painel") + "#conversa")


@comerciante_required
@require_POST
def limpar_conversa(request):
    MensagemAgente.objects.filter(comerciante=request.user.perfil).delete()
    messages.info(request, "Conversa apagada. Suas regras e o histórico de ações foram mantidos.")
    return redirect("agente:painel")


@comerciante_required
@require_POST
def aprovar(request, pk):
    t = get_object_or_404(TarefaAgente, pk=pk, comerciante=request.user.perfil)
    quantidades = {k[2:]: v for k, v in request.POST.items() if k.startswith("q_")}
    try:
        quantidades = {k: int(v) for k, v in quantidades.items()}
        s.aprovar(t, Carrinho(request), quantidades)
    except ValueError:
        messages.error(request, "Quantidade inválida.")
        return redirect("agente:painel")
    except s.ErroAprovacao as e:
        messages.error(request, f"Não foi possível aprovar: {e}")
        return redirect("agente:painel")
    messages.success(request, "Sugestão aprovada e itens no carrinho. Confira e confirme o pagamento para "
                              "criar o pedido – o agente nunca paga sozinho.")
    return redirect("pedidos:checkout")


@comerciante_required
@require_POST
def descartar(request, pk):
    t = get_object_or_404(TarefaAgente, pk=pk, comerciante=request.user.perfil)
    try:
        s.descartar(t, request.POST.get("motivo", "")[:120])
        if t.tipo == TarefaAgente.ATRASO:
            messages.info(request, "Aviso dispensado.")
        else:
            messages.info(request, "Sugestão descartada. Não vou repeti-la pelos próximos 7 dias.")
    except s.ErroAprovacao as e:
        messages.error(request, str(e))
    return redirect("agente:painel")


@comerciante_required
@require_POST
def regras(request):
    c = request.user.perfil
    form = RegrasForm(request.POST, instance=s.regras(c))
    if form.is_valid():
        form.save()
        s.registrar(c, RegistroAcao.USUARIO, "regra", "Atualizou as regras: " + ("; ".join(s.resumo_regras(c)) or "sem limites"))
        messages.success(request, "Regras salvas. O agente vai segui-las em todas as próximas sugestões.")
    else:
        messages.error(request, "Confira os campos das regras: " + "; ".join(
            f"{form.fields[k].label}: {v[0]}" for k, v in form.errors.items()))
    return redirect(reverse("agente:painel") + "#regras")


@comerciante_required
@require_POST
def regra_produto(request):
    c = request.user.perfil
    form = RegraProdutoForm(request.POST)
    if form.is_valid():
        d = form.cleaned_data
        RegraProduto.objects.update_or_create(comerciante=c, produto=d["produto"], defaults={"preco_max": d["preco_max"]})
        s.registrar(c, RegistroAcao.USUARIO, "regra", f"Limite de preço: {d['produto']} até R$ {d['preco_max']}.")
        messages.success(request, f"Limite salvo para {d['produto']}.")
    else:
        messages.error(request, "Escolha o produto e um preço válido.")
    return redirect(reverse("agente:painel") + "#regras")


@comerciante_required
@require_POST
def remover_regra_produto(request, pk):
    c = request.user.perfil
    rp = get_object_or_404(RegraProduto, pk=pk, comerciante=c)
    s.registrar(c, RegistroAcao.USUARIO, "regra", f"Removeu o limite de preço de {rp.produto}.")
    rp.delete()
    messages.info(request, "Limite removido.")
    return redirect(reverse("agente:painel") + "#regras")


@comerciante_required
@require_POST
def informar_estoque(request):
    c = request.user.perfil
    form = EstoqueForm(request.POST)
    if form.is_valid():
        d = form.cleaned_data
        EstoqueInformado.objects.create(comerciante=c, produto=d["produto"], quantidade=d["quantidade"])
        s.registrar(c, RegistroAcao.USUARIO, "estoque", f"Informou estoque de {d['produto']}: {d['quantidade']} un.")
        ciclo(c, forcar=True)
        messages.success(request, f"Estoque de {d['produto']} atualizado. As previsões foram recalculadas.")
    else:
        messages.error(request, "Informe o produto e uma quantidade válida.")
    return redirect("agente:painel")


@comerciante_required
def historico(request):
    c = request.user.perfil
    qs = RegistroAcao.objects.filter(comerciante=c).select_related("tarefa")
    ator = request.GET.get("ator")
    if ator in dict(RegistroAcao.ATORES):
        qs = qs.filter(ator=ator)
    if request.GET.get("consultas") != "1":
        qs = qs.exclude(acao__startswith="ferramenta:")
    pagina = Paginator(qs, 25).get_page(request.GET.get("p"))
    return render(request, "agente/historico.html", {"pagina": pagina, "ator": ator, "atores": RegistroAcao.ATORES,
                                                     "consultas": request.GET.get("consultas") == "1"})
