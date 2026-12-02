from django.urls import path

from . import views

app_name = "pedidos"
urlpatterns = [
    path("carrinho/", views.ver_carrinho, name="carrinho"),
    path("carrinho/adicionar/", views.adicionar, name="adicionar"),
    path("carrinho/atualizar/", views.atualizar, name="atualizar"),
    path("checkout/", views.checkout, name="checkout"),
    path("pedidos/", views.meus_pedidos, name="meus"),
    path("pedidos/<int:pk>/avaliar/", views.avaliar, name="avaliar"),
    path("pedidos/<int:pk>/cancelar/", views.cancelar_meu, name="cancelar"),
    path("pedidos/<int:pk>/comprar-de-novo/", views.comprar_de_novo, name="comprar_de_novo"),
    path("pedidos-recebidos/", views.recebidos, name="recebidos"),
    path("pedidos-recebidos/<int:pk>/avancar/", views.avancar, name="avancar"),
]
