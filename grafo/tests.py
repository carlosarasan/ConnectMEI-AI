"""Testes da Seção 13: números oficiais do artigo e dos slides."""
import os

import networkx as nx
from django.core.management import call_command
from django.test import TestCase

from grafo.construtor import invalidar

from busca.servicos import executar_busca
from catalogo.models import Produto, Regiao

from . import algoritmos as alg
from .construtor import nid, obter_grafo


def grafo_regioes():
    R = nx.Graph()
    for a, b, km in [("Januária", "Montes Claros", 170), ("Montes Claros", "Janaúba", 130),
                     ("Montes Claros", "Pirapora", 170), ("Montes Claros", "Belo Horizonte", 430),
                     ("Pirapora", "Belo Horizonte", 340), ("Belo Horizonte", "São Paulo", 585)]:
        R.add_edge(a, b, km=km)
    return R


def opcoes_exemplo():
    """Camisetas F1 a F4 (prazo total já com produção + transporte)."""
    return [
        alg.Opcao("F1", "F1", preco=22, dist=170, prazo_producao=2, nota=4.5),
        alg.Opcao("F2", "F2", preco=18, dist=600, prazo_producao=3, nota=4.2),
        alg.Opcao("F3", "F3", preco=15, dist=1185, prazo_producao=4, nota=4.6),
        alg.Opcao("F4", "F4", preco=27, dist=0, prazo_producao=1, nota=4.8),
    ]


PEDIDO = alg.Pedido(quantidade=100, preco_max=25, prazo_max=7)


class AlgoritmosPurosTest(TestCase):
    def test_dijkstra_a_partir_de_januaria(self):
        d = alg.distancias(grafo_regioes(), "Januária")
        self.assertEqual(d["Montes Claros"], 170)
        self.assertEqual(d["Belo Horizonte"], 600)
        self.assertEqual(d["São Paulo"], 1185)

    def test_prazo_de_transporte(self):
        self.assertEqual([alg.prazo_transporte(k) for k in (170, 600, 1185)], [1, 2, 4])
        self.assertEqual(alg.prazo_transporte(0), 0)

    def test_prazo_total(self):
        self.assertEqual([o.prazo_total for o in opcoes_exemplo()], [3, 5, 8, 1])

    def test_filtros_do_exemplo(self):
        aprovadas, excluidas = alg.filtrar(opcoes_exemplo(), PEDIDO)
        self.assertEqual([o.nome for o in aprovadas], ["F1", "F2"])
        motivos = {o.nome: o.motivos for o in excluidas}
        self.assertIn("passa do prazo (8 > 7 dias)", motivos["F3"])
        self.assertTrue(motivos["F4"][0].startswith("passa do preço"))
        self.assertEqual(len(motivos["F3"]), 1)
        self.assertEqual(len(motivos["F4"]), 1)

    def test_score_perfil_padrao(self):
        r = alg.ranquear(alg.filtrar(opcoes_exemplo(), PEDIDO)[0], PEDIDO, "padrao")
        self.assertEqual([(x["opcao"].nome, x["score"]) for x in r], [("F1", 0.534), ("F2", 0.439)])

    def test_score_perfil_economia(self):
        r = alg.ranquear(alg.filtrar(opcoes_exemplo(), PEDIDO)[0], PEDIDO, "economia")
        self.assertEqual([(x["opcao"].nome, x["score"]) for x in r], [("F2", 0.371), ("F1", 0.318)])

    def test_explicacao(self):
        r = alg.ranquear(alg.filtrar(opcoes_exemplo(), PEDIDO)[0], PEDIDO, "economia")
        self.assertEqual(r[0]["explicacao"], "Por que 1º? Menor preço, dentro do prazo. Perfil Economia.")
        self.assertIn("Chega 2 dias antes e tem nota maior, mas custa R$ 4,00 a mais", r[1]["explicacao"])

    def test_bfs_candidatos(self):
        G = nx.Graph()
        G.add_node("P", tipo="produto")
        for f in ("F1", "F2"):
            G.add_node(f, tipo="fornecedor")
            G.add_edge(f, "P")
        G.add_node("C", tipo="comprador")
        G.add_edge("C", "F1")
        self.assertEqual(sorted(alg.candidatos(G, "P")), ["F1", "F2"])


class BuscaIntegradaTest(TestCase):
    """O sistema, com os dados de demonstração, mostra os mesmos números."""

    def _pre_setup(self):
        super()._pre_setup()
        invalidar()

    @classmethod
    def setUpTestData(cls):
        call_command("seed_demo", stdout=open(os.devnull, "w"))

    def test_grafo_4_partido(self):
        G, R = obter_grafo()
        tipos = {d["tipo"] for _, d in G.nodes(data=True)}
        self.assertEqual(tipos, {"comprador", "fornecedor", "produto", "regiao"})
        self.assertEqual(R.number_of_nodes(), 6)
        jan = nid("regiao", Regiao.objects.get(nome="Januária").pk)
        sp = nid("regiao", Regiao.objects.get(nome="São Paulo").pk)
        self.assertEqual(alg.distancias(R, jan)[sp], 1185)

    def test_busca_camisetas(self):
        camiseta = Produto.objects.get(nome="Camiseta básica")
        jan = Regiao.objects.get(nome="Januária")
        res = executar_busca(camiseta.pk, 100, 25, 7, jan.pk)
        self.assertEqual(res["total_candidatos"], 4)
        pad = [(x["opcao"].nome, x["score"]) for x in res["rankings"]["padrao"]]
        eco = [(x["opcao"].nome, x["score"]) for x in res["rankings"]["economia"]]
        self.assertEqual(pad, [("Confecções Norte (F1)", 0.534), ("Malharia BH (F2)", 0.439)])
        self.assertEqual(eco, [("Malharia BH (F2)", 0.371), ("Confecções Norte (F1)", 0.318)])
        excl = {o.nome: o.motivos for o in res["excluidas"]}
        self.assertEqual(set(excl), {"Têxtil Paulista (F3)", "Camisaria Januária (F4)"})
