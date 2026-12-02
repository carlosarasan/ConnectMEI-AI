"""RF18 – Previsão de reposição.

Versão 1 (plano, seção 10.2): intervalo médio entre compras → `reposicao()`.

Versão 2 (atual): modelo de taxa de consumo, que considera a QUANTIDADE comprada.
  * Cada compra i cobre o período até a compra seguinte: taxa_i = quantidade_i ÷ dias até i+1.
  * A taxa atual é uma média móvel exponencial (α = 0,5): compras recentes pesam mais,
    então o modelo acompanha a loja que cresce ou diminui as vendas.
  * Estoque acaba em: última compra + quantidade_última ÷ taxa.
  * Incerteza: desvio-padrão dos erros do próprio modelo nas compras passadas (resíduos).
    Coeficiente de variação < 15% → confiança alta; < 35% → média; senão baixa.
    Com confiança média/baixa, a data "pedir até" ganha uma margem de segurança de 1 desvio.
  * Quantidade sugerida = taxa × intervalo típico, respeitando o pedido mínimo.
Avaliação: backtest (prever cada compra a partir das anteriores) → erro médio em dias,
comparado à versão 1.
"""
import math
from collections import Counter, defaultdict
from datetime import date, timedelta

MIN_COMPRAS = 3
JANELA_ALERTA_DIAS = 7
ALFA = 0.5


def reposicao(datas: list[date], prazo_total: int):
    """Versão 1 – datas ordenadas, >= 3 compras → (prevista, pedir_ate)."""
    gaps = [(b - a).days for a, b in zip(datas, datas[1:])]
    prevista = datas[-1] + timedelta(days=round(sum(gaps) / len(gaps)))
    return prevista, prevista - timedelta(days=prazo_total)


def _taxa(compras):
    taxas = [q / max(1, (d2 - d1).days) for (d1, q), (d2, _) in zip(compras, compras[1:])]
    t = taxas[0]
    for x in taxas[1:]:
        t = ALFA * x + (1 - ALFA) * t
    return t, taxas


def modelo_consumo(compras: list[tuple[date, int]], prazo_total: int, pedido_minimo: int = 1) -> dict:
    """Versão 2 – compras = [(data, quantidade)] ordenadas por data, >= 3 datas distintas."""
    taxa, _ = _taxa(compras)
    d_ult, q_ult = compras[-1]
    duracao = q_ult / taxa
    prevista = d_ult + timedelta(days=round(duracao))
    # resíduos: o quanto o modelo (com os dados até ali) errou cada intervalo passado
    residuos = []
    for j in range(2, len(compras)):
        t_j, _ = _taxa(compras[:j])
        previsto = compras[j - 1][1] / t_j
        real = (compras[j][0] - compras[j - 1][0]).days
        residuos.append(real - previsto)
    gaps = [(b[0] - a[0]).days for a, b in zip(compras, compras[1:])]
    media_gap = sum(gaps) / len(gaps)
    if len(residuos) >= 2:
        m = sum(residuos) / len(residuos)
        desvio = math.sqrt(sum((r - m) ** 2 for r in residuos) / (len(residuos) - 1))
    elif residuos:
        desvio = abs(residuos[0])
    else:
        desvio = 0.0
    cv = desvio / duracao if duracao else 1.0
    confianca = "alta" if cv < 0.15 else "média" if cv < 0.35 else "baixa"
    margem = 0 if confianca == "alta" else math.ceil(desvio)
    pedir_ate = prevista - timedelta(days=prazo_total + margem)
    sugerida = max(pedido_minimo, math.ceil(taxa * media_gap / 10) * 10)
    return {
        "taxa": taxa, "duracao": duracao, "prevista": prevista, "pedir_ate": pedir_ate,
        "desvio": desvio, "confianca": confianca, "margem": margem, "quantidade_sugerida": sugerida,
        "intervalo_medio": round(media_gap),
        "faixa": (prevista - timedelta(days=round(desvio)), prevista + timedelta(days=round(desvio))),
    }


