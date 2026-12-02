"""Núcleo do Agente de Compras: regras do comerciante, avaliação de ofertas, estoque, atrasos,
propostas e aprovação. Tudo aqui é determinístico e testável; o LLM (opcional) só conversa
e chama estas funções através de `ferramentas.py`.

Garantias de segurança (pedido da proposta):
- o agente NUNCA cria pedido nem pagamento: no máximo coloca itens no carrinho após "Aprovar";
- limites declarados (preço, prazo, nota, distância, valor, quantidade, fornecedores bloqueados)
  são verificados ao sugerir E de novo ao aprovar;
- toda consulta, sugestão e decisão vai para o RegistroAcao.
"""
from __future__ import annotations

import math
from datetime import timedelta
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from busca.servicos import executar_busca
from catalogo.models import Oferta, Produto
from grafo.algoritmos import brl
from inteligencia.modelo_escolha import pesos_aprendidos
from inteligencia.reposicao import previsoes
from pedidos.models import Pedido

from .models import EstoqueInformado, RegistroAcao, RegrasAgente, RegraProduto, TarefaAgente

SEM_LIMITE_PRECO = 10**6
SEM_LIMITE_PRAZO = 365
DIAS_SILENCIO_DESCARTE = 7      # não repetir uma sugestão descartada por 7 dias
DIAS_VALIDADE_PROPOSTA = 7
INTERVALO_CICLO = timedelta(minutes=10)


# ----------------------------------------------------------------------------- registro
def registrar(comerciante, ator, acao, descricao, tarefa=None, **dados):
    return RegistroAcao.objects.create(comerciante=comerciante, ator=ator, acao=acao,
                                       descricao=descricao[:300], tarefa=tarefa, dados=_json(dados))


