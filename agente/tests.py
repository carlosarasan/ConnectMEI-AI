import json
import os
from decimal import Decimal
from unittest import mock

from django.core.management import call_command
from django.test import TestCase, override_settings

from catalogo.models import Produto
from contas.models import Perfil
from grafo.construtor import invalidar
from pedidos.models import Pedido

from . import conversa, llm
from . import servicos as s
from .models import RegistroAcao, RegrasAgente, RegraProduto, TarefaAgente
from .planejador import ciclo


class CarrinhoFalso:
    def __init__(self):
        self.dados = {}

    def adicionar(self, oferta, q, perfil="padrao", somar=True, pmax=None, tmax=None, **kw):
        self.dados[str(oferta.pk)] = {"q": q, "perfil": perfil, "pmax": pmax, "tmax": tmax}

    def salvar(self):
        pass


@override_settings(AGENTE_LLM_DESLIGADO=True)
class AgenteTest(TestCase):
    def _pre_setup(self):
        super()._pre_setup()
        invalidar()

    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=open(os.devnull, "w"))
        cls.ana = Perfil.objects.get(usuario__username="ana")
        cls.camiseta = Produto.objects.get(nome="Camiseta básica")

    def _reposicao(self):
        ciclo(self.ana, forcar=True)
        return TarefaAgente.objects.get(comerciante=self.ana, tipo=TarefaAgente.REPOSICAO)

    # ------------------------------------------------------------------ modo proativo
    def test_ciclo_propoe_reposicao_dentro_das_regras(self):
        t = self._reposicao()
        [it] = t.dados["itens"]
        self.assertEqual(it["fornecedor"], "Malharia BH (F2)")
        self.assertEqual(it["quantidade"], 110)
        self.assertEqual(it["preco"], 18.0)
        self.assertLessEqual(it["prazo"], 7)
        self.assertEqual(t.status, TarefaAgente.PROPOSTA)
        self.assertIn("preço ≤ R$ 20,00", t.dados["verificacoes"])
        motivos = {a["fornecedor"]: " ".join(a["motivos"]) for a in t.dados["alternativas"]}
        self.assertIn("limite de R$ 20,00", motivos["Confecções Norte (F1)"])     # regra de preço da Ana
        self.assertIn("8 dias", motivos["Têxtil Paulista (F3)"])                 # chega depois de acabar
        self.assertTrue(any(p["titulo"] == "Decisão" for p in t.passos))

    def test_ciclo_avisa_pedido_atrasado(self):
        ciclo(self.ana, forcar=True)
        t = TarefaAgente.objects.get(comerciante=self.ana, tipo=TarefaAgente.ATRASO)
        self.assertIn("atrasado", t.titulo)
        self.assertIn("Acessórios BH", t.titulo)

    def test_ciclo_nao_duplica_e_respeita_descarte(self):
        t = self._reposicao()
        self.assertEqual(ciclo(self.ana, forcar=True), [])
        s.descartar(t, "vou esperar")
        novas = ciclo(self.ana, forcar=True)
        self.assertFalse(any(n.tipo == TarefaAgente.REPOSICAO for n in novas))

    def test_ciclo_sem_forcar_respeita_intervalo(self):
        ciclo(self.ana, forcar=True)
        self.assertEqual(ciclo(self.ana), [])

    # ------------------------------------------------------------------ segurança
    def test_aprovar_so_coloca_no_carrinho(self):
        t = self._reposicao()
        n = Pedido.objects.count()
        car = CarrinhoFalso()
        s.aprovar(t, car, {"0": "120"})
        self.assertEqual(Pedido.objects.count(), n)  # nenhum pedido sem o checkout
        [(oferta_id, d)] = car.dados.items()
        self.assertEqual(d["q"], 120)
        self.assertEqual(d["perfil"], "ia")
        self.assertEqual(d["tarefa"], t.pk)
        t.refresh_from_db()
        self.assertEqual(t.status, TarefaAgente.APROVADA)
        self.assertTrue(RegistroAcao.objects.filter(tarefa=t, acao="alterou_quantidade").exists())
        with self.assertRaises(s.ErroAprovacao):
            s.aprovar(t, car)  # não aprova duas vezes

    def test_aprovacao_revalida_regras_e_estoque(self):
        t = self._reposicao()
        RegraProduto.objects.filter(comerciante=self.ana, produto=self.camiseta).update(preco_max=Decimal("15"))
        with self.assertRaisesMessage(s.ErroAprovacao, "acima do seu limite"):
            s.aprovar(t, CarrinhoFalso())
        RegraProduto.objects.filter(comerciante=self.ana, produto=self.camiseta).update(preco_max=Decimal("20"))
        with self.assertRaisesMessage(s.ErroAprovacao, "pedido mínimo"):
            s.aprovar(t, CarrinhoFalso(), {"0": 10})
        regras = s.regras(self.ana)
        regras.orcamento_max_pedido = Decimal("1000")
        regras.save()
        with self.assertRaisesMessage(s.ErroAprovacao, "limite por pedido"):
            s.aprovar(t, CarrinhoFalso())
        t.refresh_from_db()
        self.assertEqual(t.status, TarefaAgente.PROPOSTA)
        self.assertTrue(RegistroAcao.objects.filter(tarefa=t, acao="aprovacao_bloqueada").exists())

    def test_fornecedor_bloqueado_nunca_e_sugerido(self):
        r = s.regras(self.ana)
        r.fornecedores_bloqueados.add(Perfil.objects.get(codigo="F2"))
        av = s.avaliar_ofertas(self.ana, self.camiseta, 100)
        self.assertNotIn("Malharia BH (F2)", [a["fornecedor"] for a in av["aprovadas"]])
        self.assertTrue(any("não usar" in " ".join(x["motivos"]) for x in av["rejeitadas"]))

    def test_fluxo_completo_aprovar_e_pagar(self):
        self.client.login(username="ana", password="demo1234")
        t = self._reposicao()
        r = self.client.post(f"/agente/tarefa/{t.pk}/aprovar/", {"q_0": "110"})
        self.assertRedirects(r, "/checkout/", fetch_redirect_response=False)
        n = Pedido.objects.count()
        r = self.client.post("/checkout/", {"endereco_entrega": "Loja da Ana", "pagamento": "pix_simulado"})
        self.assertEqual(Pedido.objects.count(), n + 1)
        t.refresh_from_db()
        self.assertEqual(t.status, TarefaAgente.EXECUTADA)
        self.assertEqual(Pedido.objects.latest("criado_em").perfil_usado, "ia")
        self.assertTrue(RegistroAcao.objects.filter(tarefa=t, acao="pagou").exists())

    # ------------------------------------------------------------------ conversa
    def test_extrair_frase(self):
        d = conversa.extrair("Encontre 100 camisetas por até R$ 20 com entrega em cinco dias")
        self.assertEqual((d["quantidade"], d["preco"], d["prazo"]), (100, 20.0, 5))
        self.assertEqual(d["produto"].nome, "Camiseta básica")

    def test_conversa_offline_memoriza_regras(self):
        conversa.responder(self.ana, "Não aceitar entregas superiores a cinco dias")
        conversa.responder(self.ana, "Preferir fornecedores com avaliação acima de 4,5 estrelas")
        conversa.responder(self.ana, "Nunca pagar mais de R$ 45 em moletom")
        r = RegrasAgente.objects.get(comerciante=self.ana)
        self.assertEqual(r.prazo_max_dias, 5)
        self.assertEqual(r.nota_minima, Decimal("4.5"))
        self.assertEqual(RegraProduto.objects.get(comerciante=self.ana, produto__nome="Moletom").preco_max, 45)

    def test_conversa_prepara_proposta_sem_comprar(self):
        n = Pedido.objects.count()
        m = conversa.responder(self.ana, "Prepare a compra de 100 camisetas")
        self.assertIsNotNone(m.tarefa_id)
        self.assertEqual(m.meta["motor"], "offline")
        self.assertEqual(Pedido.objects.count(), n)
        self.assertIn("Nada foi comprado", m.texto)

    def test_conversa_compara_e_explica_exclusoes(self):
        m = conversa.responder(self.ana, "Compare fornecedores de 100 camisetas")
        self.assertIn("Malharia BH", m.texto)
        self.assertIn("Ficaram de fora", m.texto)
        self.assertEqual(m.meta["acoes"][0]["mensagem"], "Prepare a compra de 100 Camiseta básica com F2")

    def test_llm_com_ferramentas_cliente_falso(self):
        respostas = iter([
            {"content": None, "tool_calls": [{"id": "1", "type": "function", "function": {
                "name": "comparar_ofertas", "arguments": json.dumps({"produto": "camiseta", "quantidade": 100})}}]},
            {"content": None, "tool_calls": [{"id": "2", "type": "function", "function": {
                "name": "preparar_proposta", "arguments": json.dumps({"produto": "camiseta", "quantidade": 100})}}]},
            {"content": "Preparei a compra com a Malharia BH. Aprove na tela."},
        ])
        vistas = []

        def falso(cfg, msgs, ferramentas):
            vistas.append(list(msgs))
            self.assertIn("NÃO finaliza compras", msgs[0]["content"])
            return next(respostas)

        meta = {"ferramentas": []}
        texto, tarefa_id = conversa._com_llm(self.ana, "compre 100 camisetas", {"nome": "x"}, meta, cliente=falso)
        self.assertEqual(meta["ferramentas"], ["comparar_ofertas", "preparar_proposta"])
        self.assertIn("Malharia", texto)
        self.assertEqual(TarefaAgente.objects.get(pk=tarefa_id).status, TarefaAgente.PROPOSTA)
        resultado = json.loads(vistas[1][-1]["content"])  # o modelo recebe os dados reais da ferramenta
        self.assertEqual(resultado["opcoes"][0]["fornecedor"], "Malharia BH (F2)")

    def test_llm_fora_do_ar_cai_no_modo_offline(self):
        with mock.patch.object(llm, "configuracao", return_value={"nome": "teste", "url": "x", "modelo": "m", "chave": "k"}), \
             mock.patch.object(llm, "completar", side_effect=llm.ErroLLM("timeout")):
            m = conversa.responder(self.ana, "Tenho pedido atrasado?")
        self.assertEqual(m.meta["motor"], "offline")
        self.assertIn("atrasado", m.texto)
        self.assertTrue(RegistroAcao.objects.filter(comerciante=self.ana, acao="llm_falhou").exists())

    # ------------------------------------------------------------------ telas
    def test_telas(self):
        self.client.login(username="ana", password="demo1234")
        r = self.client.get("/agente/")
        self.assertContains(r, "Precisa da sua decisão")
        self.assertContains(r, "Aprovar pedido")
        self.assertContains(r, "Por que estou sugerindo isto?")
        self.assertEqual(self.client.get("/agente/historico/").status_code, 200)
        r = self.client.post("/agente/mensagem/", {"texto": "Quais são minhas regras?"}, HTTP_X_REQUESTED_WITH="fetch")
        self.assertIn("Nunca pagar mais de R$ 20,00", r.json()["html"])
        inicio = self.client.get("/painel/loja/")
        self.assertContains(inicio, "Agente de compras")
        self.assertNotContains(inicio, "Dijkstra")
        busca = self.client.get(f"/busca/?produto={self.camiseta.pk}&quantidade=100&preco_max=25&prazo_max=7&regiao={self.ana.regiao_id}")
        self.assertNotContains(busca, "Dijkstra")
        self.assertNotContains(busca, "BFS")
        self.assertContains(busca, "Rota de entrega")

    def test_paginas_tecnicas_so_para_equipe(self):
        self.client.login(username="ana", password="demo1234")
        self.assertEqual(self.client.get("/grafo/").status_code, 302)
        self.assertEqual(self.client.get("/ia/").status_code, 302)
        self.client.login(username="admin", password="admin1234")
        self.assertEqual(self.client.get("/ia/").status_code, 200)
