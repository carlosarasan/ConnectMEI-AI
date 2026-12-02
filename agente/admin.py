from django.contrib import admin

from .models import EstoqueInformado, MensagemAgente, RegistroAcao, RegrasAgente, RegraProduto, TarefaAgente


@admin.register(TarefaAgente)
class TarefaAdmin(admin.ModelAdmin):
    list_display = ("titulo", "comerciante", "tipo", "status", "criada_em")
    list_filter = ("tipo", "status")


@admin.register(RegistroAcao)
class RegistroAdmin(admin.ModelAdmin):
    list_display = ("criado_em", "comerciante", "ator", "acao", "descricao")
    list_filter = ("ator", "acao")
    search_fields = ("descricao",)

    def has_change_permission(self, request, obj=None):  # trilha de auditoria é somente leitura
        return False


admin.site.register([RegrasAgente, RegraProduto, EstoqueInformado, MensagemAgente])
