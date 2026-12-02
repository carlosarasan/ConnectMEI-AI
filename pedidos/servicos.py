"""Regras de compra (RF13–RF16): checkout, baixa de estoque, status e avaliação."""
from collections import defaultdict
from decimal import Decimal

from django.db import transaction
from django.db.models import F
from django.utils import timezone

from inteligencia.escolha import registrar as registrar_escolha
from catalogo.models import Oferta

from .models import Avaliacao, ItemPedido, Pedido


class ErroCompra(Exception):
    pass


@transaction.atomic
def finalizar_compra(comerciante, carrinho_dados: dict, endereco: str, pagamento: str = "pix_simulado"):
    """Cria um pedido por fornecedor, grava era_mais_barato/rapido e baixa o estoque.

    carrinho_dados: {oferta_id: {"q": int, "barato": bool, "rapido": bool, "perfil": str}}
    """
    if not carrinho_dados:
        raise ErroCompra("O carrinho está vazio.")
    ofertas = {o.pk: o for o in Oferta.objects.select_for_update().filter(pk__in=[int(k) for k in carrinho_dados])}
    grupos = defaultdict(list)
    for k, d in carrinho_dados.items():
        o = ofertas.get(int(k))
        q = int(d["q"])
        if o is None or not o.ativa:
            raise ErroCompra("Uma das ofertas do carrinho não está mais disponível.")
        if q > o.estoque:
            raise ErroCompra(f"{o.produto} ({o.fornecedor}): estoque disponível é {o.estoque}.")
        if q < o.pedido_minimo:
            raise ErroCompra(f"{o.produto} ({o.fornecedor}): pedido mínimo é {o.pedido_minimo}.")
        grupos[o.fornecedor_id].append((o, q, d))

    pedidos = []
    for fornecedor_id, linhas in grupos.items():
        perfil_usado = linhas[0][2].get("perfil", "padrao")
        pedido = Pedido.objects.create(comerciante=comerciante, fornecedor_id=fornecedor_id,
                                       perfil_usado=perfil_usado, endereco_entrega=endereco, pagamento=pagamento)
        total, prazo, dist = Decimal("0"), 0, 0
        for o, q, d in linhas:
            item = ItemPedido.objects.create(pedido=pedido, oferta=o, quantidade=q, preco_unitario=o.preco)
            # fotografa as alternativas vistas (dado de treino da IA) antes de baixar o estoque
            snap = registrar_escolha(item, d.get("pmax"), d.get("tmax"))
            prazo_total = km = 0
            if snap:
                e = snap["escolhida"]
                item.era_mais_barato, item.era_mais_rapido = snap["mais_barato"], snap["mais_rapido"]
                item.save(update_fields=["era_mais_barato", "era_mais_rapido"])
                prazo_total, km = e.prazo_total, int(e.dist)
            Oferta.objects.filter(pk=o.pk).update(estoque=F("estoque") - q)  # baixa automática do estoque
            total += o.preco * q
            prazo, dist = max(prazo, prazo_total), max(dist, km)
        pedido.total = total
        pedido.prazo_estimado_dias = prazo
        pedido.distancia_km = dist
        pedido.save()
        pedidos.append(pedido)
    return pedidos


@transaction.atomic
def avancar_status(pedido: Pedido) -> Pedido:
    prox = pedido.proximo_status
    if prox is None:
        raise ErroCompra("Este pedido não pode mais avançar.")
    pedido.status = prox
    if prox == Pedido.ENVIADO:
        pedido.enviado_em = timezone.now()
    elif prox == Pedido.ENTREGUE:
        pedido.entregue_em = timezone.now()
    pedido.save()
    return pedido


@transaction.atomic
def cancelar(pedido: Pedido) -> Pedido:
    if pedido.status not in (Pedido.NOVO, Pedido.CONFIRMADO):
        raise ErroCompra("Só é possível cancelar pedidos novos ou confirmados.")
    for item in pedido.itens.all():
        Oferta.objects.filter(pk=item.oferta_id).update(estoque=F("estoque") + item.quantidade)
    pedido.status = Pedido.CANCELADO
    pedido.save()
    return pedido


def avaliar(pedido: Pedido, nota: int, comentario: str = "") -> Avaliacao:
    """Avaliação verificada: só para pedido entregue e uma única vez."""
    if pedido.status != Pedido.ENTREGUE:
        raise ErroCompra("Só é possível avaliar pedidos entregues.")
    if Avaliacao.objects.filter(pedido=pedido).exists():
        raise ErroCompra("Este pedido já foi avaliado.")
    if not 1 <= int(nota) <= 5:
        raise ErroCompra("A nota deve ser de 1 a 5.")
    return Avaliacao.objects.create(pedido=pedido, nota=int(nota), comentario=comentario)
