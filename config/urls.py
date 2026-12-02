from django.contrib import admin
from django.urls import include, path

from contas.views import home

admin.site.site_header = "ConnectMEI AI – Administração"
admin.site.site_title = "ConnectMEI AI"
admin.site.index_title = "Dados e moderação do marketplace"

urlpatterns = [
    path("", home, name="home"),
    path("admin/", admin.site.urls),
    path("contas/", include("contas.urls")),
    path("catalogo/", include("catalogo.urls")),
    path("busca/", include("busca.urls")),
    path("grafo/", include("grafo.urls")),
    path("painel/", include("painel.urls")),
    path("ia/", include("inteligencia.urls")),
    path("agente/", include("agente.urls")),
    path("", include("pedidos.urls")),
]
