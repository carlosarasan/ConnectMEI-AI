"""Modelo de escolha discreta (logit condicional / logit multinomial de McFadden).

Em cada compra o comerciante viu k alternativas e escolheu uma. Cada alternativa j tem o
vetor de atributos x_j = (s_p, s_d, s_t, s_r) — exatamente as componentes normalizadas do
score da busca (preço, distância, prazo, nota). O modelo supõe

    P(escolher j | conjunto) = exp(w · x_j) / Σ_i exp(w · x_i)

e estima w por máxima verossimilhança com regularização L2 em direção a um "prior":

    max_w  Σ_conjuntos log P(escolhida)  −  λ · ||w − w_prior||²

Hierarquia (robusto com poucos dados):
  1. modelo GLOBAL: todas as lojas, prior = pesos do perfil Padrão (escala TEMPERATURA);
  2. modelo da LOJA: só os conjuntos da loja, prior = modelo global.
Com poucas compras a loja fica perto do global; com muitas, os dados dela dominam.

Os pesos aprendidos (truncados em ≥ 0 e normalizados para somar 1) entram direto na
fórmula do score: é o perfil "Personalizado (IA)" da busca.
"""
from __future__ import annotations

import numpy as np

from grafo.algoritmos import PERFIS

ATRIBUTOS = ("preco", "distancia", "prazo", "nota")
ROTULOS = {"preco": "preço", "distancia": "distância", "prazo": "prazo", "nota": "nota"}
TEMPERATURA = 6.0          # escala do prior: w_prior = 6 × pesos do Padrão
LAMBDA_GLOBAL = 0.05
LAMBDA_LOJA = 0.15
ITERACOES = 400
MIN_CONJUNTOS_LOJA = 2


# ------------------------------------------------------------------ atributos
def atributos(preco, dist, prazo_total, nota, preco_max, prazo_max):
    """As mesmas componentes normalizadas do score (seção 9.2)."""
    return [1 - preco / preco_max, 1 - dist / 1000, 1 - prazo_total / prazo_max, nota / 5]


def empacotar(conjuntos):
    """Lista de (X k×4, índice escolhido) → tensores com máscara (vetorizado)."""
    kmax = max(len(X) for X, _ in conjuntos)
    n = len(conjuntos)
    T = np.zeros((n, kmax, 4))
    M = np.zeros((n, kmax), dtype=bool)
    Y = np.zeros(n, dtype=int)
    for i, (X, c) in enumerate(conjuntos):
        T[i, :len(X)] = X
        M[i, :len(X)] = True
        Y[i] = c
    return T, M, Y


def _probs(T, M, w):
    u = T @ w
    u = np.where(M, u, -np.inf)
    u = u - u.max(axis=1, keepdims=True)
    e = np.exp(u) * M
    return e / e.sum(axis=1, keepdims=True)


# ------------------------------------------------------------------ treino
def treinar(conjuntos, w_prior, lam, iteracoes=ITERACOES):
    """Máxima verossimilhança penalizada por Newton-Raphson (função côncava → ótimo global)."""
    w_prior = np.asarray(w_prior, dtype=float)
    conjuntos = [(np.asarray(X, float), c) for X, c in conjuntos if len(X) >= 2]
    if not conjuntos:
        return w_prior.copy()
    T, M, Y = empacotar(conjuntos)
    w = w_prior.copy()
    idx = np.arange(len(Y))
    for _ in range(iteracoes):
        P = _probs(T, M, w)                                   # n×k
        media = np.einsum("nk,nkd->nd", P, T)                 # E[x] sob o modelo
        grad = (T[idx, Y] - media).sum(axis=0) - 2 * lam * (w - w_prior)
        centr = T - media[:, None, :]
        H = -np.einsum("nk,nkd,nke->de", P, centr, centr) - 2 * lam * np.eye(4)
        passo = np.linalg.solve(H, grad)
        w = w - passo
        if np.abs(passo).max() < 1e-8:
            break
    return w


def log_verossimilhanca(conjuntos, w):
    conjuntos = [(np.asarray(X, float), c) for X, c in conjuntos if len(X) >= 2]
    if not conjuntos:
        return 0.0
    T, M, Y = empacotar(conjuntos)
    P = _probs(T, M, np.asarray(w, float))
    return float(np.log(P[np.arange(len(Y)), Y] + 1e-12).sum())


def prever(X, w):
    """Índice da alternativa com maior utilidade."""
    return int(np.argmax(np.asarray(X, float) @ np.asarray(w, float)))


def pesos_para_score(w):
    """Utilidades → pesos do score (≥ 0, somam 1). Sem sinal positivo → Padrão."""
    p = np.clip(np.asarray(w, float), 0, None)
    if p.sum() <= 1e-9:
        return tuple(PERFIS["padrao"])
    return tuple(float(x) for x in p / p.sum())


def prior_global():
    return np.array(PERFIS["padrao"]) * TEMPERATURA


