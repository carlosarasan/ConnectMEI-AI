from django.db.models.signals import post_delete, post_save

from . import construtor


def conectar():
    from catalogo.models import LigacaoRegiao, Oferta, Produto, Regiao
    from contas.models import Perfil
    from pedidos.models import Avaliacao, Pedido

    for model in (Regiao, LigacaoRegiao, Produto, Oferta, Perfil, Pedido, Avaliacao):
        post_save.connect(construtor.invalidar, sender=model, dispatch_uid=f"grafo-save-{model.__name__}")
        post_delete.connect(construtor.invalidar, sender=model, dispatch_uid=f"grafo-del-{model.__name__}")
