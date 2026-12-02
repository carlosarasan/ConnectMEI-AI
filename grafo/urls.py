from django.urls import path

from . import views

app_name = "grafo"
urlpatterns = [
    path("", views.visualizar, name="visualizar"),
    path("dados.json", views.dados, name="dados"),
]
