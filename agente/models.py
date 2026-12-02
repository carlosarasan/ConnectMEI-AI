"""Memória, tarefas e registro de ações do Agente de Compras.

Separação importante (pedido da proposta):
- RegrasAgente / RegraProduto = o que o comerciante DECLAROU (limites rígidos, nunca violados);
- o comportamento APRENDIDO continua nos modelos do app `inteligencia` (pesos, consumo, recomendação).
"""
from django.db import models
from django.utils import timezone


class RegrasAgente(models.Model):
    comerciante = models.OneToOneField("contas.Perfil", on_delete=models.CASCADE, related_name="regras_agente")
    agente_ativo = models.BooleanField("agente ativo", default=True,
                                       help_text="Desligado, o agente não cria sugestões sozinho (o chat continua).")
    preco_max_unitario = models.DecimalField("preço máximo por unidade (qualquer produto)", max_digits=10,
                                             decimal_places=2, null=True, blank=True)
    prazo_max_dias = models.PositiveIntegerField("prazo máximo de entrega (dias)", null=True, blank=True)
    nota_minima = models.DecimalField("avaliação mínima do fornecedor", max_digits=2, decimal_places=1,
                                      null=True, blank=True)
    distancia_max_km = models.PositiveIntegerField("distância máxima (km)", null=True, blank=True)
    orcamento_max_pedido = models.DecimalField("valor máximo por pedido (R$)", max_digits=12, decimal_places=2,
                                               null=True, blank=True)
    quantidade_max_pedido = models.PositiveIntegerField("quantidade máxima por item", null=True, blank=True)
    priorizar_regiao = models.BooleanField("priorizar fornecedores mais próximos", default=False)
    fornecedores_bloqueados = models.ManyToManyField("contas.Perfil", blank=True, related_name="bloqueado_por",
                                                     verbose_name="fornecedores que não quero usar")
    ultimo_ciclo = models.DateTimeField(null=True, blank=True)
    atualizado_em = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "regras do agente"
        verbose_name_plural = "regras do agente"

    def __str__(self):
        return f"Regras de {self.comerciante}"


class RegraProduto(models.Model):
    comerciante = models.ForeignKey("contas.Perfil", on_delete=models.CASCADE, related_name="regras_produto")
    produto = models.ForeignKey("catalogo.Produto", on_delete=models.CASCADE)
    preco_max = models.DecimalField("preço máximo por unidade", max_digits=10, decimal_places=2)

    class Meta:
        unique_together = ("comerciante", "produto")
        verbose_name = "limite de preço por produto"
        verbose_name_plural = "limites de preço por produto"

    def __str__(self):
        return f"{self.produto}: até R$ {self.preco_max}"


class EstoqueInformado(models.Model):
    """Contagem real informada pelo comerciante; corrige a estimativa do modelo de consumo."""
    comerciante = models.ForeignKey("contas.Perfil", on_delete=models.CASCADE, related_name="estoques_informados")
    produto = models.ForeignKey("catalogo.Produto", on_delete=models.CASCADE)
    quantidade = models.PositiveIntegerField()
    informado_em = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-informado_em"]


class TarefaAgente(models.Model):
    REPOSICAO, ATRASO, ECONOMIA, CONVERSA = "reposicao", "atraso", "economia", "conversa"
    TIPOS = [(REPOSICAO, "Reposição"), (ATRASO, "Entrega atrasada"), (ECONOMIA, "Oportunidade de economia"),
             (CONVERSA, "Pedido pelo chat")]
    PROPOSTA, APROVADA, EXECUTADA, DESCARTADA, EXPIRADA = "proposta", "aprovada", "executada", "descartada", "expirada"
    STATUS = [(PROPOSTA, "Aguardando você"), (APROVADA, "Aprovada – no carrinho"), (EXECUTADA, "Pedido feito"),
              (DESCARTADA, "Descartada"), (EXPIRADA, "Expirada")]
    ABERTAS = (PROPOSTA, APROVADA)

    comerciante = models.ForeignKey("contas.Perfil", on_delete=models.CASCADE, related_name="tarefas_agente")
    tipo = models.CharField(max_length=12, choices=TIPOS)
    status = models.CharField(max_length=12, choices=STATUS, default=PROPOSTA)
    chave = models.CharField(max_length=80, blank=True, help_text="Evita sugerir a mesma coisa duas vezes.")
    prioridade = models.PositiveSmallIntegerField(default=2)  # 1 = urgente
    titulo = models.CharField(max_length=160)
    resumo = models.TextField(blank=True)
    passos = models.JSONField(default=list, blank=True)   # raciocínio: objetivo → contexto → plano → verificação
    dados = models.JSONField(default=dict, blank=True)    # itens, alternativas, regras verificadas
    criada_em = models.DateTimeField(default=timezone.now)
    decidida_em = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["prioridade", "-criada_em"]
        verbose_name = "tarefa do agente"
        verbose_name_plural = "tarefas do agente"

    def __str__(self):
        return self.titulo

    @property
    def aberta(self):
        return self.status in self.ABERTAS

    @property
    def tem_compra(self):
        return bool(self.dados.get("itens"))


class RegistroAcao(models.Model):
    """Trilha de auditoria: tudo o que o agente consultou, sugeriu e o que o comerciante decidiu."""
    AGENTE, USUARIO, SISTEMA = "agente", "usuario", "sistema"
    ATORES = [(AGENTE, "Agente"), (USUARIO, "Você"), (SISTEMA, "Sistema")]

    comerciante = models.ForeignKey("contas.Perfil", on_delete=models.CASCADE, related_name="acoes_agente")
    tarefa = models.ForeignKey(TarefaAgente, on_delete=models.SET_NULL, null=True, blank=True, related_name="acoes")
    ator = models.CharField(max_length=8, choices=ATORES)
    acao = models.CharField(max_length=60)
    descricao = models.CharField(max_length=300)
    dados = models.JSONField(default=dict, blank=True)
    criado_em = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["-criado_em", "-pk"]
        verbose_name = "registro de ação"
        verbose_name_plural = "registro de ações"

    def __str__(self):
        return f"{self.get_ator_display()}: {self.descricao}"


class MensagemAgente(models.Model):
    USUARIO, AGENTE = "usuario", "agente"
    comerciante = models.ForeignKey("contas.Perfil", on_delete=models.CASCADE, related_name="mensagens_agente")
    papel = models.CharField(max_length=8, choices=[(USUARIO, "Você"), (AGENTE, "Agente")])
    texto = models.TextField()
    tarefa = models.ForeignKey(TarefaAgente, on_delete=models.SET_NULL, null=True, blank=True)
    meta = models.JSONField(default=dict, blank=True)  # motor usado e ferramentas chamadas
    criado_em = models.DateTimeField(default=timezone.now)

    class Meta:
        ordering = ["criado_em", "pk"]
