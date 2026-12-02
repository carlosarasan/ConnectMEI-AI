"""Tela "Visualizar grafo" (RF23): vértices coloridos por tipo e arestas do sistema."""
from collections import Counter

from django.contrib.admin.views.decorators import staff_member_required
from django.http import JsonResponse
from django.shortcuts import render

from catalogo.models import Produto

from .construtor import CORES, nid, obter_grafo

ROTULOS = {"comprador": "Comprador", "fornecedor": "Fornecedor", "produto": "Produto", "regiao": "Região"}
ARESTAS = {"oferece": "oferece", "ligada_a": "ligada a", "localizado_em": "localizado em", "comprou_de": "comprou de"}
FORMAS = {"comprador": "dot", "fornecedor": "dot", "produto": "diamond", "regiao": "square"}


def _subgrafo(G, produto_id):
    if not produto_id:
        return G
    p = nid("produto", produto_id)
    if p not in G:
        return G.subgraph([])
    nos = {p}
    fornecedores = [v for v in G.neighbors(p) if G.nodes[v]["tipo"] == "fornecedor"]
    nos.update(fornecedores)
    for f in fornecedores:
        for v in G.neighbors(f):
            if G.nodes[v]["tipo"] in ("comprador", "regiao"):
                nos.add(v)
    for v in list(nos):
        if G.nodes[v]["tipo"] == "comprador":
            nos.add(G.nodes[v]["regiao"])
    nos.update(n for n, d in G.nodes(data=True) if d["tipo"] == "regiao")
    return G.subgraph(nos)


@staff_member_required
def visualizar(request):
    G, _ = obter_grafo()
    tipos = Counter(d["tipo"] for _, d in G.nodes(data=True))
    arestas = Counter(d["tipo"] for *_, d in G.edges(data=True))
    return render(request, "grafo/visualizar.html", {
        "produtos": Produto.objects.all(), "produto_sel": request.GET.get("produto", ""),
        "legenda": [(ROTULOS[t], CORES[t], tipos.get(t, 0)) for t in ROTULOS],
        "arestas": [(ARESTAS[t], arestas.get(t, 0)) for t in ARESTAS],
        "n_vertices": G.number_of_nodes(), "n_arestas": G.number_of_edges(),
    })


@staff_member_required
def dados(request):
    G, _ = obter_grafo()
    try:
        produto_id = int(request.GET.get("produto") or 0)
    except ValueError:
        produto_id = 0
    H = _subgrafo(G, produto_id)
    nodes, edges = [], []
    for n, d in H.nodes(data=True):
        t = d["tipo"]
        label = d["label"] + (f"\n({d['codigo']})" if d.get("codigo") else "")
        titulo = f"{ROTULOS[t]}: {d['label']}"
        if t == "fornecedor":
            titulo += f" · nota {d['nota']:.1f}" + (" · novo fornecedor" if d["novo"] else "")
        if t == "produto":
            titulo += f" · {d['categoria']}"
        nodes.append({"id": n, "label": label, "title": titulo, "color": CORES[t], "group": t,
                      "shape": FORMAS[t], "font": {"color": "#1F3A5F"}})
    for u, v, d in H.edges(data=True):
        t = d["tipo"]
        e = {"from": u, "to": v, "title": ARESTAS[t], "tipo": t}
        if t == "ligada_a":
            e.update(label=f"{d['km']} km", width=3, color="#1F3A5F")
        elif t == "oferece":
            e.update(label=f"R$ {d['preco']:.2f}".replace(".", ","), color="#2E6DA4",
                     title=f"oferece · R$ {d['preco']:.2f} · estoque {d['estoque']} · produção {d['prazo_producao']} d")
        elif t == "comprou_de":
            e.update(color="#8E44AD", dashes=True, width=2, title=f"comprou de · {d['pedidos']} pedido(s)")
        else:
            e.update(color="#C9D3DF", dashes=[2, 4])
        edges.append(e)
    return JsonResponse({"nodes": nodes, "edges": edges})
