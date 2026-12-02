"""Modo conversa do agente.

Com um LLM gratuito configurado (ver llm.py): laço de "tool calling" – o modelo decide quais
ferramentas chamar (até 6 passos) e responde em português. Sem LLM, ou se ele falhar: intérprete
de intenções por regras (offline), que cobre os mesmos pedidos com as mesmas ferramentas.
Em qualquer modo, comprar = criar uma sugestão aguardando aprovação.
"""
from __future__ import annotations

import json
import re

from django.utils import timezone

from grafo.algoritmos import brl

from . import ferramentas as fz
from . import llm
from . import servicos as s
from .models import MensagemAgente, RegistroAcao, TarefaAgente

MAX_PASSOS = 6
HISTORICO = 8

SISTEMA = """Você é o Agente de Compras do ConnectMEI, assistente de um pequeno comerciante brasileiro ({loja}, em {cidade}).
Hoje é {hoje}. Fale em português do Brasil, de forma curta, clara e sem jargão técnico (nada de grafos, algoritmos ou scores).
Use as ferramentas para consultar dados reais; nunca invente preços, prazos, estoques ou fornecedores.
Regras de segurança, sem exceção:
- Você NÃO finaliza compras nem pagamentos. Para comprar, use `preparar_proposta`: ela cria uma sugestão que o comerciante aprova na tela; depois ele confirma o pagamento no checkout.
- Respeite sempre as regras do comerciante (as ferramentas já aplicam os limites). Se nada atender, explique o motivo e sugira o que ele pode flexibilizar.
- Só use `salvar_regra` quando o comerciante pedir explicitamente para lembrar/definir uma regra.
Regras atuais do comerciante: {regras}.
Ao recomendar, diga o porquê em uma frase (preço, prazo, avaliação). Valores em R$ com vírgula."""

NUMEROS = {"um": 1, "uma": 1, "dois": 2, "duas": 2, "tres": 3, "três": 3, "quatro": 4, "cinco": 5, "seis": 6,
           "sete": 7, "oito": 8, "nove": 9, "dez": 10, "onze": 11, "doze": 12, "quinze": 15, "vinte": 20,
           "trinta": 30, "cem": 100}

SUGESTOES = ["O que preciso comprar esta semana?", "Compare fornecedores de 100 camisetas",
             "Tenho pedido atrasado?", "Nunca pagar mais de R$ 20 em camiseta", "Quais são minhas regras?"]


# ------------------------------------------------------------------------------------------ API
def responder(comerciante, texto: str) -> MensagemAgente:
    texto = (texto or "").strip()[:800]
    MensagemAgente.objects.create(comerciante=comerciante, papel=MensagemAgente.USUARIO, texto=texto)
    s.registrar(comerciante, RegistroAcao.USUARIO, "mensagem", f"Perguntou: {texto[:200]}")
    cfg = llm.configuracao()
    meta = {"ferramentas": []}
    resposta, tarefa_id, acoes = None, None, []
    if cfg:
        try:
            resposta, tarefa_id = _com_llm(comerciante, texto, cfg, meta)
            meta["motor"] = cfg["nome"]
        except llm.ErroLLM as e:
            meta["aviso"] = "O assistente on-line não respondeu; usei o modo offline."
            s.registrar(comerciante, RegistroAcao.SISTEMA, "llm_falhou", f"LLM indisponível: {str(e)[:200]}")
    if resposta is None:
        resposta, tarefa_id, acoes = _offline(comerciante, texto, meta)
        meta["motor"] = "offline"
    meta["acoes"] = acoes
    return MensagemAgente.objects.create(comerciante=comerciante, papel=MensagemAgente.AGENTE, texto=resposta,
                                         tarefa_id=tarefa_id, meta=meta)


