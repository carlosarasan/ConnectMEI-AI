from django.conf import settings
from django.db import models


class Perfil(models.Model):
    COMERCIANTE = "comerciante"
    FORNECEDOR = "fornecedor"
    TIPOS = [(COMERCIANTE, "Comerciante"), (FORNECEDOR, "Fornecedor")]

    usuario = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="perfil")
    tipo = models.CharField(max_length=12, choices=TIPOS)
    nome_negocio = models.CharField("nome do negócio", max_length=120)
    regiao = models.ForeignKey("catalogo.Regiao", on_delete=models.PROTECT, related_name="perfis", verbose_name="cidade")
    telefone = models.CharField(max_length=30, blank=True)
    codigo = models.CharField("código curto", max_length=10, blank=True, help_text="Ex.: F1, F2 (usado nos slides)")

    class Meta:
        verbose_name_plural = "perfis"
        ordering = ["nome_negocio"]

    def __str__(self):
        return self.nome_negocio

    @property
    def is_fornecedor(self):
        return self.tipo == self.FORNECEDOR

    @property
    def is_comerciante(self):
        return self.tipo == self.COMERCIANTE

    @property
    def rotulo(self):
        return f"{self.nome_negocio} ({self.codigo})" if self.codigo else self.nome_negocio
