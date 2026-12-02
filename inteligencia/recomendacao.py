"""RF19 – "Lojas parecidas com a sua também compram de…".

Versão 1 (plano, seção 10.3): Jaccard no bipartido Comprador–Fornecedor.
Versão 2 (atual): PageRank personalizado (random walk with restart) no grafo
Comprador–Fornecedor–Produto.

  * Arestas 'comprou de' com peso = nº de pedidos entregues × (nota/5) — compras bem
    avaliadas puxam mais o passeio; sem nota, fator neutro 0,7.
  * Arestas 'oferece' (Fornecedor–Produto) com peso 0,25 — ligam fornecedores substitutos,
    o que resolve a partida a frio (loja com poucas compras ainda recebe sugestões).
  * O passeio recomeça na loja com probabilidade 1 − α (α = 0,85). A probabilidade
    estacionária de cada fornecedor que a loja ainda não usa, dividida por grau^β (β = 0,5,
    desconto de popularidade — sem ele o passeio sempre cai nos fornecedores mais vendidos),
    é o score da recomendação.

Só entram fornecedores com oferta ativa e com rota (Dijkstra) até a cidade da loja.
A explicação mostra a loja intermediária mais parecida (Jaccard) ou o produto em comum.
A qualidade é medida por validação deixa-um-fora (hit@3) contra Jaccard e popularidade.
"""
from collections import Counter

import networkx as nx
import numpy as np

from grafo.construtor import memo, nid, obter_grafo

LIMIAR = 0.3
TOP_LOJAS = 3
ALFA = 0.85
PESO_OFERECE = 0.25
NOTA_NEUTRA_FATOR = 0.7
TOP_K = 3
BETA = 0.5  # desconto de popularidade: score = PPR / grau^β


# ------------------------------------------------------------------ versão 1: Jaccard
def jaccard(a: set, b: set) -> float:
    return len(a & b) / len(a | b) if a | b else 0.0


def fornecedores_de(G, comprador) -> set:
    return {v for v in G.neighbors(comprador)
            if G.edges[comprador, v].get("tipo") == "comprou_de"} if comprador in G else set()


def lojas_parecidas(G, comprador) -> list[tuple]:
    meus = fornecedores_de(G, comprador)
    outras = [n for n, d in G.nodes(data=True) if d.get("tipo") == "comprador" and n != comprador]
    sims = [(o, jaccard(meus, fornecedores_de(G, o))) for o in outras]
    sims = [s for s in sims if s[1] >= LIMIAR]
    sims.sort(key=lambda t: (-t[1], G.nodes[t[0]]["label"]))
    return sims[:TOP_LOJAS]


def ranking_jaccard(G, c) -> list:
    meus = fornecedores_de(G, c)
    melhor = {}
    for loja, sim in lojas_parecidas(G, c):
        for f in fornecedores_de(G, loja) - meus:
            melhor[f] = max(melhor.get(f, 0), sim)
    return [f for f, _ in sorted(melhor.items(), key=lambda t: (-t[1], t[0]))]


# ------------------------------------------------------------------ versão 2: PageRank personalizado
def grafo_recomendacao(G, sem_aresta=None) -> nx.Graph:
    H = nx.Graph()
    for u, v, d in G.edges(data=True):
        if sem_aresta and {u, v} == set(sem_aresta):
            continue
        if d["tipo"] == "comprou_de":
            fator = d["nota"] / 5 if d.get("nota") else NOTA_NEUTRA_FATOR
            H.add_edge(u, v, weight=d["pedidos"] * fator)
        elif d["tipo"] == "oferece":
            H.add_edge(u, v, weight=PESO_OFERECE)
    return H


def pagerank_personalizado(H: nx.Graph, origem, alfa=ALFA, iteracoes=200, tol=1e-12) -> dict:
    """Random walk with restart por iteração de potência:
        r ← α · r · P + (1 − α) · e_origem,   P = matriz de transição (pesos normalizados por linha).
    Converge para a probabilidade de o passeio estar em cada vértice."""
    nos = list(H.nodes)
    W = nx.to_numpy_array(H, nodelist=nos, weight="weight")
    grau = W.sum(axis=1)
    grau[grau == 0] = 1
    P = W / grau[:, None]
    v = np.zeros(len(nos))
    v[nos.index(origem)] = 1.0
    r = v.copy()
    for _ in range(iteracoes):
        novo = alfa * (r @ P) + (1 - alfa) * v
        if np.abs(novo - r).sum() < tol:
            r = novo
            break
        r = novo
    return dict(zip(nos, r))