def _json(v):
    """Converte Decimal/datas/objetos para algo que cabe em JSONField."""
    if isinstance(v, dict):
        return {str(k): _json(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_json(x) for x in v]
    if isinstance(v, Decimal):
        return float(v)
    if hasattr(v, "isoformat"):
        return v.isoformat()
    if isinstance(v, (str, int, float, bool)) or v is None:
        return v
    return str(v)


# ----------------------------------------------------------------------------- regras
def regras(comerciante) -> RegrasAgente:
    r, _ = RegrasAgente.objects.get_or_create(comerciante=comerciante)
    return r


def resumo_regras(comerciante) -> list[str]:
    r = regras(comerciante)
    linhas = []
    for rp in RegraProduto.objects.filter(comerciante=comerciante).select_related("produto"):
        linhas.append(f"Nunca pagar mais de {brl(float(rp.preco_max))} por unidade de {rp.produto.nome.lower()}")
    if r.preco_max_unitario is not None:
        linhas.append(f"Nunca pagar mais de {brl(float(r.preco_max_unitario))} por unidade (qualquer produto)")
    if r.prazo_max_dias:
        linhas.append(f"Não aceitar entregas acima de {r.prazo_max_dias} dias")
    if r.nota_minima is not None:
        linhas.append(f"Só fornecedores com avaliação a partir de {float(r.nota_minima):.1f}".replace(".", ",") + " ★")
    if r.distancia_max_km:
        linhas.append(f"Só fornecedores a até {r.distancia_max_km} km")
    if r.orcamento_max_pedido is not None:
        linhas.append(f"Pedidos de no máximo {brl(float(r.orcamento_max_pedido))}")
    if r.quantidade_max_pedido:
        linhas.append(f"No máximo {r.quantidade_max_pedido} unidades por item")
    if r.priorizar_regiao:
        linhas.append("Priorizar fornecedores mais próximos")
    bloq = list(r.fornecedores_bloqueados.all()) if r.pk else []
    if bloq:
        linhas.append("Não usar: " + ", ".join(f.nome_negocio for f in bloq))
    return linhas


def limites(comerciante, produto, preco_max=None, prazo_max=None, fonte_prazo="pedido agora") -> dict:
    """Limite efetivo = o mais restritivo entre o que foi pedido agora e as regras salvas."""
    r = regras(comerciante)
    precos = []
    if preco_max is not None:
        precos.append((float(preco_max), "pedido agora"))
    rp = RegraProduto.objects.filter(comerciante=comerciante, produto=produto).first()
    if rp:
        precos.append((float(rp.preco_max), f"sua regra para {produto.nome.lower()}"))
    if r.preco_max_unitario is not None:
        precos.append((float(r.preco_max_unitario), "sua regra geral"))
    prazos = []
    if prazo_max is not None:
        prazos.append((int(prazo_max), fonte_prazo))
    if r.prazo_max_dias:
        prazos.append((int(r.prazo_max_dias), "sua regra de prazo"))
    preco = min(precos) if precos else (None, None)
    prazo = min(prazos) if prazos else (None, None)
    return {"preco": preco[0], "preco_fonte": preco[1], "prazo": prazo[0], "prazo_fonte": prazo[1],
            "nota": float(r.nota_minima) if r.nota_minima is not None else None,
            "distancia": r.distancia_max_km, "orcamento": float(r.orcamento_max_pedido) if r.orcamento_max_pedido is not None else None,
            "quantidade": r.quantidade_max_pedido, "priorizar_regiao": r.priorizar_regiao,
            "bloqueados": set(r.fornecedores_bloqueados.values_list("pk", flat=True))}


def _motivos(o, quantidade, lim) -> list[str]:
    m = []
    if lim["preco"] is not None and o.preco > lim["preco"] + 1e-9:
        m.append(f"preço {brl(o.preco)} acima do limite de {brl(lim['preco'])} ({lim['preco_fonte']})")
    if lim["prazo"] is not None and o.prazo_total > lim["prazo"]:
        m.append(f"entrega em {o.prazo_total} dias, acima de {lim['prazo']} ({lim['prazo_fonte']})")
    if o.estoque < quantidade:
        m.append(f"só tem {o.estoque} em estoque")
    if quantidade < o.pedido_minimo:
        m.append(f"pedido mínimo de {o.pedido_minimo} un")
    if lim["nota"] is not None:
        if o.novo:
            m.append("fornecedor novo, ainda sem avaliações")
        elif o.nota < lim["nota"]:
            m.append(f"avaliação {o.nota:.1f} abaixo do mínimo {lim['nota']:.1f}".replace(".", ","))
    if lim["distancia"] and o.dist > lim["distancia"]:
        m.append(f"fica a {int(o.dist)} km (limite {lim['distancia']} km)")
    if o.fornecedor in lim["bloqueados"]:
        m.append("fornecedor que você pediu para não usar")
    if lim["orcamento"] is not None and o.preco * quantidade > lim["orcamento"] + 1e-9:
        m.append(f"total {brl(o.preco * quantidade)} passa do seu limite por pedido ({brl(lim['orcamento'])})")
    return m


def _linha(o, quantidade, posicao=None, score=None, motivos=None, explicacao=""):
    return {"oferta_id": o.oferta_id, "fornecedor_id": o.fornecedor, "fornecedor": o.nome, "regiao": o.regiao,
            "preco": round(o.preco, 2), "total": round(o.preco * quantidade, 2), "prazo": o.prazo_total,
            "distancia_km": int(o.dist), "nota": round(o.nota, 1), "novo": o.novo, "estoque": o.estoque,
            "pedido_minimo": o.pedido_minimo, "posicao": posicao, "score": score,
            "motivos": motivos or [], "explicacao": explicacao.split(" Perfil ")[0]}


def avaliar_ofertas(comerciante, produto, quantidade, preco_max=None, prazo_max=None, excluir_fornecedor=None,
                    fonte_prazo="pedido agora"):
    """Busca (rotas + filtros) → aplica as regras do comerciante → ordena pelos pesos aprendidos.

    Devolve {"aprovadas": [...], "rejeitadas": [...], "limites": {...}} com motivos em linguagem de negócio.
    """
    quantidade = max(1, int(quantidade))
    lim = limites(comerciante, produto, preco_max, prazo_max, fonte_prazo)
    pesos = pesos_aprendidos(comerciante)["pesos"]
    res = executar_busca(produto.pk, quantidade, lim["preco"] or SEM_LIMITE_PRECO, lim["prazo"] or SEM_LIMITE_PRAZO,
                         comerciante.regiao_id, pesos_ia=pesos)
    ranking = res["rankings"]["ia"]
    aprovadas, rejeitadas = [], []
    for r in ranking:
        o = r["opcao"]
        if excluir_fornecedor and o.fornecedor == excluir_fornecedor:
            continue
        m = _motivos(o, quantidade, lim)
        if m:
            rejeitadas.append(_linha(o, quantidade, motivos=m))
        else:
            aprovadas.append(_linha(o, quantidade, score=r["score"], explicacao=r["explicacao"]))
    for o in res["excluidas"]:
        if excluir_fornecedor and o.fornecedor == excluir_fornecedor:
            continue
        rejeitadas.append(_linha(o, quantidade, motivos=_motivos(o, quantidade, lim) or o.motivos))
    if lim["priorizar_regiao"]:
        aprovadas.sort(key=lambda a: (a["distancia_km"] > 300, -(a["score"] or 0)))
    for i, a in enumerate(aprovadas, start=1):
        a["posicao"] = i
    rejeitadas.sort(key=lambda a: a["preco"])
    lim_saida = {k: v for k, v in lim.items() if k != "bloqueados"}
    return {"produto": produto.nome, "produto_id": produto.pk, "quantidade": quantidade,
            "aprovadas": aprovadas, "rejeitadas": rejeitadas, "limites": lim_saida, "sem_rota": res["sem_rota"]}


def comparar_texto(av) -> str:
    """Comparação curta entre a 1ª opção e as seguintes (para o chat e para o 'Por quê?')."""
    if not av["aprovadas"]:
        return "Nenhum fornecedor atende a todas as suas regras para este pedido."
    a = av["aprovadas"][0]
    partes = [f"Melhor opção: {a['fornecedor']} – {brl(a['preco'])}/un, total {brl(a['total'])}, "
              f"entrega em {a['prazo']} dias, avaliação {str(a['nota']).replace('.', ',')}."]
    for b in av["aprovadas"][1:3]:
        dif = b["total"] - a["total"]
        rel = f"{brl(abs(dif))} {'mais caro' if dif > 0 else 'mais barato'}" if abs(dif) >= 0.01 else "mesmo preço"
        dp = b["prazo"] - a["prazo"]
        prazo = f"{abs(dp)} dia{'s' if abs(dp) != 1 else ''} {'mais lento' if dp > 0 else 'mais rápido'}" if dp else "mesmo prazo"
        partes.append(f"{b['fornecedor']}: {rel}, {prazo}.")
    return " ".join(partes)


# ----------------------------------------------------------------------------- estoque
def estoque(comerciante, hoje=None) -> list[dict]:
    """Estoque atual por produto: contagem informada (descontando o consumo desde então)
    ou estimativa do modelo de consumo (taxa × dias até acabar)."""
    hoje = hoje or timezone.localdate()
    saida = []
    for p in previsoes(comerciante, hoje):
        inf = (EstoqueInformado.objects.filter(comerciante=comerciante, produto=p["produto"])
               .order_by("-informado_em").first())
        taxa = max(p["taxa"], 0.01)
        if inf:
            dias = (hoje - timezone.localtime(inf.informado_em).date()).days
            atual = max(0, round(inf.quantidade - taxa * dias))
            fonte = f"informado por você em {timezone.localtime(inf.informado_em):%d/%m}"
        else:
            dias_restantes = max(0, (p["prevista"] - hoje).days)
            atual = max(0, round(taxa * dias_restantes))
            fonte = "estimado pelo seu ritmo de vendas"
        if inf:
            dias_restantes = math.floor(atual / taxa)
        acaba_em = hoje + timedelta(days=dias_restantes) if dias_restantes is not None else None
        saida.append({"produto": p["produto"], "estoque": atual, "fonte": fonte, "informado": bool(inf),
                      "taxa": p["taxa"], "dias_restantes": dias_restantes, "acaba_em": acaba_em,
                      "previsao": p})
    return saida


# ----------------------------------------------------------------------------- atrasos
def pedidos_atrasados(comerciante, hoje=None) -> list[dict]:
    hoje = hoje or timezone.localdate()
    saida = []
    qs = (Pedido.objects.filter(comerciante=comerciante, status__in=[Pedido.NOVO, Pedido.CONFIRMADO, Pedido.ENVIADO])
          .select_related("fornecedor").prefetch_related("itens__oferta__produto"))
    for p in qs:
        if p.prazo_estimado_dias and p.entrega_prevista < hoje:
            saida.append({"pedido": p, "dias_atraso": (hoje - p.entrega_prevista).days,
                          "produtos": ", ".join(str(i.oferta.produto) for i in p.itens.all())})
    return sorted(saida, key=lambda a: -a["dias_atraso"])


# ----------------------------------------------------------------------------- propostas
def _passo(titulo, detalhe, ok=True):
    return {"titulo": titulo, "detalhe": detalhe, "ok": ok}


def montar_proposta_compra(comerciante, produto, quantidade, prazo_ate_acabar=None, preco_max=None,
                           prazo_max=None, tipo=TarefaAgente.CONVERSA, chave="", contexto=None, fornecedor_id=None):
    """Monta (sem salvar) itens, alternativas e o raciocínio de uma compra. Não compra nada."""
    contexto = contexto or []
    passos = [_passo("Objetivo", f"Repor {quantidade} un de {produto.nome.lower()} sem passar das suas regras.")]
    passos += contexto
    prazo_pedido = prazo_max
    urgente = prazo_ate_acabar is not None
    if urgente:
        prazo_pedido = min(x for x in (prazo_max, max(1, prazo_ate_acabar)) if x is not None)
    av = avaliar_ofertas(comerciante, produto, quantidade, preco_max, prazo_pedido,
                         fonte_prazo="antes do estoque acabar" if urgente and prazo_pedido != prazo_max else "pedido agora")
    relaxou = False
    if urgente and not av["aprovadas"] and prazo_pedido != prazo_max:
        av = avaliar_ofertas(comerciante, produto, quantidade, preco_max, prazo_max)
        relaxou = True
    passos.append(_passo("Busca", f"Consultei {len(av['aprovadas']) + len(av['rejeitadas'])} fornecedores de "
                         f"{produto.nome.lower()} e as rotas até {comerciante.regiao}."))
    escolhida = None
    if fornecedor_id:
        escolhida = next((a for a in av["aprovadas"] if a["fornecedor_id"] == fornecedor_id), None)
    if escolhida is None and av["aprovadas"]:
        atrasados = {a["pedido"].fornecedor_id: a for a in pedidos_atrasados(comerciante)}
        escolhida = next((a for a in av["aprovadas"] if a["fornecedor_id"] not in atrasados), av["aprovadas"][0])
        evitados = [a for a in av["aprovadas"][:av["aprovadas"].index(escolhida)]]
        for a in evitados:
            ped = atrasados[a["fornecedor_id"]]["pedido"]
            passos.append(_passo("Cuidado", f"Deixei {a['fornecedor']} em 2º plano: o pedido #{ped.pk} com ele está "
                                 f"{atrasados[a['fornecedor_id']]['dias_atraso']} dia(s) atrasado.", ok=False))
        if escolhida["fornecedor_id"] in atrasados:
            ped = atrasados[escolhida["fornecedor_id"]]
            passos.append(_passo("Cuidado", f"{escolhida['fornecedor']} tem o pedido #{ped['pedido'].pk} atrasado, "
                                 "mas é a única opção dentro das suas regras.", ok=False))
    lim = av["limites"]
    verif = []
    if lim["preco"] is not None:
        verif.append(f"preço ≤ {brl(lim['preco'])}")
    if lim["prazo"] is not None:
        verif.append(f"entrega ≤ {lim['prazo']} dias")
    if lim["nota"] is not None:
        verif.append(f"avaliação ≥ {lim['nota']:.1f}".replace(".", ","))
    if lim["orcamento"] is not None:
        verif.append(f"pedido ≤ {brl(lim['orcamento'])}")
    if escolhida is None:
        passos.append(_passo("Verificação", "Nenhum fornecedor atende às regras: " + "; ".join(
            f"{r['fornecedor']} – {r['motivos'][0]}" for r in av["rejeitadas"][:3]) + ".", ok=False))
        return {"ok": False, "avaliacao": av, "passos": passos}
    if urgente and not relaxou:
        passos.append(_passo("Prazo", f"Só considerei quem entrega em até {prazo_pedido} dias, antes do estoque acabar."))
    elif relaxou:
        passos.append(_passo("Prazo", f"Ninguém entrega antes do estoque acabar ({prazo_ate_acabar} dias); "
                             f"mostrei a opção mais rápida dentro das suas regras.", ok=False))
    passos.append(_passo("Comparação", comparar_texto(av) + " A ordem usa o que a IA aprendeu com as suas compras."))
    passos.append(_passo("Regras", "Dentro dos seus limites: " + (", ".join(verif) if verif else "nenhum limite definido") + "."))
    passos.append(_passo("Decisão", "Aguardando a sua aprovação. Nada é comprado nem pago sem você."))
    alternativas = [a for a in av["aprovadas"] if a is not escolhida][:3] + av["rejeitadas"][:3]
    item = {k: escolhida[k] for k in ("oferta_id", "fornecedor_id", "fornecedor", "regiao", "preco", "prazo",
                                      "nota", "distancia_km", "pedido_minimo", "estoque")}
    item.update(produto=produto.nome, produto_id=produto.pk, quantidade=quantidade, total=escolhida["total"])
    return {"ok": True, "avaliacao": av, "passos": passos, "itens": [item], "alternativas": alternativas,
            "verificacoes": verif, "limites": lim, "explicacao": escolhida["explicacao"], "relaxou": relaxou,
            "tipo": tipo, "chave": chave}


def salvar_proposta(comerciante, m, titulo, resumo, prioridade=2, ator=RegistroAcao.AGENTE):
    t = TarefaAgente.objects.create(
        comerciante=comerciante, tipo=m.get("tipo", TarefaAgente.CONVERSA), chave=m.get("chave", ""),
        prioridade=prioridade, titulo=titulo, resumo=resumo, passos=_json(m["passos"]),
        dados=_json({"itens": m["itens"], "alternativas": m["alternativas"], "verificacoes": m["verificacoes"],
                     "limites": m["limites"], "pmax": m["limites"]["preco"], "tmax": m["limites"]["prazo"]}))
    registrar(comerciante, ator, "sugeriu_compra", f"Sugeriu: {titulo}", tarefa=t,
              total=sum(i["total"] for i in m["itens"]))
    return t


def total_tarefa(t: TarefaAgente):
    return sum(i["quantidade"] * i["preco"] for i in t.dados.get("itens", []))


# ----------------------------------------------------------------------------- aprovação
class ErroAprovacao(Exception):
    pass


def validar_itens(comerciante, itens) -> list[str]:
    """Revalida no momento da aprovação: oferta ativa, estoque, mínimo e regras (podem ter mudado)."""
    erros = []
    total = 0
    for it in itens:
        o = Oferta.objects.select_related("produto", "fornecedor").filter(pk=it["oferta_id"]).first()
        q = int(it["quantidade"])
        if o is None or not o.ativa:
            erros.append(f"A oferta de {it['produto']} ({it['fornecedor']}) não está mais disponível.")
            continue
        if q <= 0:
            erros.append("A quantidade precisa ser maior que zero.")
            continue
        if q > o.estoque:
            erros.append(f"{o.fornecedor.nome_negocio} tem só {o.estoque} un de {o.produto.nome.lower()}.")
        if q < o.pedido_minimo:
            erros.append(f"O pedido mínimo de {o.fornecedor.nome_negocio} é {o.pedido_minimo} un.")
        lim = limites(comerciante, o.produto)
        if lim["preco"] is not None and float(o.preco) > lim["preco"] + 1e-9:
            erros.append(f"O preço mudou para {brl(float(o.preco))}, acima do seu limite de {brl(lim['preco'])}.")
        if lim["quantidade"] and q > lim["quantidade"]:
            erros.append(f"{q} un passa do seu limite de {lim['quantidade']} un por item.")
        if o.fornecedor_id in lim["bloqueados"]:
            erros.append(f"{o.fornecedor.nome_negocio} está na sua lista de fornecedores bloqueados.")
        total += float(o.preco) * q
        it["preco"] = float(o.preco)
    r = regras(comerciante)
    if r.orcamento_max_pedido is not None and total > float(r.orcamento_max_pedido) + 1e-9:
        erros.append(f"O total {brl(total)} passa do seu limite por pedido ({brl(float(r.orcamento_max_pedido))}).")
    return erros


def aprovar(tarefa: TarefaAgente, carrinho, quantidades: dict | None = None):
    """Aprovação explícita do comerciante → itens no carrinho (perfil "IA"). O pagamento continua
    sendo uma etapa separada, feita por ele no checkout."""
    if tarefa.status != TarefaAgente.PROPOSTA:
        raise ErroAprovacao("Esta sugestão já foi decidida.")
    itens = [dict(i) for i in tarefa.dados.get("itens", [])]
    if not itens:
        raise ErroAprovacao("Esta sugestão não tem itens para comprar.")
    alterou = []
    for i, it in enumerate(itens):
        if quantidades and str(i) in quantidades:
            nova = int(quantidades[str(i)])
            if nova != it["quantidade"]:
                alterou.append(f"{it['produto']}: {it['quantidade']} → {nova} un")
                it["quantidade"] = nova
    erros = validar_itens(tarefa.comerciante, itens)
    if erros:
        registrar(tarefa.comerciante, RegistroAcao.SISTEMA, "aprovacao_bloqueada",
                  "Aprovação bloqueada pelas verificações: " + " ".join(erros), tarefa=tarefa)
        raise ErroAprovacao(" ".join(erros))
    with transaction.atomic():
        _efetivar(tarefa, carrinho, itens, alterou)
    return tarefa


def _efetivar(tarefa, carrinho, itens, alterou):
    for it in itens:
        o = Oferta.objects.get(pk=it["oferta_id"])
        carrinho.adicionar(o, it["quantidade"], perfil="ia", somar=False,
                           pmax=tarefa.dados.get("pmax"), tmax=tarefa.dados.get("tmax"))
        carrinho.dados[str(o.pk)]["tarefa"] = tarefa.pk
    carrinho.salvar()
    tarefa.dados = {**tarefa.dados, "itens": itens}
    tarefa.status = TarefaAgente.APROVADA
    tarefa.decidida_em = timezone.now()
    tarefa.save()
    if alterou:
        registrar(tarefa.comerciante, RegistroAcao.USUARIO, "alterou_quantidade", "Alterou: " + "; ".join(alterou),
                  tarefa=tarefa)
    registrar(tarefa.comerciante, RegistroAcao.USUARIO, "aprovou",
              f"Aprovou “{tarefa.titulo}” – itens no carrinho, aguardando pagamento no checkout.", tarefa=tarefa,
              total=sum(i["quantidade"] * i["preco"] for i in itens))


def descartar(tarefa: TarefaAgente, motivo=""):
    if not tarefa.aberta:
        raise ErroAprovacao("Esta sugestão já foi decidida.")
    tarefa.status = TarefaAgente.DESCARTADA
    tarefa.decidida_em = timezone.now()
    tarefa.dados = {**tarefa.dados, "motivo_descarte": motivo}
    tarefa.save()
    registrar(tarefa.comerciante, RegistroAcao.USUARIO, "descartou",
              f"Descartou “{tarefa.titulo}”" + (f": {motivo}" if motivo else "."), tarefa=tarefa)


def marcar_executadas(comerciante, ids, pedidos):
    nums = ", ".join(f"#{p.pk}" for p in pedidos)
    for t in TarefaAgente.objects.filter(comerciante=comerciante, pk__in=ids, status=TarefaAgente.APROVADA):
        t.status = TarefaAgente.EXECUTADA
        t.dados = {**t.dados, "pedidos": [p.pk for p in pedidos]}
        t.save()
        registrar(comerciante, RegistroAcao.USUARIO, "pagou",
                  f"Confirmou o pagamento no checkout: pedido(s) {nums}.", tarefa=t)


def produto_por_nome(texto: str):
    """Casa o nome escrito pelo usuário/LLM com um produto do catálogo (sem acento, singular)."""
    alvo = _norm(texto)
    if not alvo:
        return None
    melhor, pontos = None, 0
    for p in Produto.objects.all():
        nome = _norm(p.nome)
        palavras = nome.split()
        if alvo == nome:
            return p
        s = 0
        if nome in alvo:
            s = 3 + len(palavras)
        elif all(w in alvo for w in palavras):
            s = 2 + len(palavras)
        elif palavras[0] in alvo or alvo in nome:
            s = 1 + (1 if any(w in alvo for w in palavras[1:]) else 0)
        if s > pontos:
            melhor, pontos = p, s
    return melhor


def _norm(s):
    import unicodedata
    s = unicodedata.normalize("NFKD", (s or "").lower())
    s = "".join(c for c in s if not unicodedata.combining(c))
    palavras = []
    for w in s.replace("-", " ").split():
        w = w.strip(".,;:!?()\"'")
        if len(w) > 3 and w.endswith("ns"):
            w = w[:-2] + "m"
        elif len(w) > 3 and w.endswith("s"):
            w = w[:-1]
        palavras.append(w)
    return " ".join(palavras)