# ------------------------------------------------------------------ dados do banco
def carregar_conjuntos():
    """{comerciante_id: [(X, idx_escolhido, conjunto_id), ...]} a partir do banco."""
    from .models import ConjuntoEscolha

    dados = {}
    for conj in ConjuntoEscolha.objects.prefetch_related("alternativas").order_by("criado_em", "pk"):
        alts = sorted(conj.alternativas.all(), key=lambda a: a.pk)
        if len(alts) < 2:
            continue
        X = [atributos(a.preco, a.distancia_km, a.prazo_total, a.nota, conj.preco_max, conj.prazo_max) for a in alts]
        c = next(i for i, a in enumerate(alts) if a.escolhida)
        dados.setdefault(conj.comerciante_id, []).append((X, c, conj.pk))
    return dados


def _sem_id(lst):
    return [(X, c) for X, c, *_ in lst]


def ajustar_todos():
    """Treina o modelo global e o de cada loja. Resultado em cache até o grafo mudar."""
    from grafo.construtor import memo

    def calcular():
        dados = carregar_conjuntos()
        todos = [t for lst in dados.values() for t in _sem_id(lst)]
        w_global = treinar(todos, prior_global(), LAMBDA_GLOBAL)
        lojas = {}
        for loja, lst in dados.items():
            conj = _sem_id(lst)
            w = treinar(conj, w_global, LAMBDA_LOJA) if len(conj) >= MIN_CONJUNTOS_LOJA else w_global
            lojas[loja] = {"w": w, "n": len(conj)}
        return {"global": w_global, "n_global": len(todos), "lojas": lojas}

    return memo("modelo_escolha", calcular)


def pesos_aprendidos(comerciante) -> dict:
    """Pesos personalizados da loja, prontos para a busca e para a explicação na tela."""
    m = ajustar_todos()
    info = m["lojas"].get(comerciante.pk)
    if info and info["n"] >= MIN_CONJUNTOS_LOJA:
        w, n, fonte = info["w"], info["n"], "loja"
    else:
        w, n, fonte = m["global"], (info or {}).get("n", 0), "global"
    pesos = pesos_para_score(w)
    ordem = sorted(zip(ATRIBUTOS, pesos), key=lambda t: -t[1])
    return {
        "pesos": pesos,
        "utilidades": [round(float(x), 2) for x in w],
        "por_atributo": {a: round(p, 3) for a, p in zip(ATRIBUTOS, pesos)},
        "ordem": [(ROTULOS[a], round(p * 100)) for a, p in ordem],
        "n": n,
        "fonte": fonte,
        "resumo": f"Você valoriza {ROTULOS[ordem[0][0]]} ({round(ordem[0][1] * 100)}%) e "
                  f"{ROTULOS[ordem[1][0]]} ({round(ordem[1][1] * 100)}%)",
    }


# ------------------------------------------------------------------ avaliação
def avaliar_loo():
    """Validação cruzada deixa-um-fora: para cada compra, treina sem ela e tenta prever
    qual fornecedor foi escolhido. Compara com perfis fixos e com a regra de votos (RF17)."""
    from grafo.construtor import memo

    from .perfil import decidir, voto

    def calcular():
        dados = carregar_conjuntos()
        acertos = {"ia": 0, "padrao": 0, "economia": 0, "urgencia": 0, "regra": 0, "aleatorio": 0.0}
        ll_ia = ll_padrao = 0.0
        n = 0
        for loja, lst in dados.items():
            for i, (X, c, _) in enumerate(lst):
                treino_loja = [(Xj, cj) for j, (Xj, cj, _) in enumerate(lst) if j != i]
                treino_outros = [(Xj, cj) for l2, l2lst in dados.items() if l2 != loja for Xj, cj, _ in l2lst]
                w_g = treinar(treino_outros + treino_loja, prior_global(), LAMBDA_GLOBAL)
                w = treinar(treino_loja, w_g, LAMBDA_LOJA) if len(treino_loja) >= MIN_CONJUNTOS_LOJA else w_g
                acertos["ia"] += prever(X, w) == c
                for p in ("padrao", "economia", "urgencia"):
                    acertos[p] += prever(X, PERFIS[p]) == c
                # regra RF17: votos das outras compras da loja
                votos = []
                for Xj, cj in treino_loja:
                    arr = np.asarray(Xj)
                    votos.append(voto(arr[cj, 0] >= arr[:, 0].max() - 1e-9, arr[cj, 2] >= arr[:, 2].max() - 1e-9))
                regra = decidir(list(reversed(votos)))["perfil"]
                acertos["regra"] += prever(X, PERFIS[regra]) == c
                acertos["aleatorio"] += 1 / len(X)
                ll_ia += log_verossimilhanca([(X, c)], w)
                ll_padrao += log_verossimilhanca([(X, c)], prior_global())
                n += 1
        if n == 0:
            return {"n": 0}
        return {
            "n": n,
            "acuracia": {k: round(v / n, 3) for k, v in acertos.items()},
            "logloss_ia": round(-ll_ia / n, 3),
            "logloss_padrao": round(-ll_padrao / n, 3),
        }

    return memo("avaliacao_escolha", calcular)
