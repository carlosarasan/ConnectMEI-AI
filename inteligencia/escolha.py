"""Grava o conjunto de alternativas de uma compra (dado de treino do modelo de escolha)."""
from busca.servicos import snapshot_escolha

from .models import AlternativaEscolha, ConjuntoEscolha


def registrar(item, preco_max=None, prazo_max=None):
    """Cria o ConjuntoEscolha do item e devolve o snapshot (ou None se não houver rota)."""
    pedido = item.pedido
    s = snapshot_escolha(item.oferta, pedido.comerciante.regiao_id, item.quantidade, preco_max, prazo_max)
    if s is None:
        return None
    ConjuntoEscolha.objects.filter(item=item).delete()
    conj = ConjuntoEscolha.objects.create(
        item=item, comerciante=pedido.comerciante, produto_id=item.oferta.produto_id,
        preco_max=s["preco_max"], prazo_max=s["prazo_max"], criado_em=pedido.criado_em)
    AlternativaEscolha.objects.bulk_create([
        AlternativaEscolha(conjunto=conj, fornecedor_id=o.fornecedor, preco=o.preco, distancia_km=o.dist,
                           prazo_total=o.prazo_total, nota=o.nota, escolhida=o is s["escolhida"])
        for o in s["alternativas"]
    ])
    return s
