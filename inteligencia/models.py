"""Dados de treino da IA: o conjunto de alternativas visto em cada compra."""
from django.db import models


class ConjuntoEscolha(models.Model):
    """Uma decisão de compra: entre estas alternativas, o comerciante escolheu uma."""
    item = models.OneToOneField("pedidos.ItemPedido", on_delete=models.CASCADE, related_name="conjunto")
    comerciante = models.ForeignKey("contas.Perfil", on_delete=models.CASCADE, related_name="escolhas")
    produto = models.ForeignKey("catalogo.Produto", on_delete=models.CASCADE)
    preco_max = models.FloatField(help_text="limite de preço usado na normalização")
    prazo_max = models.PositiveIntegerField(help_text="limite de prazo usado na normalização")
    criado_em = models.DateTimeField()

    class Meta:
        verbose_name = "conjunto de escolha"
        verbose_name_plural = "conjuntos de escolha"
        ordering = ["-criado_em"]

    def __str__(self):
        return f"{self.comerciante} · {self.produto} · {self.alternativas.count()} alternativas"


class AlternativaEscolha(models.Model):
    conjunto = models.ForeignKey(ConjuntoEscolha, on_delete=models.CASCADE, related_name="alternativas")
    fornecedor = models.ForeignKey("contas.Perfil", on_delete=models.CASCADE, related_name="+")
    preco = models.FloatField()
    distancia_km = models.FloatField()
    prazo_total = models.PositiveIntegerField()
    nota = models.FloatField()
    escolhida = models.BooleanField(default=False)

    class Meta:
        verbose_name = "alternativa"

    def __str__(self):
        return f"{self.fornecedor} R$ {self.preco:.2f} {self.prazo_total}d{' ✓' if self.escolhida else ''}"
