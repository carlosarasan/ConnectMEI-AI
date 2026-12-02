from django.conf import settings
from django.core.validators import MinValueValidator
from django.db import models


class Regiao(models.Model):
    nome = models.CharField(max_length=80)
    uf = models.CharField(max_length=2)
    latitude = models.FloatField()
    longitude = models.FloatField()

    class Meta:
        verbose_name = "região"
        verbose_name_plural = "regiões"
        ordering = ["nome"]
        unique_together = [("nome", "uf")]

    def __str__(self):
        return f"{self.nome} – {self.uf}"


class LigacaoRegiao(models.Model):
    """Aresta 'ligada a' (Região–Região). O peso (km) é usado pelo Dijkstra."""
    origem = models.ForeignKey(Regiao, on_delete=models.CASCADE, related_name="ligacoes_saida")
    destino = models.ForeignKey(Regiao, on_delete=models.CASCADE, related_name="ligacoes_entrada")
    distancia_km = models.PositiveIntegerField(validators=[MinValueValidator(1)])

    class Meta:
        verbose_name = "ligação entre regiões"
        verbose_name_plural = "ligações entre regiões"
        unique_together = [("origem", "destino")]

    def __str__(self):
        return f"{self.origem.nome} ↔ {self.destino.nome} ({self.distancia_km} km)"


class Categoria(models.Model):
    nome = models.CharField(max_length=80, unique=True)
    categoria_pai = models.ForeignKey("self", null=True, blank=True, on_delete=models.SET_NULL, related_name="subcategorias")

    class Meta:
        ordering = ["nome"]

    def __str__(self):
        return self.nome


class Produto(models.Model):
    nome = models.CharField(max_length=120, unique=True)
    categoria = models.ForeignKey(Categoria, on_delete=models.PROTECT, related_name="produtos")
    descricao = models.TextField(blank=True)

    class Meta:
        ordering = ["nome"]

    def __str__(self):
        return self.nome


class Oferta(models.Model):
    """Aresta 'oferece' (Fornecedor–Produto)."""
    fornecedor = models.ForeignKey("contas.Perfil", on_delete=models.CASCADE, related_name="ofertas",
                                   limit_choices_to={"tipo": "fornecedor"})
    produto = models.ForeignKey(Produto, on_delete=models.PROTECT, related_name="ofertas")
    preco = models.DecimalField("preço (R$/un)", max_digits=10, decimal_places=2, validators=[MinValueValidator(0.01)])
    estoque = models.PositiveIntegerField()
    prazo_producao_dias = models.PositiveIntegerField("prazo de produção (dias)")
    pedido_minimo = models.PositiveIntegerField("pedido mínimo (un)", default=1, validators=[MinValueValidator(1)])
    ativa = models.BooleanField(default=True)

    class Meta:
        unique_together = [("fornecedor", "produto")]
        ordering = ["produto__nome"]

    def __str__(self):
        return f"{self.fornecedor.nome_negocio} – {self.produto.nome} (R$ {self.preco})"