# ------------------------------------------------------------------------------------------ LLM
def _com_llm(comerciante, texto, cfg, meta, cliente=None):
    completar = cliente or llm.completar
    sistema = SISTEMA.format(loja=comerciante.nome_negocio, cidade=comerciante.regiao,
                             hoje=timezone.localdate().strftime("%d/%m/%Y"),
                             regras="; ".join(s.resumo_regras(comerciante)) or "nenhuma")
    msgs = [{"role": "system", "content": sistema}]
    anteriores = list(MensagemAgente.objects.filter(comerciante=comerciante).order_by("-criado_em", "-pk")
                      [1:HISTORICO + 1])[::-1]
    for m in anteriores:
        msgs.append({"role": "user" if m.papel == MensagemAgente.USUARIO else "assistant", "content": m.texto})
    msgs.append({"role": "user", "content": texto})
    tarefa_id = None
    for _ in range(MAX_PASSOS):
        msg = completar(cfg, msgs, fz.esquemas())
        chamadas = msg.get("tool_calls") or []
        if not chamadas:
            conteudo = (msg.get("content") or "").strip()
            return conteudo or "Pronto.", tarefa_id
        msgs.append({"role": "assistant", "content": msg.get("content") or "", "tool_calls": chamadas})
        for ch in chamadas:
            nome = ch["function"]["name"]
            try:
                args = json.loads(ch["function"].get("arguments") or "{}")
            except json.JSONDecodeError:
                args = {}
            res = fz.executar(comerciante, nome, args)
            meta["ferramentas"].append(nome)
            if nome == "preparar_proposta" and res.get("ok"):
                tarefa_id = res["proposta_id"]
            msgs.append({"role": "tool", "tool_call_id": ch.get("id", nome), "name": nome,
                         "content": json.dumps(res, ensure_ascii=False, default=str)})
    return "Consultei várias informações, mas não consegui concluir. Pode reformular o pedido?", tarefa_id


# ------------------------------------------------------------------------------------------ offline
def _norm(t):
    return s._norm(t)


def _numero_palavra(t):
    return re.sub(r"\b(" + "|".join(NUMEROS) + r")\b", lambda m: str(NUMEROS[m.group(1)]), t)


def extrair(texto: str) -> dict:
    """Extrai produto, quantidade, preço, prazo, nota e distância de uma frase."""
    t = _numero_palavra(texto.lower())
    d = {}
    m = re.search(r"r\$\s*(\d+(?:[.,]\d{1,2})?)|(\d+(?:[.,]\d{1,2})?)\s*reais", t)
    if m:
        d["preco"] = float((m.group(1) or m.group(2)).replace(",", "."))
        t = t.replace(m.group(0), " ")
    m = re.search(r"(\d+)\s*(?:dias?|d\b)", t)
    if m:
        d["prazo"] = int(m.group(1))
        t = t.replace(m.group(0), " ")
    m = re.search(r"(\d(?:[.,]\d)?)\s*(?:estrelas?|★)|(?:avalia\w*|nota)\D{0,20}(\d(?:[.,]\d)?)", t)
    if m:
        d["nota"] = float((m.group(1) or m.group(2)).replace(",", "."))
        t = t.replace(m.group(0), " ")
    m = re.search(r"(\d+)\s*km", t)
    if m:
        d["km"] = int(m.group(1))
        t = t.replace(m.group(0), " ")
    m = re.search(r"\b(\d{1,5})\b", t)
    if m:
        d["quantidade"] = int(m.group(1))
    p = s.produto_por_nome(texto)
    if p is not None and _norm(p.nome).split()[0] in _norm(texto):
        d["produto"] = p
    return d


def _tem(t, *padroes):
    return any(re.search(p, t) for p in padroes)


