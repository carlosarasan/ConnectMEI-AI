from django.contrib.auth.views import LogoutView
from django.urls import path

from . import views

app_name = "contas"
urlpatterns = [
    path("entrar/", views.EntrarView.as_view(), name="login"),
    path("sair/", LogoutView.as_view(), name="logout"),
    path("cadastro/", views.cadastro, name="cadastro"),
    path("inicio/", views.inicio, name="inicio"),
    path("perfil/", views.meu_perfil, name="perfil"),
]
