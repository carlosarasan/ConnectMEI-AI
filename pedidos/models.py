from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.utils import timezone


class Pedido(models.Model):
    NOVO, CONFIRMADO, ENVIADO, ENTREGUE, CANCELADO = "novo", "confirmado", "enviado", "entregue", "cancelado"
    STATUS = [(NOVO, "Novo"), (CONFIRMADO, "Confirmado"), (ENVIADO, "Enviado"),
              (ENTREGUE, "Entregue"), (CANCELADO, "Cancelado")]
    PROXIMO = {NOVO: CONFIRMADO, CONFIRMADO: ENVIADO, ENVIADO: ENTREGUE}
    PERFIS = [("padrao", "Padrão"), ("economia", "Economia"), ("urgencia", "Urgência"), ("ia", "Personalizado (IA)")]

    comerciante = models.ForeignKey("contas.Perfil", on_delete=models.PROTECT, related_name="pedidos_feitos")
    fornecedor = models.ForeignKey("contas.Perfil", on_delete=models.PROTECT, related_name="pedidos_recebidos")
    criado_em = models.DateTimeField(default=timezone.now)
    status = models.CharField(max_length=12, choices=STATUS, default=NOVO)
    perfil_usado = models.CharField(max_length=10, choices=PERFIS, default="padrao")
    total = models.DecimalField(max_digits=12, decimal_places=2, default=0)
    endereco_entrega = models.CharField(max_length=200, blank=True)
    prazo_estimado_dias = models.PositiveIntegerField(default=0)
    distancia_km = models.PositiveIntegerField(default=0)
    pagamento = models.CharField(max_length=20, default="pix_simulado")
    atualizado_em = models.DateTimeField(auto_now=True)
    enviado_em = models.DateTimeField(null=True, blank=True)
    entregue_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-criado_em"]

    def __str__(self):
        return f"Pedido #{self.pk} – {self.comerciante} → {self.fornecedor}"

    @property
    def entrega_prevista(self):
        return (self.criado_em + timezone.timedelta(days=self.prazo_estimado_dias)).date()

    @property
    def proximo_status(self):
        return self.PROXIMO.get(self.status)

    @property
    def pode_avaliar(self):
        return self.status == self.ENTREGUE and not hasattr(self, "avaliacao")


class ItemPedido(models.Model):
    pedido = models.ForeignKey(Pedido, on_delete=models.CASCADE, related_name="itens")
    oferta = models.ForeignKey("catalogo.Oferta", on_delete=models.PROTECT, related_name="itens")
    quantidade = models.PositiveIntegerField()
    preco_unitario = models.DecimalField(max_digits=10, decimal_places=2)
    era_mais_barato = models.BooleanField(default=False)
    era_mais_rapido = models.BooleanField(default=False)

    @property
    def subtotal(self):
        return self.quantidade * self.preco_unitario

    def __str__(self):
        return f"{self.quantidade} × {self.oferta.produto}"


class Avaliacao(models.Model):
    pedido = models.OneToOneField(Pedido, on_delete=models.CASCADE, related_name="avaliacao")
    nota = models.PositiveSmallIntegerField(validators=[MinValueValidator(1), MaxValueValidator(5)])
    comentario = models.TextField(blank=True)
    criada_em = models.DateTimeField(default=timezone.now)

    class Meta:
        verbose_name = "avaliação"
        verbose_name_plural = "avaliações"
        ordering = ["-criada_em"]

    def __str__(self):
        return f"{self.nota}★ – pedido #{self.pedido_id}"
