"""Algoritmos de grafos e regras de negócio da busca (Seção 9 do plano).

Funções puras: recebem o grafo / dados e devolvem resultados, sem tocar no banco.
Fluxo: filtros → BFS (candidatos) → Dijkstra (distância) → prazo total →
filtros de restrição → score → ranking + explicação.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import networkx as nx

KM_POR_DIA = 300
DIST_REF_KM = 1000
NOTA_NEUTRA = 3.0

PERFIS = {
    "padrao": (0.35, 0.15, 0.25, 0.25),
    "economia": (0.70, 0.05, 0.10, 0.15),
    "urgencia": (0.20, 0.15, 0.45, 0.20),
}
NOMES_PERFIS = {"padrao": "Padrão", "economia": "Economia", "urgencia": "Urgência", "ia": "Personalizado (IA)"}


# ------------------------------------------------------------ conteúdo 1: caminhos
def candidatos(G: nx.Graph, produto) -> list:
    """BFS a partir do vértice Produto (profundidade 1): fornecedores que o oferecem."""
    if produto not in G:
        return []
    return [v for v in nx.bfs_tree(G, produto, depth_limit=1)
            if G.nodes[v].get("tipo") == "fornecedor"]


def distancias(R: nx.Graph, regiao_comprador) -> dict:
    """Dijkstra no grafo de regiões: menor distância (km) até cada região."""
    if regiao_comprador not in R:
        return {}
    return nx.single_source_dijkstra_path_length(R, regiao_comprador, weight="km")


def caminhos(R: nx.Graph, regiao_comprador) -> dict:
    """Dijkstra devolvendo o caminho de cada região (usado no mapa de rotas)."""
    if regiao_comprador not in R:
        return {}
    _, paths = nx.single_source_dijkstra(R, regiao_comprador, weight="km")
    return paths


def prazo_transporte(km: float) -> int:
    """teto(distância ÷ 300 km) dias; mesma cidade = 0 dia."""
    return math.ceil(km / KM_POR_DIA)


# ------------------------------------------------------------ busca
@dataclass
class Pedido:
    quantidade: int
    preco_max: float
    prazo_max: int


@dataclass
class Opcao:
    fornecedor: object
    nome: str
    preco: float
    dist: float
    prazo_producao: int
    estoque: int = 10**9
    pedido_minimo: int = 1
    nota: float = NOTA_NEUTRA
    novo: bool = False
    oferta_id: int | None = None
    regiao: str = ""
    prazo_total: int | None = None
    motivos: list = field(default_factory=list)

    def __post_init__(self):
        if self.prazo_total is None:
            self.prazo_total = self.prazo_producao + prazo_transporte(self.dist)

    @property
    def prazo_transp(self) -> int:
        return self.prazo_total - self.prazo_producao


def brl(v: float) -> str:
    s = f"{v:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"R$ {s}"


def filtrar(opcoes: list[Opcao], pedido: Pedido) -> tuple[list[Opcao], list[Opcao]]:
    """Filtros de restrição, guardando o motivo de cada exclusão."""
    aprovadas, excluidas = [], []
    for o in opcoes:
        m = []
        if o.preco > pedido.preco_max:
            m.append(f"passa do preço ({brl(o.preco)} > {brl(pedido.preco_max)})")
        if o.prazo_total > pedido.prazo_max:
            m.append(f"passa do prazo ({o.prazo_total} > {pedido.prazo_max} dias)")
        if o.estoque < pedido.quantidade:
            m.append(f"estoque insuficiente ({o.estoque} < {pedido.quantidade})")
        if pedido.quantidade < o.pedido_minimo:
            m.append(f"abaixo do pedido mínimo ({pedido.quantidade} < {o.pedido_minimo})")
        o.motivos = m
        (excluidas if m else aprovadas).append(o)
    return aprovadas, excluidas


def componentes(o: Opcao, pedido: Pedido) -> dict:
    return {
        "preco": 1 - o.preco / pedido.preco_max,
        "distancia": 1 - o.dist / DIST_REF_KM,
        "prazo": 1 - o.prazo_total / pedido.prazo_max,
        "nota": o.nota / 5,
    }


def score(o: Opcao, pedido: Pedido, w) -> float:
    c = componentes(o, pedido)
    return w[0] * c["preco"] + w[1] * c["distancia"] + w[2] * c["prazo"] + w[3] * c["nota"]


def _plural(n, s, p):
    return f"{n} {s if n == 1 else p}"


def _juntar(lst):
    return lst[0] if len(lst) == 1 else ", ".join(lst[:-1]) + " e " + lst[-1]


def explicar(o: Opcao, lider: Opcao, aprovadas: list[Opcao], perfil: str) -> str:
    """Explicação "Por que esta posição?" gerada por regras, comparando com o 1º."""
    nome_perfil = NOMES_PERFIS[perfil]
    if o is lider:
        destaques = []
        if all(o.preco <= x.preco for x in aprovadas):
            destaques.append("menor preço")
        if all(o.prazo_total <= x.prazo_total for x in aprovadas):
            destaques.append("entrega mais rápida")
        if all(o.nota >= x.nota for x in aprovadas):
            destaques.append("melhor nota")
        if not destaques:
            destaques.append("melhor equilíbrio entre preço, prazo e nota")
        txt = ", ".join(destaques)
        return f"Por que 1º? {txt[0].upper() + txt[1:]}, dentro do prazo. Perfil {nome_perfil}."

    vantagens, desvantagens = [], []
    dp = round(o.preco - lider.preco, 2)
    dt = o.prazo_total - lider.prazo_total
    dn = round(o.nota - lider.nota, 2)
    if dt < 0:
        vantagens.append(f"chega {_plural(-dt, 'dia', 'dias')} antes")
    elif dt > 0:
        desvantagens.append(f"chega {_plural(dt, 'dia', 'dias')} depois")
    if dn > 0:
        vantagens.append("tem nota maior")
    elif dn < 0:
        desvantagens.append("tem nota menor")
    if dp < 0:
        vantagens.append(f"custa {brl(-dp)} a menos")
    elif dp > 0:
        desvantagens.append(f"custa {brl(dp)} a mais")

    if vantagens and desvantagens:
        frase = f"{_juntar(vantagens)}, mas {_juntar(desvantagens)}"
    elif desvantagens:
        frase = _juntar(desvantagens)
    elif vantagens:
        frase = f"{_juntar(vantagens)}, mas o 1º pontua melhor no perfil {nome_perfil}"
    else:
        frase = "condições muito parecidas com as do 1º colocado"
    return f"{frase[0].upper() + frase[1:]}. Perfil {nome_perfil}."


def ranquear(aprovadas: list[Opcao], pedido: Pedido, perfil: str, pesos=None) -> list[dict]:
    """Score + ranking + explicação. Reaproveita os candidatos já filtrados,
    por isso trocar de perfil só refaz o score (instantâneo).
    `pesos` permite usar pesos aprendidos pela IA (perfil "ia")."""
    w = pesos if pesos is not None else PERFIS[perfil]
    linhas = sorted(((score(o, pedido, w), o) for o in aprovadas),
                    key=lambda t: (-t[0], t[1].preco, t[1].prazo_total))
    if not linhas:
        return []
    lider = linhas[0][1]
    return [{
        "posicao": i,
        "opcao": o,
        "score": round(s, 3),
        "componentes": {k: round(v, 3) for k, v in componentes(o, pedido).items()},
        "explicacao": explicar(o, lider, aprovadas, perfil),
    } for i, (s, o) in enumerate(linhas, start=1)]


def buscar(opcoes: list[Opcao], pedido: Pedido, pesos_ia=None) -> dict:
    """Filtros de restrição e rankings dos perfis + excluídos com motivo.
    Com `pesos_ia`, inclui o ranking "ia" (pesos aprendidos pelo modelo de escolha)."""
    aprovadas, excluidas = filtrar(opcoes, pedido)
    rankings = {p: ranquear(aprovadas, pedido, p) for p in PERFIS}
    if pesos_ia is not None:
        rankings["ia"] = ranquear(aprovadas, pedido, "ia", pesos=pesos_ia)
    return {"aprovadas": aprovadas, "excluidas": excluidas, "rankings": rankings}
