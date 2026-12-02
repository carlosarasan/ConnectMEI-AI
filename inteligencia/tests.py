import os
from datetime import date

from django.core.management import call_command
from django.test import TestCase

from grafo.construtor import invalidar
from django.utils import timezone

from contas.models import Perfil

from .perfil import decidir, perfil_aprendido, voto
from .recomendacao import jaccard, recomendar
from .reposicao import alertas, reposicao


class RegrasIATest(TestCase):
    def test_jaccard(self):
        self.assertEqual(jaccard({"F1", "F5", "F7"}, {"F1", "F5", "F8"}), 0.5)
        self.assertEqual(jaccard(set(), set()), 0.0)

    def test_reposicao(self):
        prevista, pedir_ate = reposicao([date(2026, 9, 1), date(2026, 10, 1), date(2026, 10, 31)], 3)
        self.assertEqual(prevista, date(2026, 11, 30))
        self.assertEqual(pedir_ate, date(2026, 11, 27))

    def test_perfil_aprendido(self):
        votos = [voto(True, False)] * 4 + [voto(False, True)]
        self.assertEqual(decidir(votos)["perfil"], "economia")
        self.assertTrue(decidir(votos)["sugerido"])

    def test_perfil_regras(self):
        self.assertEqual(voto(True, True), "padrao")
        self.assertEqual(voto(False, False), "padrao")
        self.assertEqual(decidir(["economia", "economia"])["perfil"], "padrao")  # < 3 pedidos
        self.assertEqual(decidir(["economia", "urgencia", "padrao", "economia", "urgencia"])["perfil"], "padrao")


class IADadosDemoTest(TestCase):
    def _pre_setup(self):
        super()._pre_setup()
        invalidar()

    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=open(os.devnull, "w"))
        cls.ana = Perfil.objects.get(usuario__username="ana")

    def test_ana_perfil_economia(self):
        r = perfil_aprendido(self.ana)
        self.assertEqual(r["perfil"], "economia")
        self.assertEqual(r["votos"]["economia"], 4)

    def test_ana_alerta_reposicao(self):
        a = alertas(self.ana)
        self.assertEqual(len(a), 1)
        self.assertEqual(a[0]["produto"].nome, "Camiseta básica")
        self.assertEqual(a[0]["intervalo_medio"], 30)
        self.assertEqual((a[0]["pedir_ate"] - timezone.localdate()).days, 1)

    def test_ana_lojas_parecidas(self):
        rec = recomendar(self.ana)
        self.assertEqual(rec[0]["codigo"], "F8")
        self.assertEqual(rec[0]["semelhanca"], 0.5)
        self.assertTrue(rec[0]["loja"].startswith("Loja B"))

    def test_ana_aprende_preco_e_loja_d_prazo(self):
        from .modelo_escolha import pesos_aprendidos
        ana = pesos_aprendidos(self.ana)
        loja_d = pesos_aprendidos(Perfil.objects.get(usuario__username="lojad"))
        self.assertEqual(ana["fonte"], "loja")
        self.assertEqual(max(ana["por_atributo"], key=ana["por_atributo"].get), "preco")
        self.assertEqual(max(loja_d["por_atributo"], key=loja_d["por_atributo"].get), "prazo")
        self.assertAlmostEqual(sum(ana["pesos"]), 1.0)

    def test_modelo_supera_baselines_na_validacao(self):
        from .modelo_escolha import avaliar_loo
        r = avaliar_loo()
        self.assertGreaterEqual(r["n"], 20)
        acc = r["acuracia"]
        self.assertGreater(acc["ia"], acc["aleatorio"])
        self.assertGreaterEqual(acc["ia"], acc["regra"])
        self.assertGreater(acc["ia"], acc["padrao"])
        self.assertLess(r["logloss_ia"], r["logloss_padrao"])

    def test_recomendacao_explicada(self):
        rec = recomendar(self.ana)
        self.assertEqual(rec[0]["relevancia"], 100)
        self.assertIn("Loja B", rec[0]["motivo"])
        codigos = [r["codigo"] for r in rec]
        self.assertNotIn("F2", codigos)  # já é fornecedor da Ana

    def test_backtest_taxa_de_consumo_melhor_que_intervalo(self):
        from .reposicao import backtest
        b = backtest()
        self.assertGreaterEqual(b["n"], 2)
        self.assertLessEqual(b["mae_v2"], b["mae_v1"])

    def test_checkout_grava_conjunto_de_escolha(self):
        from catalogo.models import Oferta
        from pedidos.servicos import finalizar_compra
        from .models import ConjuntoEscolha
        oferta = Oferta.objects.get(fornecedor__codigo="F2", produto__nome="Camiseta básica")
        [p] = finalizar_compra(self.ana, {str(oferta.pk): {"q": 100, "pmax": 25, "tmax": 7}}, "x")
        conj = ConjuntoEscolha.objects.get(item__pedido=p)
        alts = {a.fornecedor.codigo: a for a in conj.alternativas.all()}
        self.assertEqual(set(alts), {"F1", "F2"})  # F3 (prazo) e F4 (preço) não estavam disponíveis
        self.assertTrue(alts["F2"].escolhida)
        self.assertEqual(alts["F1"].distancia_km, 170)
        item = p.itens.get()
        self.assertTrue(item.era_mais_barato)
        self.assertFalse(item.era_mais_rapido)


