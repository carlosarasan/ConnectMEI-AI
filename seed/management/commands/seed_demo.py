"""python manage.py seed_demo – cria tudo o que a demonstração precisa (Seção 12).

Distâncias aproximadas por rodovia; demais dados fictícios. As datas do histórico
são relativas a hoje, para que o alerta de reposição apareça no dia da banca.
"""
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.contrib.auth.models import User
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from catalogo.models import Categoria, LigacaoRegiao, Oferta, Produto, Regiao
from contas.models import Perfil
from grafo.construtor import invalidar
from pedidos.models import Avaliacao, ItemPedido, Pedido

SENHA_DEMO = "demo1234"

REGIOES = [
    ("Januária", "MG", -15.4889, -44.3619),
    ("Montes Claros", "MG", -16.7350, -43.8617),
    ("Janaúba", "MG", -15.8025, -43.3089),
    ("Pirapora", "MG", -17.3450, -44.9419),
    ("Belo Horizonte", "MG", -19.9167, -43.9345),
    ("São Paulo", "SP", -23.5505, -46.6333),
]
LIGACOES = [
    ("Januária", "Montes Claros", 170),
    ("Montes Claros", "Janaúba", 130),
    ("Montes Claros", "Pirapora", 170),
    ("Montes Claros", "Belo Horizonte", 430),
    ("Pirapora", "Belo Horizonte", 340),
    ("Belo Horizonte", "São Paulo", 585),
]
PRODUTOS = [
    ("Camiseta básica", "Camiseta 100% algodão, gola careca, várias cores."),
    ("Camiseta polo", "Polo piquet com bordado opcional."),
    ("Calça jeans", "Jeans 12 oz, modelagem reta."),
    ("Moletom", "Moletom flanelado com capuz."),
    ("Boné", "Boné aba curva, regulagem traseira."),
]
# usuário, código, nome, cidade
FORNECEDORES = [
    ("f1", "F1", "Confecções Norte", "Montes Claros"),
    ("f2", "F2", "Malharia BH", "Belo Horizonte"),
    ("f3", "F3", "Têxtil Paulista", "São Paulo"),
    ("f4", "F4", "Camisaria Januária", "Januária"),
    ("f5", "F5", "Moletons Janaúba", "Janaúba"),
    ("f6", "F6", "Jeans Montes Claros", "Montes Claros"),
    ("f7", "F7", "Acessórios BH", "Belo Horizonte"),
    ("f8", "F8", "Têxtil Pirapora", "Pirapora"),
]
# fornecedor, produto, preço, estoque, produção (dias), pedido mínimo
# Camiseta básica: prazo total a partir de Januária = F1 3 · F2 5 · F3 8 · F4 1 (seção 12)
OFERTAS = [
    ("F1", "Camiseta básica", "22.00", 1500, 2, 50),
    ("F2", "Camiseta básica", "18.00", 2000, 3, 50),
    ("F3", "Camiseta básica", "15.00", 5000, 4, 100),
    ("F4", "Camiseta básica", "27.00", 600, 1, 20),
    ("F1", "Camiseta polo", "34.00", 800, 3, 30),
    ("F2", "Calça jeans", "62.00", 700, 5, 20),
    ("F3", "Moletom", "49.00", 1200, 6, 50),
    ("F4", "Boné", "24.00", 300, 3, 10),
    ("F5", "Moletom", "50.00", 500, 6, 20),
    ("F5", "Calça jeans", "68.00", 300, 4, 10),
    ("F6", "Calça jeans", "58.00", 900, 4, 30),
    ("F7", "Boné", "26.00", 1000, 0, 20),  # pronta entrega
    ("F7", "Camiseta polo", "31.00", 600, 3, 30),
    ("F8", "Camiseta polo", "29.00", 700, 4, 30),
    ("F8", "Moletom", "52.00", 400, 4, 20),
]
LOJAS = [
    ("ana", "LA", "Loja da Ana", "Januária", "(38) 99999-0001"),
    ("lojab", "LB", "Loja B – Bazar Central", "Januária", "(38) 99999-0002"),
    ("lojac", "LC", "Loja C – Moda Sertão", "Montes Claros", "(38) 99999-0003"),
    ("lojad", "LD", "Loja D – Estilo Norte", "Janaúba", "(38) 99999-0004"),
    ("lojae", "LE", "Loja E – Vista Bem", "Pirapora", "(38) 99999-0005"),
    ("lojaf", "LF", "Loja F – Casa das Malhas", "Belo Horizonte", "(31) 99999-0006"),
]

