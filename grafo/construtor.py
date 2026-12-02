"""Monta o grafo 4-partido (Comprador, Fornecedor, Produto, Região) a partir do banco.

O grafo fica em memória (cache) e é invalidado quando oferta, pedido,
avaliação, perfil ou região mudam (ver grafo/signals.py).
"""
import threading

import networkx as nx
from django.db.models import Avg, Count

_lock = threading.RLock()
_cache = {"G": None, "R": None}

CORES = {
    "comprador": "#C07A1E",
    "fornecedor": "#3A8F5C",
    "produto": "#2E6DA4",
    "regiao": "#1F3A5F",
}
PREFIXO = {"comprador": "C", "fornecedor": "F", "produto": "P", "regiao": "R"}


def nid(tipo, pk):
    return f"{PREFIXO[tipo]}:{pk}"


_derivados = {}  # resultados de modelos de IA que dependem do grafo (treinos, métricas)


def invalidar(*args, **kwargs):
    with _lock:
        _cache["G"] = None
        _cache["R"] = None
        _derivados.clear()


def memo(chave, calcular):
    """Guarda um resultado derivado do grafo até a próxima invalidação."""
    with _lock:
        if chave not in _derivados:
            _derivados[chave] = calcular()
        return _derivados[chave]


def notas_fornecedores():
    from pedidos.models import Pedido
    return {
        row["fornecedor_id"]: (float(row["media"]), row["n"])
        for row in Pedido.objects.filter(avaliacao__isnull=False)
        .values("fornecedor_id").annotate(media=Avg("avaliacao__nota"), n=Count("avaliacao"))
    }


def construir():
    from catalogo.models import LigacaoRegiao, Oferta, Produto, Regiao
    from contas.models import Perfil
    from pedidos.models import Pedido

    G = nx.Graph()
    for r in Regiao.objects.all():
        G.add_node(nid("regiao", r.pk), tipo="regiao", label=r.nome, uf=r.uf,
                   lat=r.latitude, lng=r.longitude, pk=r.pk)
    for lig in LigacaoRegiao.objects.all():
        G.add_edge(nid("regiao", lig.origem_id), nid("regiao", lig.destino_id),
                   tipo="ligada_a", km=lig.distancia_km)

    for p in Produto.objects.select_related("categoria"):
        G.add_node(nid("produto", p.pk), tipo="produto", label=p.nome, categoria=p.categoria.nome, pk=p.pk)

    notas = notas_fornecedores()
    for pf in Perfil.objects.all():
        tipo = "fornecedor" if pf.is_fornecedor else "comprador"
        attrs = dict(tipo=tipo, label=pf.nome_negocio, codigo=pf.codigo, pk=pf.pk,
                     regiao=nid("regiao", pf.regiao_id))
        if tipo == "fornecedor":
            media, n = notas.get(pf.pk, (None, 0))
            attrs.update(nota=round(media, 2) if media is not None else 3.0, n_avaliacoes=n, novo=n == 0)
        G.add_node(nid(tipo, pf.pk), **attrs)
        G.add_edge(nid(tipo, pf.pk), nid("regiao", pf.regiao_id), tipo="localizado_em")

    for o in Oferta.objects.filter(ativa=True):
        G.add_edge(nid("fornecedor", o.fornecedor_id), nid("produto", o.produto_id), tipo="oferece",
                   oferta_id=o.pk, preco=float(o.preco), estoque=o.estoque,
                   prazo_producao=o.prazo_producao_dias, pedido_minimo=o.pedido_minimo)

    compras = (Pedido.objects.filter(status=Pedido.ENTREGUE)
               .values("comerciante_id", "fornecedor_id")
               .annotate(n=Count("id"), nota=Avg("avaliacao__nota")))
    for c in compras:
        G.add_edge(nid("comprador", c["comerciante_id"]), nid("fornecedor", c["fornecedor_id"]),
                   tipo="comprou_de", pedidos=c["n"], nota=c["nota"])

    regioes = [n for n, d in G.nodes(data=True) if d["tipo"] == "regiao"]
    R = G.subgraph(regioes).copy()
    return G, R


def obter_grafo():
    """Devolve (G, R) do cache, reconstruindo se necessário."""
    with _lock:
        if _cache["G"] is None:
            _cache["G"], _cache["R"] = construir()
        return _cache["G"], _cache["R"]
