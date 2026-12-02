"""RF17 – Perfil de prioridade aprendido pelo histórico de escolhas.

Regra: para cada um dos últimos 5 pedidos conta um voto: "economia" se a oferta
escolhida era a mais barata, "urgencia" se era a mais rápida, "padrao" nos outros
casos (ou se era as duas coisas). Com pelo menos 3 pedidos, o perfil com 60% ou
mais dos votos vira o perfil inicial da busca; sem maioria, fica o Padrão.
"""
from collections import Counter

JANELA = 5
MIN_PEDIDOS = 3
MAIORIA = 0.6


def voto(era_mais_barato: bool, era_mais_rapido: bool) -> str:
    if era_mais_barato and not era_mais_rapido:
        return "economia"
    if era_mais_rapido and not era_mais_barato:
        return "urgencia"
    return "padrao"


def decidir(votos: list[str]) -> dict:
    """Recebe os votos (mais recentes primeiro) e devolve a decisão da IA."""
    votos = votos[:JANELA]
    contagem = Counter(votos)
    resultado = {"perfil": "padrao", "sugerido": False, "votos": dict(contagem), "n": len(votos), "fracao": 0.0}
    if len(votos) < MIN_PEDIDOS:
        return resultado
    perfil, n = contagem.most_common(1)[0]
    fracao = n / len(votos)
    resultado["fracao"] = fracao
    if fracao >= MAIORIA:
        resultado.update(perfil=perfil, sugerido=True)
    return resultado


def perfil_aprendido(comerciante) -> dict:
    """Lê os últimos 5 pedidos do comerciante no banco e aplica a regra."""
    from pedidos.models import Pedido

    pedidos = (Pedido.objects.filter(comerciante=comerciante).exclude(status=Pedido.CANCELADO)
               .prefetch_related("itens").order_by("-criado_em")[:JANELA])
    votos = []
    for p in pedidos:
        itens = list(p.itens.all())
        if not itens:
            continue
        # o item principal do pedido (maior valor) representa a escolha
        item = max(itens, key=lambda i: i.quantidade * i.preco_unitario)
        votos.append(voto(item.era_mais_barato, item.era_mais_rapido))
    return decidir(votos)
