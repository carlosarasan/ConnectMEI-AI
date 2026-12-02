"""python manage.py agente_ciclo – roda o modo proativo para todas as lojas (ex.: agendado 1×/dia)."""
from django.core.management.base import BaseCommand

from agente.planejador import ciclo
from contas.models import Perfil


class Command(BaseCommand):
    help = "Executa o ciclo proativo do Agente de Compras para todas as lojas."

    def handle(self, *args, **opts):
        total = 0
        for loja in Perfil.objects.filter(tipo=Perfil.COMERCIANTE):
            novas = ciclo(loja, forcar=True)
            total += len(novas)
            for t in novas:
                self.stdout.write(f"  {loja.nome_negocio}: {t.titulo}")
        self.stdout.write(self.style.SUCCESS(f"{total} sugestão(ões) nova(s)."))