# (loja, fornecedor, produto, quantidade, dias atrás, status, nota, comentário, contexto da busca)
# contexto = (preço máx., prazo máx.) digitados na busca; None = sem limites (só quantidade).
# As flags era_mais_barato/rapido e o conjunto de alternativas (treino da IA) são CALCULADOS
# a partir das ofertas, não digitados. Planejado para: Loja da Ana com perfil Economia
# (4 de 5), camisetas a cada ~30 dias, Jaccard 0,5 com a Loja B ({F2,F5,F7} × {F2,F5,F8});
# notas F1 4,5 · F2 4,2 · F3 4,6 · F4 4,8; Loja C com camisetas em quantidades variadas
# (mostra o ganho do modelo de taxa de consumo).
CAMISETA = (25, 7)
HISTORICO = [
    # Loja da Ana
    ("LA", "F5", "Moletom", 40, 150, "entregue", 5, "Moletom ótimo, chegou certinho.", (60, 7)),
    ("LA", "F7", "Boné", 60, 120, "entregue", 4, "Rápido, como precisava.", (30, 5)),
    ("LA", "F2", "Camiseta básica", 100, 115, "entregue", None, "", CAMISETA),
    ("LA", "F2", "Camiseta básica", 100, 84, "entregue", 4, "Bom preço, qualidade ok.", CAMISETA),
    ("LA", "F2", "Camiseta básica", 100, 54, "entregue", 4, "Mais uma vez bom custo.", CAMISETA),
    ("LA", "F2", "Camiseta básica", 100, 24, "entregue", 4, "Entrega dentro do prazo.", CAMISETA),
    ("LA", "F7", "Boné", 50, 10, "enviado", None, "", (30, 5)),  # atrasado → o agente avisa
    # Loja B
    ("LB", "F2", "Camiseta básica", 80, 160, "entregue", 4, "Atendeu bem.", CAMISETA),
    ("LB", "F5", "Moletom", 30, 130, "entregue", 4, "", (60, 10)),
    ("LB", "F8", "Camiseta polo", 60, 100, "entregue", 5, "Polo excelente!", None),
    ("LB", "F8", "Moletom", 40, 45, "entregue", 5, "Recomendo a Têxtil Pirapora.", None),
    # Loja C
    ("LC", "F1", "Camiseta polo", 120, 170, "entregue", 5, "Pertinho e caprichado.", None),
    ("LC", "F3", "Camiseta básica", 300, 160, "entregue", 5, "Preço imbatível.", None),
    ("LC", "F3", "Camiseta básica", 200, 120, "entregue", 5, "Sempre bom.", None),
    ("LC", "F3", "Camiseta básica", 300, 93, "entregue", 4, "Atrasou um dia.", None),
    ("LC", "F3", "Camiseta básica", 250, 53, "entregue", None, "", None),
    ("LC", "F3", "Moletom", 100, 70, "entregue", 4, "Demorou um pouco.", None),
    # Loja D
    # Loja D – perfil Urgência: paga mais para receber antes
    ("LD", "F1", "Camiseta polo", 60, 110, "entregue", 4, "Bom.", None),
    ("LD", "F4", "Camiseta básica", 60, 95, "entregue", None, "", None),
    ("LD", "F4", "Camiseta básica", 50, 80, "entregue", 5, "Super rápido.", (30, 5)),
    ("LD", "F4", "Boné", 30, 35, "entregue", 4, "", (25, 5)),
    # Loja E
    ("LE", "F2", "Calça jeans", 40, 150, "entregue", 5, "Jeans de qualidade.", None),
    ("LE", "F3", "Camiseta básica", 250, 120, "entregue", 5, "", None),
    ("LE", "F4", "Camiseta básica", 40, 60, "entregue", 5, "Rápido e bom.", (30, 4)),
    ("LE", "F1", "Camiseta básica", 100, 28, "entregue", None, "", None),
    # Loja F
    # Loja F – valoriza nota e prazo
    ("LF", "F4", "Camiseta básica", 30, 125, "entregue", 5, "", (30, 4)),
    ("LF", "F4", "Camiseta básica", 40, 90, "entregue", 5, "Qualidade impecável.", (30, 4)),
    ("LF", "F7", "Boné", 20, 50, "entregue", 5, "Pronta entrega!", None),
    # Pedidos em andamento (para o fornecedor confirmar/enviar na demonstração)
    ("LB", "F1", "Camiseta básica", 80, 1, "novo", None, "", None),
    ("LC", "F1", "Camiseta polo", 40, 3, "confirmado", None, "", None),
    ("LD", "F5", "Moletom", 25, 5, "enviado", None, "", None),
    ("LF", "F7", "Boné", 50, 2, "novo", None, "", None),
]


