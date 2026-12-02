from django.contrib import admin

from .models import Avaliacao, ItemPedido, Pedido


class ItemInline(admin.TabularInline):
    model = ItemPedido
    extra = 0


@admin.register(Pedido)
class PedidoAdmin(admin.ModelAdmin):
    list_display = ("id", "comerciante", "fornecedor", "status", "perfil_usado", "total", "criado_em")
    list_filter = ("status", "perfil_usado", "fornecedor")
    date_hierarchy = "criado_em"
    inlines = [ItemInline]


@admin.register(Avaliacao)
class AvaliacaoAdmin(admin.ModelAdmin):
    """Moderação de avaliações (RF24)."""
    list_display = ("pedido", "nota", "comentario", "criada_em")
    list_filter = ("nota",)
    search_fields = ("comentario",)