class ModelosPurosTest(TestCase):
    def test_logit_recupera_preferencias_simuladas(self):
        """Simula 400 escolhas de uma loja que valoriza só prazo; o modelo deve descobrir isso."""
        import numpy as np
        from .modelo_escolha import pesos_para_score, treinar
        rng = np.random.default_rng(42)
        w_real = np.array([0.5, 0.0, 6.0, 0.5])
        conjuntos = []
        for _ in range(400):
            X = rng.uniform(0, 1, size=(4, 4))
            p = np.exp(X @ w_real); p /= p.sum()
            conjuntos.append((X, int(rng.choice(4, p=p))))
        w = treinar(conjuntos, np.zeros(4), lam=0.01)
        pesos = pesos_para_score(w)
        self.assertEqual(int(np.argmax(pesos)), 2)
        self.assertGreater(pesos[2], 0.7)

    def test_logit_sem_dados_fica_no_prior(self):
        from .modelo_escolha import treinar
        w = treinar([], [1, 2, 3, 4], 0.1)
        self.assertEqual(list(w), [1, 2, 3, 4])

    def test_pagerank_personalizado(self):
        import networkx as nx
        from .recomendacao import pagerank_personalizado
        H = nx.Graph()
        H.add_edge("A", "F1", weight=1)
        H.add_edge("B", "F1", weight=1)
        H.add_edge("B", "F2", weight=1)
        H.add_edge("C", "F3", weight=1)
        H.add_edge("C", "F1", weight=0.1)
        pr = pagerank_personalizado(H, "A")
        self.assertAlmostEqual(sum(pr.values()), 1.0, places=6)
        self.assertGreater(pr["F2"], pr["F3"])  # F2 é comprado pela loja mais parecida com A

    def test_taxa_de_consumo_considera_quantidade(self):
        from .reposicao import modelo_consumo, reposicao
        d0 = date(2026, 1, 1)
        from datetime import timedelta as td
        compras = [(d0, 300), (d0 + td(30), 200), (d0 + td(50), 300)]  # 10 un/dia constante
        m = modelo_consumo(compras, prazo_total=3)
        self.assertEqual(m["prevista"], d0 + td(80))
        self.assertEqual(m["confianca"], "alta")
        self.assertEqual(m["pedir_ate"], d0 + td(77))
        self.assertEqual(m["quantidade_sugerida"], 250)
        v1, _ = reposicao([d for d, _ in compras], 3)
        self.assertEqual(v1, d0 + td(75))  # a versão 1 erra por ignorar a quantidade