def _offline(c, texto, meta):
    t = _norm(_numero_palavra(texto.lower()))
    d = extrair(texto)
    usar = lambda nome, **kw: (meta["ferramentas"].append(nome), fz.executar(c, nome, kw))[1]  # noqa: E731

    # 1) memória: regras ditas em linguagem natural
    if _tem(t, r"\bnunca\b", r"nao aceit", r"\bpriorizar\b", r"\bprefer", r"\bprefir", r"\bprefiro\b", r"\bso aceit", r"\bso (quero )?fornecedor",
            r"\blimite\b", r"\bbloque", r"nao (quero )?(comprar|usar) (d[aoe] |com )?(fornecedor|f\d)", r"\blembr"):
        if _tem(t, r"\bquais\b", r"\bminhas regras\b") and not (d.get("preco") or d.get("prazo") or d.get("nota")):
            return _fmt_regras(usar("consultar_regras")), None, []
        salvas = []
        if d.get("preco") is not None:
            if d.get("produto"):
                salvas.append(usar("salvar_regra", tipo="preco_max_produto", valor=d["preco"], produto=d["produto"].nome))
            elif _tem(t, r"pedido", r"total", r"gastar"):
                salvas.append(usar("salvar_regra", tipo="orcamento_max", valor=d["preco"]))
            else:
                salvas.append(usar("salvar_regra", tipo="preco_max_geral", valor=d["preco"]))
        if d.get("prazo") is not None:
            salvas.append(usar("salvar_regra", tipo="prazo_max", valor=d["prazo"]))
        if d.get("nota") is not None:
            salvas.append(usar("salvar_regra", tipo="nota_minima", valor=d["nota"]))
        if d.get("km") is not None:
            salvas.append(usar("salvar_regra", tipo="distancia_max", valor=d["km"]))
        if _tem(t, r"regia", r"proxim", r"perto", r"local"):
            salvas.append(usar("salvar_regra", tipo="priorizar_regiao"))
        m = re.search(r"\b(f\d)\b", t)
        if _tem(t, r"bloque", r"nao (quero )?(comprar|usar)") and m:
            salvas.append(usar("salvar_regra", tipo="bloquear_fornecedor", fornecedor=m.group(1)))
        ok = [x["regra_salva"] for x in salvas if x.get("ok")]
        erros = [x["erro"] for x in salvas if x.get("erro")]
        if ok:
            txt = "Combinado! Vou seguir esta regra em todas as sugestões:\n" + "\n".join(f"- {r}" for r in ok)
            return txt + ("\n" + " ".join(erros) if erros else ""), None, [
                {"rotulo": "Ver todas as regras", "mensagem": "Quais são minhas regras?"}]
        if erros:
            return " ".join(erros), None, []
        if not _tem(t, r"\bquais\b", r"\bregras?\b"):
            return ("Não entendi qual regra salvar. Exemplos: “Nunca pagar mais de R$ 20 em camiseta”, "
                    "“Não aceitar entregas acima de 7 dias”, “Só fornecedores com 4 estrelas”."), None, []

    if _tem(t, r"\bregras?\b", r"\bpreferencia", r"\blimites?\b"):
        return _fmt_regras(usar("consultar_regras")), None, []

    # 2) atrasos e pedidos
    if _tem(t, r"atras", r"nao cheg", r"ainda nao chegou", r"demor"):
        return _fmt_atrasos(usar("consultar_pedidos", somente_atrasados=True)), None, []
    if _tem(t, r"\bpedidos?\b") and _tem(t, r"\bmeus\b", r"status", r"ultimos?", r"andamento", r"como est", r"recentes?"):
        return _fmt_pedidos(usar("consultar_pedidos")), None, []

    # 3) compra explícita → proposta aguardando aprovação
    comprar = _tem(t, r"\bcompr(ar|e|a)\b", r"\bprepar", r"\bmont(e|ar)\b", r"\bpedir\b", r"\bencomend",
                   r"fazer (o |um )?pedido", r"\bpreciso de\b", r"\bquero\b", r"\bcarrinho\b")
    comparar = _tem(t, r"compar", r"melhor(es)? (fornecedor|opca|preco)", r"mais barat", r"quem vende",
                    r"\bbusc", r"\bencontr", r"\bopco", r"fornecedores? de", r"\bcotac", r"\bcota\b")
    if d.get("produto") and comprar and not comparar:
        q = d.get("quantidade") or _qtd_sugerida(c, d["produto"])
        if not q:
            return f"Quantas unidades de {d['produto'].nome.lower()} você quer?", None, []
        m = re.search(r"\b(f\d)\b", t) or re.search(r"\b(?:com|da|do|de) ([a-z]+ ?[a-z]*)$", t)
        res = usar("preparar_proposta", produto=d["produto"].nome, quantidade=q, preco_max=d.get("preco"),
                   prazo_max=d.get("prazo"), fornecedor=m.group(1) if m else None)
        if res.get("ok"):
            return (f"Preparei a sugestão: {q} un de {d['produto'].nome.lower()} com **{res['fornecedor']}** – "
                    f"{brl(res['preco'])}/un, entrega em {res['prazo']} dias, total **{brl(res['total'])}**.\n"
                    "Ela está logo abaixo e no topo da página. Nada foi comprado: revise e aprove se estiver de acordo."
                    ), res["proposta_id"], []
        return ("Não consegui montar a compra: " + res.get("erro", res.get("mensagem", "")) +
                ("\n" + "\n".join(f"- {x}" for x in res.get("motivos", [])) if res.get("motivos") else "")), None, []

    if d.get("produto") and (comparar or comprar or d.get("quantidade")):
        q = d.get("quantidade") or _qtd_sugerida(c, d["produto"]) or 50
        res = usar("comparar_ofertas", produto=d["produto"].nome, quantidade=q, preco_max=d.get("preco"),
                   prazo_max=d.get("prazo"))
        return _fmt_comparacao(res, q, assumiu=not d.get("quantidade"))

    # 4) estoque e reposição
    if _tem(t, r"estoque", r"quanto (eu )?tenho", r"vai acabar", r"\bacab"):
        return _fmt_estoque(usar("consultar_estoque", produto=d["produto"].nome if d.get("produto") else None)), None, []
    if _tem(t, r"\brepo", r"\bpreciso comprar\b", r"o que (eu )?(devo|preciso|tenho que) (comprar|pedir|repor)",
            r"quando (devo|preciso|tenho que) (comprar|pedir)", r"esta semana", r"\bfalta"):
        return _fmt_reposicao(c, usar("prever_reposicao", produto=d["produto"].nome if d.get("produto") else None))

    # 5) recomendações
    if _tem(t, r"recomend", r"novos? fornecedor", r"parecid", r"descobr", r"indica", r"sugest"):
        return _fmt_recomendacoes(usar("recomendar_fornecedores")), None, []

    if d.get("produto"):
        res = usar("comparar_ofertas", produto=d["produto"].nome, quantidade=_qtd_sugerida(c, d["produto"]) or 50)
        return _fmt_comparacao(res, res["quantidade"], assumiu=True)

    return ("Posso ajudar com:\n- **Reposição**: “O que preciso comprar esta semana?”\n"
            "- **Comparar fornecedores**: “Compare 100 camisetas até R$ 20 em 5 dias”\n"
            "- **Preparar uma compra** (você aprova): “Prepare 100 camisetas”\n"
            "- **Pedidos atrasados**: “Tenho pedido atrasado?”\n"
            "- **Regras**: “Nunca pagar mais de R$ 20 em camiseta”, “Só fornecedores com 4 estrelas”"), None, [
        {"rotulo": x, "mensagem": x} for x in SUGESTOES[:3]]


