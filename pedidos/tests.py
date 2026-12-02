"""Fluxo de compra: carrinho → checkout → pedido criado → estoque baixado → avaliação só após entrega."""
import os

from django.core.management import call_command
from django.test import TestCase

from grafo.construtor import invalidar
from django.urls import reverse

from catalogo.models import Oferta, Produto
from contas.models import Perfil

from . import servicos
from .models import Pedido


class FluxoCompraTest(TestCase):
    def _pre_setup(self):
        super()._pre_setup()
        invalidar()

    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=open(os.devnull, "w"))

    def setUp(self):
        self.ana = Perfil.objects.get(usuario__username="ana")
        self.oferta_f1 = Oferta.objects.get(fornecedor__codigo="F1", produto__nome="Camiseta básica")

    def test_fluxo_completo_pelas_telas(self):
        estoque_antes = self.oferta_f1.estoque
        self.client.login(username="ana", password="demo1234")
        camiseta = Produto.objects.get(nome="Camiseta básica")
        r = self.client.get(reverse("busca:buscar"), {"produto": camiseta.pk, "quantidade": 100, "preco_max": 25,
                                                    "prazo_max": 7, "regiao": self.ana.regiao_id})
        self.assertContains(r, "sugerido pela IA")
        self.assertContains(r, "Malharia BH (F2)")
        self.assertContains(r, "passa do prazo (8 &gt; 7 dias)")

        self.client.post(reverse("pedidos:adicionar"), {"oferta": self.oferta_f1.pk, "quantidade": 100, "perfil": "padrao"})
        self.assertEqual(self.client.get(reverse("pedidos:carrinho")).status_code, 200)
        r = self.client.post(reverse("pedidos:checkout"), {"endereco_entrega": "Rua A, 10", "pagamento": "pix_simulado"})
        self.assertRedirects(r, reverse("pedidos:meus"))

        pedido = Pedido.objects.filter(comerciante=self.ana).latest("criado_em")
        self.assertEqual(pedido.status, Pedido.NOVO)
        self.assertEqual(pedido.prazo_estimado_dias, 3)
        self.assertEqual(pedido.distancia_km, 170)
        self.assertEqual(float(pedido.total), 2200.0)
        self.oferta_f1.refresh_from_db()
        self.assertEqual(self.oferta_f1.estoque, estoque_antes - 100)
        item = pedido.itens.get()
        self.assertFalse(item.era_mais_barato)  # F2 é mais barata
        self.assertFalse(item.era_mais_rapido)  # F4 é mais rápida

        # avaliação bloqueada antes da entrega
        r = self.client.post(reverse("pedidos:avaliar", args=[pedido.pk]), {"nota": 5})
        self.assertFalse(hasattr(Pedido.objects.get(pk=pedido.pk), "avaliacao"))

        # fornecedor confirma, envia e entrega
        self.client.logout()
        self.client.login(username="f1", password="demo1234")
        for esperado in ("confirmado", "enviado", "entregue"):
            self.client.post(reverse("pedidos:avancar", args=[pedido.pk]))
            pedido.refresh_from_db()
            self.assertEqual(pedido.status, esperado)

        # agora a loja pode avaliar (uma vez)
        self.client.logout()
        self.client.login(username="ana", password="demo1234")
        self.client.post(reverse("pedidos:avaliar", args=[pedido.pk]), {"nota": 5, "comentario": "Ótimo"})
        pedido.refresh_from_db()
        self.assertEqual(pedido.avaliacao.nota, 5)
        with self.assertRaises(servicos.ErroCompra):
            servicos.avaliar(pedido, 4)

    def test_estoque_insuficiente(self):
        with self.assertRaises(servicos.ErroCompra):
            servicos.finalizar_compra(self.ana, {str(self.oferta_f1.pk): {"q": 999999}}, "x")

    def test_cancelamento_devolve_estoque(self):
        antes = self.oferta_f1.estoque
        [p] = servicos.finalizar_compra(self.ana, {str(self.oferta_f1.pk): {"q": 60}}, "x")
        servicos.cancelar(p)
        self.oferta_f1.refresh_from_db()
        self.assertEqual(self.oferta_f1.estoque, antes)

    def test_acesso_por_tipo(self):
        self.client.login(username="f1", password="demo1234")
        self.assertRedirects(self.client.get(reverse("busca:buscar")), reverse("contas:inicio"),
                             fetch_redirect_response=False)

    def test_telas_principais(self):
        self.client.login(username="ana", password="demo1234")
        for nome in ("painel:loja", "pedidos:meus", "agente:painel", "agente:historico"):
            self.assertEqual(self.client.get(reverse(nome)).status_code, 200, nome)
        self.client.login(username="admin", password="admin1234")
        for nome in ("grafo:visualizar", "grafo:dados"):  # telas técnicas: só a equipe
            self.assertEqual(self.client.get(reverse(nome)).status_code, 200, nome)
        self.client.login(username="f1", password="demo1234")
        for nome in ("painel:fornecedor", "catalogo:ofertas", "pedidos:recebidos"):
            self.assertEqual(self.client.get(reverse(nome)).status_code, 200, nome)
        self.client.logout()
        self.assertEqual(self.client.get(reverse("home")).status_code, 200)
        self.assertEqual(self.client.get(reverse("contas:cadastro")).status_code, 200)

    def test_cadastro(self):
        from catalogo.models import Regiao
        r = self.client.post(reverse("contas:cadastro"), {
            "username": "nova", "password1": "senha-forte-1", "password2": "senha-forte-1", "tipo": "fornecedor",
            "nome_negocio": "Nova Malharia", "regiao": Regiao.objects.first().pk})
        self.assertEqual(r.status_code, 302)
        self.assertTrue(Perfil.objects.filter(nome_negocio="Nova Malharia", tipo="fornecedor").exists())
