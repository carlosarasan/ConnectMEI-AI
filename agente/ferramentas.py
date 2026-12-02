"""Ferramentas do agente: funções com esquema JSON (formato "function calling" compatível com
OpenAI/Gemini/Groq/Ollama). Cada chamada é registrada no RegistroAcao. Nenhuma ferramenta
compra ou paga: a mais "forte" é `preparar_proposta`, que cria uma sugestão aguardando aprovação.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation

from django.utils import timezone

from catalogo.models import Produto
from contas.models import Perfil
from grafo.algoritmos import brl
from inteligencia.recomendacao import recomendar

from . import servicos as s
from .models import RegistroAcao, RegraProduto, TarefaAgente


class ErroFerramenta(Exception):
    pass


def _produto(nome):
    p = s.produto_por_nome(nome or "")
    if p is None:
        nomes = ", ".join(Produto.objects.values_list("nome", flat=True))
        raise ErroFerramenta(f"Não encontrei o produto “{nome}”. Produtos do catálogo: {nomes}.")
    return p


def _num(v, tipo=float):
    if v in (None, ""):
        return None
    try:
        return tipo(str(v).replace("R$", "").replace(",", ".").strip())
    except (ValueError, InvalidOperation):
        raise ErroFerramenta(f"Valor inválido: {v}")


# ------------------------------------------------------------------------------- ferramentas
def consultar_estoque(c, produto=None):
    itens = s.estoque(c)
    if produto:
        p = _produto(produto)
        itens = [e for e in itens if e["produto"].pk == p.pk]
    return {"estoque": [{"produto": e["produto"].nome, "estoque_atual": e["estoque"], "fonte": e["fonte"],
                         "vende_por_dia": e["taxa"], "dias_restantes": e["dias_restantes"],
                         "acaba_em": e["acaba_em"].strftime("%d/%m") if e["acaba_em"] else None} for e in itens],
            "observacao": "Produtos sem 3 compras ainda não têm estimativa." if not itens else ""}


def prever_reposicao(c, produto=None):
    from inteligencia.reposicao import previsoes
    prev = previsoes(c)
    if produto:
        p = _produto(produto)
        prev = [x for x in prev if x["produto"].pk == p.pk]
    return {"previsoes": [{"produto": x["produto"].nome, "acaba_em": x["prevista"].strftime("%d/%m"),
                           "pedir_ate": x["pedir_ate"].strftime("%d/%m"), "dias_para_pedir": x["dias_para_pedir"],
                           "quantidade_sugerida": x["quantidade_sugerida"], "confianca": x["confianca"],
                           "fornecedor_habitual": x["fornecedor"].nome_negocio, "urgente": x["alerta"]}
                          for x in prev]}


def buscar_fornecedores(c, produto, quantidade, preco_max=None, prazo_max=None):
    p = _produto(produto)
    av = s.avaliar_ofertas(c, p, _num(quantidade, int) or 1, _num(preco_max), _num(prazo_max, int))
    campos = ("posicao", "fornecedor", "regiao", "preco", "total", "prazo", "nota", "distancia_km")
    return {"produto": p.nome, "quantidade": av["quantidade"],
            "limites_aplicados": {k: v for k, v in av["limites"].items() if v not in (None, False)},
            "atendem": [{k: a[k] for k in campos} for a in av["aprovadas"]],
            "nao_atendem": [{"fornecedor": r["fornecedor"], "preco": r["preco"], "prazo": r["prazo"],
                             "motivo": "; ".join(r["motivos"])} for r in av["rejeitadas"]]}


def comparar_ofertas(c, produto, quantidade, preco_max=None, prazo_max=None):
    p = _produto(produto)
    av = s.avaliar_ofertas(c, p, _num(quantidade, int) or 1, _num(preco_max), _num(prazo_max, int))
    top = av["aprovadas"][:3]
    return {"produto": p.nome, "quantidade": av["quantidade"], "resumo": s.comparar_texto(av),
            "opcoes": [{"fornecedor": a["fornecedor"], "preco": a["preco"], "total": a["total"], "prazo": a["prazo"],
                        "nota": a["nota"], "por_que": a["explicacao"]} for a in top],
            "descartados": [f"{r['fornecedor']}: {r['motivos'][0]}" for r in av["rejeitadas"][:4] if r["motivos"]]}


def recomendar_fornecedores(c):
    return {"recomendacoes": [{"fornecedor": r["nome"], "regiao": r["regiao"], "nota": r["nota"],
                               "motivo": r["motivo"]} for r in recomendar(c)[:5]]}


def consultar_pedidos(c, somente_atrasados=False):
    from pedidos.models import Pedido
    atrasados = s.pedidos_atrasados(c)
    saida = {"atrasados": [{"pedido": a["pedido"].pk, "fornecedor": a["pedido"].fornecedor.nome_negocio,
                            "produtos": a["produtos"], "previsto": a["pedido"].entrega_prevista.strftime("%d/%m"),
                            "dias_atraso": a["dias_atraso"], "status": a["pedido"].get_status_display(),
                            "telefone": a["pedido"].fornecedor.telefone} for a in atrasados]}
    if not somente_atrasados:
        recentes = (Pedido.objects.filter(comerciante=c).select_related("fornecedor")
                    .prefetch_related("itens__oferta__produto")[:6])
        saida["recentes"] = [{"pedido": p.pk, "data": timezone.localtime(p.criado_em).strftime("%d/%m"),
                              "fornecedor": p.fornecedor.nome_negocio, "status": p.get_status_display(),
                              "total": float(p.total),
                              "produtos": ", ".join(str(i.oferta.produto) for i in p.itens.all())} for p in recentes]
    return saida


def consultar_regras(c):
    return {"regras": s.resumo_regras(c) or ["Nenhuma regra definida."]}


def salvar_regra(c, tipo, valor=None, produto=None, fornecedor=None):
    """Memória do comerciante: grava uma regra dita em linguagem natural."""
    r = s.regras(c)
    if tipo == "preco_max_produto":
        p = _produto(produto)
        v = _num(valor)
        if not v or v <= 0:
            raise ErroFerramenta("Informe um preço válido.")
        RegraProduto.objects.update_or_create(comerciante=c, produto=p, defaults={"preco_max": Decimal(str(v))})
        txt = f"nunca pagar mais de {brl(v)} por unidade de {p.nome.lower()}"
    elif tipo == "preco_max_geral":
        r.preco_max_unitario = Decimal(str(_num(valor)))
        txt = f"nunca pagar mais de {brl(float(r.preco_max_unitario))} por unidade"
    elif tipo == "prazo_max":
        r.prazo_max_dias = _num(valor, int)
        txt = f"não aceitar entregas acima de {r.prazo_max_dias} dias"
    elif tipo == "nota_minima":
        v = _num(valor)
        if v is None or not 0 <= v <= 5:
            raise ErroFerramenta("A avaliação mínima vai de 0 a 5.")
        r.nota_minima = Decimal(str(v))
        txt = f"só fornecedores com avaliação a partir de {v:.1f}".replace(".", ",")
    elif tipo == "distancia_max":
        r.distancia_max_km = _num(valor, int)
        txt = f"só fornecedores a até {r.distancia_max_km} km"
    elif tipo == "orcamento_max":
        r.orcamento_max_pedido = Decimal(str(_num(valor)))
        txt = f"pedidos de no máximo {brl(float(r.orcamento_max_pedido))}"
    elif tipo == "quantidade_max":
        r.quantidade_max_pedido = _num(valor, int)
        txt = f"no máximo {r.quantidade_max_pedido} un por item"
    elif tipo == "priorizar_regiao":
        r.priorizar_regiao = True
        txt = "priorizar fornecedores mais próximos"
    elif tipo == "bloquear_fornecedor":
        alvo = (fornecedor or "").strip().lower()
        f = next((x for x in Perfil.objects.filter(tipo=Perfil.FORNECEDOR)
                  if alvo and (alvo == (x.codigo or "").lower() or alvo in x.nome_negocio.lower())), None)
        if f is None:
            raise ErroFerramenta(f"Não encontrei o fornecedor “{fornecedor}”.")
        r.save()
        r.fornecedores_bloqueados.add(f)
        txt = f"não usar {f.nome_negocio}"
    else:
        raise ErroFerramenta(f"Tipo de regra desconhecido: {tipo}")
    r.save()
    s.registrar(c, RegistroAcao.USUARIO, "regra", f"Nova regra pelo chat: {txt}.")
    return {"ok": True, "regra_salva": txt, "regras_atuais": s.resumo_regras(c)}


def preparar_proposta(c, produto, quantidade, fornecedor=None, preco_max=None, prazo_max=None):
    """Cria uma sugestão de compra AGUARDANDO APROVAÇÃO. Não compra e não paga."""
    p = _produto(produto)
    q = _num(quantidade, int)
    if not q or q <= 0:
        raise ErroFerramenta("Informe a quantidade.")
    fid = None
    if fornecedor:
        alvo = str(fornecedor).lower()
        f = next((x for x in Perfil.objects.filter(tipo=Perfil.FORNECEDOR)
                  if alvo == (x.codigo or "").lower() or alvo in x.nome_negocio.lower()
                  or x.nome_negocio.lower() in alvo), None)
        fid = f.pk if f else None
    m = s.montar_proposta_compra(c, p, q, preco_max=_num(preco_max), prazo_max=_num(prazo_max, int),
                                 tipo=TarefaAgente.CONVERSA, fornecedor_id=fid)
    if not m["ok"]:
        return {"ok": False, "mensagem": "Nenhum fornecedor atende às suas regras.",
                "motivos": [f"{r['fornecedor']}: {r['motivos'][0]}" for r in m["avaliacao"]["rejeitadas"][:4]
                            if r["motivos"]]}
    it = m["itens"][0]
    t = s.salvar_proposta(c, m, f"Comprar {q} {p.nome.lower()} com {it['fornecedor']}",
                          f"{it['fornecedor']}: {brl(it['preco'])}/un, entrega em {it['prazo']} dias, total "
                          f"{brl(it['total'])}. Pedido feito pelo chat.")
    return {"ok": True, "proposta_id": t.pk, "fornecedor": it["fornecedor"], "total": it["total"],
            "prazo": it["prazo"], "preco": it["preco"], "status": "aguardando aprovação do comerciante na tela"}


# ------------------------------------------------------------------------------- registro
def _p(tipo, desc, **extra):
    return {"type": tipo, "description": desc, **extra}


PROD = _p("string", "Nome do produto, ex.: 'Camiseta básica'")
QTD = _p("integer", "Quantidade em unidades")
PMAX = _p("number", "Preço máximo por unidade em reais (opcional)")
TMAX = _p("integer", "Prazo máximo de entrega em dias (opcional)")

FERRAMENTAS = {
    "consultar_estoque": (consultar_estoque, "Estoque atual estimado (ou informado) de cada produto e quando acaba.",
                          {"produto": PROD}, []),
    "prever_reposicao": (prever_reposicao, "Previsão de reposição: quando pedir, quanto pedir e com que confiança.",
                         {"produto": PROD}, []),
    "buscar_fornecedores": (buscar_fornecedores, "Lista fornecedores do produto que atendem e que não atendem às "
                            "regras do comerciante, com motivo.", {"produto": PROD, "quantidade": QTD,
                                                                   "preco_max": PMAX, "prazo_max": TMAX},
                            ["produto", "quantidade"]),
    "comparar_ofertas": (comparar_ofertas, "Compara as 3 melhores ofertas (preço, prazo, nota) segundo o que a IA "
                         "aprendeu sobre o comerciante.", {"produto": PROD, "quantidade": QTD, "preco_max": PMAX,
                                                           "prazo_max": TMAX}, ["produto", "quantidade"]),
    "recomendar_fornecedores": (recomendar_fornecedores, "Fornecedores novos recomendados (lojas parecidas compram "
                                "deles).", {}, []),
    "consultar_pedidos": (consultar_pedidos, "Pedidos recentes e pedidos com entrega atrasada.",
                          {"somente_atrasados": _p("boolean", "Só os atrasados")}, []),
    "consultar_regras": (consultar_regras, "Regras de compra que o comerciante definiu.", {}, []),
    "salvar_regra": (salvar_regra, "Salva uma regra de compra que o comerciante PEDIU explicitamente.", {
        "tipo": _p("string", "Tipo da regra", enum=["preco_max_produto", "preco_max_geral", "prazo_max", "nota_minima",
                                                     "distancia_max", "orcamento_max", "quantidade_max",
                                                     "priorizar_regiao", "bloquear_fornecedor"]),
        "valor": _p("number", "Valor numérico da regra"), "produto": PROD,
        "fornecedor": _p("string", "Nome ou código do fornecedor (para bloquear)")}, ["tipo"]),
    "preparar_proposta": (preparar_proposta, "Prepara uma sugestão de compra que fica AGUARDANDO APROVAÇÃO do "
                          "comerciante na tela. Não compra nem paga.", {
                              "produto": PROD, "quantidade": QTD,
                              "fornecedor": _p("string", "Fornecedor preferido (opcional)"),
                              "preco_max": PMAX, "prazo_max": TMAX}, ["produto", "quantidade"]),
}


def esquemas():
    return [{"type": "function", "function": {
        "name": nome, "description": desc,
        "parameters": {"type": "object", "properties": props, "required": req}}}
        for nome, (_, desc, props, req) in FERRAMENTAS.items()]


def executar(comerciante, nome, argumentos: dict | None):
    """Executa uma ferramenta com argumentos validados e registra a chamada."""
    if nome not in FERRAMENTAS:
        return {"erro": f"Ferramenta desconhecida: {nome}"}
    func, _, props, req = FERRAMENTAS[nome]
    args = {k: v for k, v in (argumentos or {}).items() if k in props and v not in (None, "")}
    faltando = [r for r in req if r not in args]
    if faltando:
        return {"erro": f"Faltou informar: {', '.join(faltando)}"}
    try:
        resultado = func(comerciante, **args)
    except ErroFerramenta as e:
        resultado = {"erro": str(e)}
    if nome not in ("salvar_regra", "preparar_proposta"):  # essas já registram a própria ação
        s.registrar(comerciante, RegistroAcao.AGENTE, f"ferramenta:{nome}",
                    f"Consultou {nome.replace('_', ' ')}" + (f" ({', '.join(f'{k}={v}' for k, v in args.items())})"
                                                              if args else ""), argumentos=args)
    return resultado
