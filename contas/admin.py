from django.contrib import admin

from .models import Perfil


@admin.register(Perfil)
class PerfilAdmin(admin.ModelAdmin):
    list_display = ("nome_negocio", "codigo", "tipo", "regiao", "usuario", "telefone")
    list_filter = ("tipo", "regiao")
    search_fields = ("nome_negocio", "usuario__username", "codigo")
