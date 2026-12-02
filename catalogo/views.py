from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import get_object_or_404, redirect, render

from contas.decorators import fornecedor_required
from contas.models import Perfil
from grafo import algoritmos as alg
from grafo.construtor import nid, notas_fornecedores, obter_grafo
from pedidos.models import Avaliacao

from .forms import OfertaForm
from .models import Oferta


@fornecedor_required
def minhas_ofertas(request):
    perfil = request.user.perfil
    form = OfertaForm(request.POST or None, fornecedor=perfil)
    if request.method == "POST" and form.is_valid():
        oferta = form.save(commit=False)
        oferta.fornecedor = perfil
        oferta.save()
        messages.success(request, f"Oferta de {oferta.produto} publicada. Ela já aparece nas buscas das lojas.")
        return redirect("catalogo:ofertas")
    ofertas = perfil.ofertas.select_related("produto__categoria")
    return render(request, "catalogo/ofertas.html", {"form": form, "ofertas": ofertas})


@fornecedor_required
def editar_oferta(request, pk):
    oferta = get_object_or_404(Oferta, pk=pk, fornecedor=request.user.perfil)
    form = OfertaForm(request.POST or None, instance=oferta, fornecedor=request.user.perfil)
    if request.method == "POST":
        if "excluir" in request.POST:
            if oferta.itens.exists():
                oferta.ativa = False
                oferta.save()
                messages.info(request, "A oferta tem pedidos no histórico, então foi apenas desativada.")
            else:
                oferta.delete()
                messages.success(request, "Oferta excluída.")
            return redirect("catalogo:ofertas")
        if form.is_valid():
            form.save()
            messages.success(request, "Oferta atualizada.")
            return redirect("catalogo:ofertas")
    return render(request, "catalogo/oferta_form.html", {"form": form, "oferta": oferta})


@login_required
def detalhe_fornecedor(request, pk):
    fornecedor = get_object_or_404(Perfil.objects.select_related("regiao"), pk=pk, tipo="fornecedor")
    media, n = notas_fornecedores().get(fornecedor.pk, (None, 0))
    distancia = prazo_transp = None
    viewer = getattr(request.user, "perfil", None)
    rota = []
    if viewer and viewer.is_comerciante:
        G, R = obter_grafo()
        caminhos = alg.caminhos(R, nid("regiao", viewer.regiao_id))
        destino = nid("regiao", fornecedor.regiao_id)
        dist = alg.distancias(R, nid("regiao", viewer.regiao_id))
        if destino in dist:
            distancia = int(dist[destino])
            prazo_transp = alg.prazo_transporte(distancia)
            rota = [R.nodes[x]["label"] for x in caminhos[destino]]
    ofertas = fornecedor.ofertas.filter(ativa=True).select_related("produto")
    for o in ofertas:
        o.prazo_total = (o.prazo_producao_dias + prazo_transp) if prazo_transp is not None else None
    avaliacoes = (Avaliacao.objects.filter(pedido__fornecedor=fornecedor)
                  .select_related("pedido__comerciante")[:20])
    return render(request, "catalogo/fornecedor.html", {
        "fornecedor": fornecedor, "media": media, "n_avaliacoes": n, "distancia": distancia,
        "prazo_transporte": prazo_transp, "rota": rota, "ofertas": ofertas, "avaliacoes": avaliacoes,
    })
