from collections import OrderedDict

from django.db.models import Avg, Count, Sum
from django.db.models.functions import TruncMonth
from django.shortcuts import render
from django.utils import timezone

from contas.decorators import comerciante_required, fornecedor_required
from grafo.algoritmos import NOMES_PERFIS
from inteligencia.modelo_escolha import pesos_aprendidos
from inteligencia.perfil import perfil_aprendido
from inteligencia.recomendacao import recomendar
from inteligencia.reposicao import previsoes
from pedidos.models import Avaliacao, ItemPedido, Pedido

MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"]


@comerciante_required
def loja(request):
    """Início do comerciante: alertas de reposição, lojas parecidas, últimos pedidos."""
    perfil = request.user.perfil
    from agente.models import TarefaAgente
    from agente.planejador import ciclo
    try:
        ciclo(perfil)  # modo proativo: no máximo a cada 10 min
    except Exception:  # o início nunca pode cair por causa do agente
        pass
    prev = previsoes(perfil)
    ia = perfil_aprendido(perfil)
    pedidos = (Pedido.objects.filter(comerciante=perfil).select_related("fornecedor", "avaliacao")
               .prefetch_related("itens__oferta__produto")[:6])
    return render(request, "painel/loja.html", {
        "alertas": [p for p in prev if p["alerta"]], "previsoes": prev, "ia": ia, "modelo": pesos_aprendidos(perfil),
        "nomes_perfis": NOMES_PERFIS, "recomendacoes": recomendar(perfil), "pedidos": pedidos,
        "agente_tarefas": TarefaAgente.objects.filter(comerciante=perfil, status=TarefaAgente.PROPOSTA)[:3],
        "a_avaliar": Pedido.objects.filter(comerciante=perfil, status=Pedido.ENTREGUE, avaliacao__isnull=True).count(),
    })


def _ultimos_meses(n=6):
    hoje = timezone.localdate().replace(day=1)
    meses = []
    y, m = hoje.year, hoje.month
    for _ in range(n):
        meses.append((y, m))
        m -= 1
        if m == 0:
            y, m = y - 1, 12
    return list(reversed(meses))


@fornecedor_required
def fornecedor(request):
    """Painel do fornecedor (RF20): vendas por mês, pedidos, nota média, mais vendidos."""
    perfil = request.user.perfil
    validos = Pedido.objects.filter(fornecedor=perfil).exclude(status=Pedido.CANCELADO)
    vendas = OrderedDict(((y, m), {"total": 0.0, "pedidos": 0}) for y, m in _ultimos_meses())
    for row in (validos.annotate(mes=TruncMonth("criado_em")).values("mes")
                .annotate(total=Sum("total"), n=Count("id"))):
        mes = timezone.localtime(row["mes"]) if timezone.is_aware(row["mes"]) else row["mes"]
        k = (mes.year, mes.month)
        if k in vendas:
            vendas[k] = {"total": float(row["total"] or 0), "pedidos": row["n"]}
    grafico = {
        "labels": [f"{MESES[m - 1]}/{str(y)[2:]}" for y, m in vendas],
        "totais": [v["total"] for v in vendas.values()],
        "pedidos": [v["pedidos"] for v in vendas.values()],
    }
    aval = Avaliacao.objects.filter(pedido__fornecedor=perfil)
    stats = aval.aggregate(media=Avg("nota"), n=Count("id"))
    distrib = {i: aval.filter(nota=i).count() for i in range(5, 0, -1)}
    mais_vendidos = (ItemPedido.objects.filter(pedido__in=validos)
                     .values("oferta__produto__nome").annotate(qtd=Sum("quantidade"), n=Count("pedido", distinct=True))
                     .order_by("-qtd")[:5])
    por_status = {s: validos.filter(status=s).count() for s, _ in Pedido.STATUS if s != Pedido.CANCELADO}
    return render(request, "painel/fornecedor.html", {
        "grafico": grafico, "faturamento": sum(grafico["totais"]),
        "total_geral": validos.aggregate(t=Sum("total"))["t"] or 0,
        "stats": stats, "distrib": distrib, "mais_vendidos": mais_vendidos, "por_status": por_status,
        "novos": validos.filter(status=Pedido.NOVO).select_related("comerciante")[:5],
        "avaliacoes": aval.select_related("pedido__comerciante")[:5],
        "ofertas": perfil.ofertas.select_related("produto"),
    })
