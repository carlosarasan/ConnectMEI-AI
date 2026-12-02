from .carrinho import CHAVE


def carrinho(request):
    ctx = {"carrinho_qtd": len(request.session.get(CHAVE, {})) if hasattr(request, "session") else 0,
           "alertas_qtd": 0, "pedidos_novos_qtd": 0, "agente_qtd": 0}
    user = getattr(request, "user", None)
    perfil = getattr(user, "perfil", None) if user and user.is_authenticated else None
    if perfil is not None:
        if perfil.is_comerciante:
            from inteligencia.reposicao import alertas
            try:
                ctx["alertas_qtd"] = len(alertas(perfil))
            except Exception:  # nunca quebrar a navegação por causa do alerta
                ctx["alertas_qtd"] = 0
            from agente.models import TarefaAgente
            ctx["agente_qtd"] = TarefaAgente.objects.filter(comerciante=perfil, status=TarefaAgente.PROPOSTA).count()
        else:
            from .models import Pedido
            ctx["pedidos_novos_qtd"] = Pedido.objects.filter(fornecedor=perfil, status=Pedido.NOVO).count()
    return ctx
