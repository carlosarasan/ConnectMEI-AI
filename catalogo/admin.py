from django.contrib import admin

from .models import Categoria, LigacaoRegiao, Oferta, Produto, Regiao


@admin.register(Regiao)
class RegiaoAdmin(admin.ModelAdmin):
    list_display = ("nome", "uf", "latitude", "longitude")
    search_fields = ("nome",)


@admin.register(LigacaoRegiao)
class LigacaoAdmin(admin.ModelAdmin):
    list_display = ("origem", "destino", "distancia_km")
    list_filter = ("origem",)


@admin.register(Categoria)
class CategoriaAdmin(admin.ModelAdmin):
    list_display = ("nome", "categoria_pai")


@admin.register(Produto)
class ProdutoAdmin(admin.ModelAdmin):
    list_display = ("nome", "categoria")
    list_filter = ("categoria",)
    search_fields = ("nome",)


@admin.register(Oferta)
class OfertaAdmin(admin.ModelAdmin):
    list_display = ("fornecedor", "produto", "preco", "estoque", "prazo_producao_dias", "pedido_minimo", "ativa")
    list_filter = ("ativa", "produto", "fornecedor")
    list_editable = ("ativa",)
