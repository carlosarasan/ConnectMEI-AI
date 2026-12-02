from django.urls import path

from . import views

app_name = "catalogo"
urlpatterns = [
    path("minhas-ofertas/", views.minhas_ofertas, name="ofertas"),
    path("minhas-ofertas/<int:pk>/", views.editar_oferta, name="editar_oferta"),
    path("fornecedores/<int:pk>/", views.detalhe_fornecedor, name="fornecedor"),
]