def ranking_ppr(G, c, sem_aresta=None, alcancaveis=None) -> list[tuple]:
    """[(fornecedor, probabilidade)] em ordem decrescente, excluindo os que a loja já usa."""
    H = grafo_recomendacao(G, sem_aresta)
    if c not in H:
        return []  # loja sem nenhuma compra entregue: sem vértice de partida
    pr = pagerank_personalizado(H, c)
    meus = {v for v in H.neighbors(c)}
    cand = [(n, p / max(H.degree(n, weight="weight"), 1e-9) ** BETA) for n, p in pr.items()
            if G.nodes[n].get("tipo") == "fornecedor" and n not in meus
            and (alcancaveis is None or n in alcancaveis)]
    cand.sort(key=lambda t: (-t[1], t[0]))
    return cand


def _alcancaveis(G, R, comerciante):
    from grafo.algoritmos import distancias
    dist = distancias(R, nid("regiao", comerciante.regiao_id))
    return {n for n, d in G.nodes(data=True)
            if d.get("tipo") == "fornecedor" and d["regiao"] in dist
            and any(G.edges[n, v].get("tipo") == "oferece" for v in G.neighbors(n))}


def recomendar(comerciante, limite=5) -> list[dict]:
    from pedidos.models import ItemPedido

    G, R = obter_grafo()
    c = nid("comprador", comerciante.pk)
    ranking = ranking_ppr(G, c, alcancaveis=_alcancaveis(G, R, comerciante))[:limite]
    if not ranking:
        return []
    meus = fornecedores_de(G, c)
    meus_produtos = set(ItemPedido.objects.filter(pedido__comerciante=comerciante)
                        .values_list("oferta__produto_id", flat=True))
    topo = ranking[0][1]
    saida = []
    for f, p in ranking:
        fd = G.nodes[f]
        # explicação: loja intermediária mais parecida que compra deste fornecedor
        lojas = [(o, jaccard(meus, fornecedores_de(G, o))) for o in G.neighbors(f)
                 if G.nodes[o]["tipo"] == "comprador" and o != c]
        lojas = [t for t in lojas if t[1] > 0]
        loja, sim = max(lojas, key=lambda t: (t[1], t[0])) if lojas else (None, 0.0)
        produtos = [G.nodes[v]["label"] for v in G.neighbors(f)
                    if G.nodes[v]["tipo"] == "produto" and G.nodes[v]["pk"] in meus_produtos]
        if loja:
            em_comum = sorted(G.nodes[x]["label"] for x in meus & fornecedores_de(G, loja))
            motivo = f"A {G.nodes[loja]['label']} compra dele e tem {len(em_comum)} fornecedor(es) em comum com você ({', '.join(em_comum)})."
        elif produtos:
            motivo = f"Oferece {', '.join(produtos)}, que você já compra."
        else:
            motivo = "Conectado aos seus fornecedores pelo grafo."
        saida.append({
            "fornecedor_id": fd["pk"], "nome": fd["label"], "codigo": fd.get("codigo"),
            "regiao": G.nodes[fd["regiao"]]["label"], "nota": fd["nota"], "novo": fd["novo"],
            "loja": G.nodes[loja]["label"] if loja else None, "semelhanca": round(sim, 2),
            "relevancia": round(100 * p / topo), "probabilidade": round(p, 4), "motivo": motivo,
        })
    return saida


# ------------------------------------------------------------------ avaliação
def avaliar_hit_at_k(k=TOP_K):
    """Deixa-um-fora: esconde uma aresta 'comprou de' e verifica se o fornecedor volta no top-k."""

    def calcular():
        G, _ = obter_grafo()
        compradores = [n for n, d in G.nodes(data=True) if d["tipo"] == "comprador"]
        popularidade = Counter(f for c in compradores for f in fornecedores_de(G, c))
        hits = {"ppr": 0, "jaccard": 0, "popularidade": 0}
        n = 0
        for c in compradores:
            meus = fornecedores_de(G, c)
            if len(meus) < 2:
                continue
            for f in meus:
                n += 1
                G2 = G.copy()
                G2.remove_edge(c, f)
                ppr = [x for x, _ in ranking_ppr(G2, c)][:k]
                jac = ranking_jaccard(G2, c)[:k]
                pop = [x for x, _ in sorted(popularidade.items(), key=lambda t: (-t[1], t[0]))
                       if x not in meus - {f}][:k]
                hits["ppr"] += f in ppr
                hits["jaccard"] += f in jac
                hits["popularidade"] += f in pop
        return {"n": n, "k": k, "hit": {m: round(v / n, 3) if n else 0 for m, v in hits.items()}}

    return memo(f"avaliacao_recomendacao_{k}", calcular)
