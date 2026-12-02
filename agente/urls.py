from django.urls import path

from . import views

app_name = "agente"
urlpatterns = [
    path("", views.painel, name="painel"),
    path("verificar/", views.verificar, name="verificar"),
    path("mensagem/", views.mensagem, name="mensagem"),
    path("conversa/limpar/", views.limpar_conversa, name="limpar_conversa"),
    path("tarefa/<int:pk>/aprovar/", views.aprovar, name="aprovar"),
    path("tarefa/<int:pk>/descartar/", views.descartar, name="descartar"),
    path("regras/", views.regras, name="regras"),
    path("regras/produto/", views.regra_produto, name="regra_produto"),
    path("regras/produto/<int:pk>/remover/", views.remover_regra_produto, name="remover_regra_produto"),
    path("estoque/", views.informar_estoque, name="estoque"),
    path("historico/", views.historico, name="historico"),
]