def _series(comerciante=None):
    """{(comerciante, produto): {"compras": [(data, qtd)], "itens": [...]}}"""
    from django.utils import timezone
    from pedidos.models import ItemPedido, Pedido

    qs = (ItemPedido.objects.exclude(pedido__status=Pedido.CANCELADO)
          .select_related("pedido", "oferta__produto", "oferta__fornecedor").order_by("pedido__criado_em", "pk"))
    if comerciante is not None:
        qs = qs.filter(pedido__comerciante=comerciante)
    series = defaultdict(lambda: {"por_data": defaultdict(int), "itens": []})
    for it in qs:
        s = series[(it.pedido.comerciante_id, it.oferta.produto)]
        s["por_data"][timezone.localtime(it.pedido.criado_em).date()] += it.quantidade
        s["itens"].append(it)
    for s in series.values():
        s["compras"] = sorted(s["por_data"].items())
    return series


def previsoes(comerciante, hoje: date | None = None) -> list[dict]:
    """Todas as previsões do comerciante (uma por produto com histórico suficiente)."""
    from busca.servicos import montar_opcoes
    from django.utils import timezone

    hoje = hoje or timezone.localdate()
    saida = []
    for (_, produto), s in _series(comerciante).items():
        compras, lista = s["compras"], s["itens"]
        if len(compras) < MIN_COMPRAS:
            continue
        habitual_id = Counter(it.oferta.fornecedor_id for it in lista).most_common(1)[0][0]
        habitual = next(it.oferta for it in reversed(lista) if it.oferta.fornecedor_id == habitual_id)
        ultimo = lista[-1]
        opcoes, _ = montar_opcoes(produto.pk, comerciante.regiao_id)
        op = next((o for o in opcoes if o.fornecedor == habitual_id), None)
        prazo_total = op.prazo_total if op else ultimo.pedido.prazo_estimado_dias
        m = modelo_consumo(compras, prazo_total, habitual.pedido_minimo)
        dias = (m["pedir_ate"] - hoje).days
        saida.append({
            "produto": produto,
            "datas": [d for d, _ in compras],
            "compras": compras,
            "intervalo_medio": m["intervalo_medio"],
            "taxa": round(m["taxa"], 2),
            "prevista": m["prevista"],
            "faixa": m["faixa"],
            "desvio": round(m["desvio"], 1),
            "confianca": m["confianca"],
            "margem": m["margem"],
            "quantidade_sugerida": m["quantidade_sugerida"],
            "pedir_ate": m["pedir_ate"],
            "prazo_total": prazo_total,
            "fornecedor": habitual.fornecedor,
            "ultimo_pedido": ultimo.pedido,
            "dias_para_pedir": dias,
            "alerta": dias <= JANELA_ALERTA_DIAS and (m["prevista"] - hoje).days >= -30,
            "atrasado": dias < 0,
        })
    saida.sort(key=lambda d: d["pedir_ate"])
    return saida


def alertas(comerciante, hoje=None):
    return [p for p in previsoes(comerciante, hoje) if p["alerta"]]


def backtest():
    """Para cada série com 4+ compras, prevê a data de cada compra (da 4ª em diante) usando
    só as anteriores. Devolve o erro médio absoluto (dias) da versão 1 e da versão 2."""
    from grafo.construtor import memo

    def calcular():
        erros_v1, erros_v2, casos = [], [], []
        for (loja_id, produto), s in _series().items():
            compras = s["compras"]
            for j in range(MIN_COMPRAS, len(compras)):
                hist, real = compras[:j], compras[j][0]
                p1, _ = reposicao([d for d, _ in hist], 0)
                p2 = modelo_consumo(hist, 0)["prevista"]
                erros_v1.append(abs((p1 - real).days))
                erros_v2.append(abs((p2 - real).days))
                casos.append({"produto": produto.nome, "loja_id": loja_id, "real": real,
                              "v1": p1, "v2": p2})
        n = len(casos)
        return {"n": n, "mae_v1": round(sum(erros_v1) / n, 1) if n else None,
                "mae_v2": round(sum(erros_v2) / n, 1) if n else None, "casos": casos}

    return memo("backtest_reposicao", calcular)
