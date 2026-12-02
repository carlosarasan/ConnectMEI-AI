from django.contrib import admin

from .models import AlternativaEscolha, ConjuntoEscolha


class AlternativaInline(admin.TabularInline):
    model = AlternativaEscolha
    extra = 0


@admin.register(ConjuntoEscolha)
class ConjuntoEscolhaAdmin(admin.ModelAdmin):
    """Dados de treino do modelo de escolha (auditáveis pela banca)."""
    list_display = ("comerciante", "produto", "preco_max", "prazo_max", "criado_em")
    list_filter = ("comerciante", "produto")
    inlines = [AlternativaInline]
