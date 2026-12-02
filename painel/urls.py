from django.urls import path

from . import views

app_name = "painel"
urlpatterns = [
    path("loja/", views.loja, name="loja"),
    path("fornecedor/", views.fornecedor, name="fornecedor"),
]