def _qtd_sugerida(c, produto):
    from inteligencia.reposicao import previsoes
    p = next((x for x in previsoes(c) if x["produto"].pk == produto.pk), None)
    return p["quantidade_sugerida"] if p else None


# ------------------------------------------------------------------------------------------ formatação
def _fmt_regras(r):
    return "Suas regras de compra:\n" + "\n".join(f"- {x}" for x in r["regras"]) + \
        "\nVocê pode mudar na seção “Suas regras” ou me dizer, por exemplo, “Não aceitar entregas acima de 7 dias”."


def _fmt_atrasos(r):
    if not r["atrasados"]:
        return "Nenhum pedido atrasado. Todos estão dentro do prazo previsto."
    linhas = [f"- Pedido #{a['pedido']} ({a['produtos']}) de **{a['fornecedor']}**: previsto para {a['previsto']}, "
              f"{a['dias_atraso']} dia(s) de atraso, status “{a['status']}”. Contato: {a['telefone'] or '—'}."
              for a in r["atrasados"]]
    return "Encontrei pedido(s) atrasado(s):\n" + "\n".join(linhas) + \
        "\nSugiro falar com o fornecedor. Na lista de sugestões há alternativas, caso precise."


def _fmt_pedidos(r):
    if not r.get("recentes"):
        return "Você ainda não tem pedidos."
    linhas = [f"- #{p['pedido']} · {p['data']} · {p['produtos']} · {p['fornecedor']} · {brl(p['total'])} · {p['status']}"
              for p in r["recentes"]]
    extra = f"\nAtenção: {len(r['atrasados'])} pedido(s) atrasado(s)." if r["atrasados"] else ""
    return "Seus pedidos mais recentes:\n" + "\n".join(linhas) + extra