class Command(BaseCommand):
    help = "Apaga e recria os dados de demonstração (regiões, produtos, fornecedores, lojas e histórico)."

    def add_arguments(self, parser):
        parser.add_argument("--manter", action="store_true", help="Não apagar dados existentes.")

    @transaction.atomic
    def handle(self, *args, **opts):
        if not opts["manter"]:
            Avaliacao.objects.all().delete()
            ItemPedido.objects.all().delete()
            Pedido.objects.all().delete()
            Oferta.objects.all().delete()
            Perfil.objects.all().delete()
            User.objects.filter(is_superuser=False).delete()
            Produto.objects.all().delete()
            Categoria.objects.all().delete()
            LigacaoRegiao.objects.all().delete()
            Regiao.objects.all().delete()

        regioes = {}
        for nome, uf, lat, lng in REGIOES:
            regioes[nome], _ = Regiao.objects.get_or_create(nome=nome, uf=uf, defaults={"latitude": lat, "longitude": lng})
        for a, b, km in LIGACOES:
            LigacaoRegiao.objects.get_or_create(origem=regioes[a], destino=regioes[b], defaults={"distancia_km": km})

        vest, _ = Categoria.objects.get_or_create(nome="Vestuário")
        produtos = {}
        for nome, desc in PRODUTOS:
            produtos[nome], _ = Produto.objects.get_or_create(nome=nome, defaults={"categoria": vest, "descricao": desc})

        perfis = {}

        def criar(username, codigo, nome, cidade, tipo, tel=""):
            user, criado = User.objects.get_or_create(username=username)
            if criado:
                user.set_password(SENHA_DEMO)
                user.save()
            p, _ = Perfil.objects.get_or_create(usuario=user, defaults={
                "tipo": tipo, "nome_negocio": nome, "regiao": regioes[cidade], "telefone": tel, "codigo": codigo})
            perfis[codigo] = p

        for username, codigo, nome, cidade in FORNECEDORES:
            criar(username, codigo, nome, cidade, Perfil.FORNECEDOR, "(38) 3221-00" + codigo[1:].zfill(2))
        for username, codigo, nome, cidade, tel in LOJAS:
            criar(username, codigo, nome, cidade, Perfil.COMERCIANTE, tel)

        ofertas = {}
        for f, prod, preco, estoque, prazo, minimo in OFERTAS:
            ofertas[(f, prod)], _ = Oferta.objects.get_or_create(
                fornecedor=perfis[f], produto=produtos[prod],
                defaults={"preco": Decimal(preco), "estoque": estoque, "prazo_producao_dias": prazo, "pedido_minimo": minimo})

        if not User.objects.filter(username="admin").exists():
            User.objects.create_superuser("admin", "", "admin1234")

        hoje = timezone.localdate()
        tz = timezone.get_current_timezone()
        if not Pedido.objects.exists():
            criados = []
            for loja, f, prod, q, dias, status, nota, coment, ctx in HISTORICO:
                quando = timezone.make_aware(datetime.combine(hoje - timedelta(days=dias), time(10, 0)), tz)
                o = ofertas[(f, prod)]
                ped = Pedido.objects.create(
                    comerciante=perfis[loja], fornecedor=perfis[f], criado_em=quando, status=status,
                    total=o.preco * q, endereco_entrega=f"{perfis[loja].nome_negocio} – {perfis[loja].regiao}",
                )
                item = ItemPedido.objects.create(pedido=ped, oferta=o, quantidade=q, preco_unitario=o.preco)
                if nota:
                    Avaliacao.objects.create(pedido=ped, nota=nota, comentario=coment,
                                             criada_em=quando + timedelta(days=8))
                criados.append((item, ctx))
            self._escolhas(criados)
            self._datas_entrega()
        self._regras_agente(perfis, produtos)

        invalidar()
        self.stdout.write(self.style.SUCCESS(
            f"Dados de demonstração criados: {Regiao.objects.count()} regiões, {Produto.objects.count()} produtos, "
            f"{Perfil.objects.filter(tipo='fornecedor').count()} fornecedores, "
            f"{Perfil.objects.filter(tipo='comerciante').count()} lojas, {Pedido.objects.count()} pedidos."))
        self.stdout.write(f"Logins (senha '{SENHA_DEMO}'): ana, lojab…lojaf, f1…f8 · admin / admin1234")

    def _datas_entrega(self):
        for p in Pedido.objects.filter(status__in=[Pedido.ENVIADO, Pedido.ENTREGUE]):
            p.enviado_em = p.criado_em + timedelta(days=max(1, p.prazo_estimado_dias // 2))
            if p.status == Pedido.ENTREGUE:
                p.entregue_em = p.criado_em + timedelta(days=p.prazo_estimado_dias)
            Pedido.objects.filter(pk=p.pk).update(enviado_em=p.enviado_em, entregue_em=p.entregue_em)

    def _regras_agente(self, perfis, produtos):
        """Memória declarada da Ana (exemplo da proposta do agente)."""
        from agente.models import RegrasAgente, RegraProduto
        RegrasAgente.objects.update_or_create(comerciante=perfis["LA"], defaults={
            "prazo_max_dias": 7, "nota_minima": Decimal("4.0")})
        RegraProduto.objects.update_or_create(comerciante=perfis["LA"], produto=produtos["Camiseta básica"],
                                              defaults={"preco_max": Decimal("20")})

    def _escolhas(self, criados):
        """Registra o conjunto de alternativas de cada compra (treino da IA), as flags
        era_mais_barato/rapido, o perfil usado, o prazo e a distância (Dijkstra)."""
        from inteligencia.escolha import registrar
        from inteligencia.perfil import voto
        invalidar()
        for item, ctx in criados:
            snap = registrar(item, *(ctx or (None, None)))
            if not snap:
                continue
            e = snap["escolhida"]
            ItemPedido.objects.filter(pk=item.pk).update(era_mais_barato=snap["mais_barato"],
                                                         era_mais_rapido=snap["mais_rapido"])
            Pedido.objects.filter(pk=item.pedido_id).update(
                perfil_usado=voto(snap["mais_barato"], snap["mais_rapido"]),
                prazo_estimado_dias=e.prazo_total, distancia_km=int(e.dist))
