"""Carrinho de compras guardado na sessão (RF12)."""
from decimal import Decimal

from catalogo.models import Oferta

CHAVE = "carrinho"


class Carrinho:
    def __init__(self, request):
        self.session = request.session
        self.dados = self.session.get(CHAVE, {})

    def salvar(self):
        self.session[CHAVE] = self.dados
        self.session.modified = True

    def adicionar(self, oferta, quantidade, barato=False, rapido=False, perfil="padrao", somar=True,
                  pmax=None, tmax=None):
        """pmax/tmax: limites de preço e prazo da busca que originou a escolha (contexto da IA)."""
        k = str(oferta.pk)
        item = self.dados.get(k)
        if item and somar:
            item["q"] += quantidade
        else:
            self.dados[k] = {"q": quantidade, "barato": barato, "rapido": rapido, "perfil": perfil,
                             "pmax": pmax, "tmax": tmax}
        self.salvar()

    def definir(self, oferta_id, quantidade):
        k = str(oferta_id)
        if k in self.dados:
            if quantidade <= 0:
                del self.dados[k]
            else:
                self.dados[k]["q"] = quantidade
            self.salvar()

    def remover(self, oferta_id):
        self.dados.pop(str(oferta_id), None)
        self.salvar()

    def limpar(self):
        self.dados = {}
        self.salvar()

    def __len__(self):
        return len(self.dados)

    def itens(self):
        ofertas = Oferta.objects.filter(pk__in=[int(k) for k in self.dados]).select_related(
            "produto", "fornecedor__regiao")
        saida = []
        for o in ofertas:
            d = self.dados[str(o.pk)]
            problemas = []
            if not o.ativa:
                problemas.append("oferta desativada pelo fornecedor")
            if d["q"] > o.estoque:
                problemas.append(f"estoque disponível: {o.estoque}")
            if d["q"] < o.pedido_minimo:
                problemas.append(f"pedido mínimo: {o.pedido_minimo}")
            saida.append({"oferta": o, "quantidade": d["q"], "subtotal": o.preco * d["q"],
                          "barato": d.get("barato"), "rapido": d.get("rapido"),
                          "perfil": d.get("perfil", "padrao"), "problemas": problemas})
        saida.sort(key=lambda i: (i["oferta"].fornecedor.nome_negocio, i["oferta"].produto.nome))
        return saida

    def total(self, itens=None):
        return sum((i["subtotal"] for i in (itens or self.itens())), Decimal("0"))