def _fmt_estoque(r):
    if not r["estoque"]:
        return "Ainda não consigo estimar seu estoque: preciso de pelo menos 3 compras do mesmo produto."
    linhas = []
    for e in r["estoque"]:
        dias = e["dias_restantes"]
        linhas.append(f"- **{e['produto']}**: ~{e['estoque_atual']} un ({e['fonte']}); vende ~"
                      f"{str(e['vende_por_dia']).replace('.', ',')}/dia → acaba em {dias} dia(s) ({e['acaba_em']}).")
    return "Seu estoque:\n" + "\n".join(linhas) + \
        "\nSe a contagem real for diferente, informe em “Estoque atual” para eu recalcular."


def _fmt_reposicao(c, r):
    if not r["previsoes"]:
        return "Ainda não tenho histórico suficiente (3 compras do mesmo produto) para prever reposições.", None, []
    urg = [p for p in r["previsoes"] if p["urgente"]]
    linhas = []
    for p in r["previsoes"]:
        quando = "**peça hoje**" if p["dias_para_pedir"] <= 0 else f"peça até **{p['pedir_ate']}**"
        linhas.append(f"- **{p['produto']}**: acaba perto de {p['acaba_em']}; {quando}; sugiro "
                      f"{p['quantidade_sugerida']} un (confiança {p['confianca']}).")
    abertas = TarefaAgente.objects.filter(comerciante=c, status=TarefaAgente.PROPOSTA, tipo=TarefaAgente.REPOSICAO)
    tarefa = abertas.first()
    txt = ("Isto precisa de atenção:\n" if urg else "Nada urgente agora. Próximas reposições:\n") + "\n".join(linhas)
    acoes = []
    if tarefa:
        txt += "\nJá deixei uma sugestão de compra pronta para você aprovar."
    elif urg:
        p = urg[0]
        acoes = [{"rotulo": f"Preparar {p['quantidade_sugerida']} {p['produto'].lower()}",
                  "mensagem": f"Prepare a compra de {p['quantidade_sugerida']} {p['produto']}"}]
    return txt, tarefa.pk if tarefa else None, acoes


def _fmt_comparacao(r, q, assumiu=False):
    if r.get("erro"):
        return r["erro"], None, []
    nome = r["produto"].lower()
    if not r["opcoes"]:
        txt = f"Nenhum fornecedor de {nome} atende às suas regras para {q} un."
        if r["descartados"]:
            txt += "\n" + "\n".join(f"- {x}" for x in r["descartados"])
        return txt, None, []
    linhas = [f"{i}. **{o['fornecedor']}** – {brl(o['preco'])}/un · total {brl(o['total'])} · {o['prazo']} dias · "
              f"avaliação {str(o['nota']).replace('.', ',')}" for i, o in enumerate(r["opcoes"], 1)]
    txt = (f"Para {q} un de {nome}" + (" (quantidade sugerida pelo seu ritmo de vendas)" if assumiu else "") +
           ", as melhores opções dentro das suas regras:\n" + "\n".join(linhas))
    txt += f"\n{r['opcoes'][0]['por_que']}"
    if r["descartados"]:
        txt += "\nFicaram de fora: " + "; ".join(r["descartados"]) + "."
    melhor = r["opcoes"][0]["fornecedor"]
    acoes = [{"rotulo": f"Preparar pedido com {melhor.split(' (')[0]}",
              "mensagem": f"Prepare a compra de {q} {r['produto']} com {melhor.split('(')[-1].rstrip(')')}"}]
    return txt, None, acoes


def _fmt_recomendacoes(r):
    if not r["recomendacoes"]:
        return "Ainda não tenho recomendações: faça algumas compras para eu conhecer seu perfil."
    return "Fornecedores que podem interessar:\n" + "\n".join(
        f"- **{x['fornecedor']}** ({x['regiao']}): {x['motivo']}" for x in r["recomendacoes"][:3])
