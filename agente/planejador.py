"""Modo proativo: o ciclo do agente (objetivo → contexto → plano → ferramentas → verificação →
proposta aguardando aprovação). Roda ao abrir o painel (no máximo a cada 10 min), no botão
"Verificar agora" e no comando `python manage.py agente_ciclo`.

Políticas:
1. Reposição  – previsão de fim de estoque dentro da janela → proposta de compra com prazo
                limitado aos dias que faltam para o estoque acabar.
2. Atraso     – pedido não entregue depois da data prevista → aviso + alternativas.
3. Economia   – outro fornecedor dentro das regras sai ≥ 8% mais barato que o habitual.
Sugestões abertas não são duplicadas; descartadas ficam em silêncio por 7 dias; propostas cujo
motivo deixou de existir (ex.: já comprou) expiram sozinhas.
"""
from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

from grafo.algoritmos import brl

from . import servicos as s
from .models import RegistroAcao, TarefaAgente

ECONOMIA_MINIMA = 0.08


def _ja_tratada(comerciante, chave):
    limite = timezone.now() - timedelta(days=s.DIAS_SILENCIO_DESCARTE)
    qs = TarefaAgente.objects.filter(comerciante=comerciante, chave=chave)
    return (qs.filter(status__in=TarefaAgente.ABERTAS).exists()
            or qs.filter(status=TarefaAgente.DESCARTADA, decidida_em__gte=limite).exists()
            or qs.filter(status=TarefaAgente.EXECUTADA, decidida_em__gte=limite).exists())


def ciclo(comerciante, forcar=False, hoje=None) -> list[TarefaAgente]:
    """Executa as políticas e devolve as tarefas novas."""
    r = s.regras(comerciante)
    agora = timezone.now()
    if not forcar and r.ultimo_ciclo and agora - r.ultimo_ciclo < s.INTERVALO_CICLO:
        return []
    r.ultimo_ciclo = agora
    r.save(update_fields=["ultimo_ciclo"])
    if not r.agente_ativo and not forcar:
        return []
    hoje = hoje or timezone.localdate()
    novas, vivas = [], set()
    estoque = s.estoque(comerciante, hoje)

    # 1) reposição ---------------------------------------------------------------------------
    for e in estoque:
        p = e["previsao"]
        produto = p["produto"]
        chave = f"reposicao:{produto.pk}"
        if not p["alerta"] and not (e["informado"] and e["dias_restantes"] is not None
                                     and e["dias_restantes"] <= p["prazo_total"] + 2):
            continue
        vivas.add(chave)
        if _ja_tratada(comerciante, chave):
            continue
        dias = e["dias_restantes"] if e["dias_restantes"] is not None else (p["prevista"] - hoje).days
        contexto = [
            s._passo("Contexto", f"Você vende cerca de {str(p['taxa']).replace('.', ',')} un/dia. Estoque atual: "
                     f"~{e['estoque']} un ({e['fonte']}); deve acabar perto de {e['acaba_em']:%d/%m} "
                     f"(confiança {p['confianca']})."),
            s._passo("Plano", f"Comprar {p['quantidade_sugerida']} un (cobre o próximo ciclo de consumo"
                     f"{' + margem de segurança' if p['margem'] else ''}) de quem entregue antes de acabar."),
        ]
        m = s.montar_proposta_compra(comerciante, produto, p["quantidade_sugerida"], prazo_ate_acabar=max(1, dias),
                                     tipo=TarefaAgente.REPOSICAO, chave=chave, contexto=contexto)
        if not m["ok"]:
            t = TarefaAgente.objects.create(
                comerciante=comerciante, tipo=TarefaAgente.REPOSICAO, chave=chave, prioridade=1,
                titulo=f"{produto.nome}: estoque acaba em {max(dias, 0)} dias, mas nenhum fornecedor atende às suas regras",
                resumo="Revise seus limites ou busque manualmente.", passos=s._json(m["passos"]),
                dados=s._json({"alternativas": m["avaliacao"]["rejeitadas"][:4], "produto_id": produto.pk}))
            s.registrar(comerciante, RegistroAcao.AGENTE, "alerta", t.titulo, tarefa=t)
            novas.append(t)
            continue
        it = m["itens"][0]
        titulo = f"Repor {it['quantidade']} {produto.nome.lower()} com {it['fornecedor']}"
        resumo = (f"Seu estoque de {produto.nome.lower()} deve acabar em {max(dias, 0)} dia{'s' if dias != 1 else ''}. "
                  f"{it['fornecedor']} entrega em {it['prazo']} dias por {brl(it['total'])}.")
        novas.append(s.salvar_proposta(comerciante, m, titulo, resumo, prioridade=1))

    # 2) atrasos -----------------------------------------------------------------------------
    for a in s.pedidos_atrasados(comerciante, hoje):
        ped = a["pedido"]
        chave = f"atraso:{ped.pk}"
        vivas.add(chave)
        if _ja_tratada(comerciante, chave):
            continue
        alternativas = []
        for item in ped.itens.all():
            av = s.avaliar_ofertas(comerciante, item.oferta.produto, item.quantidade,
                                   excluir_fornecedor=ped.fornecedor_id)
            alternativas += av["aprovadas"][:2]
        passos = [
            s._passo("Objetivo", "Garantir que a mercadoria chegue."),
            s._passo("Contexto", f"Pedido #{ped.pk} ({a['produtos']}) de {ped.fornecedor.nome_negocio}: previsto para "
                     f"{ped.entrega_prevista:%d/%m}, status “{ped.get_status_display()}”. Atraso de {a['dias_atraso']} "
                     f"dia{'s' if a['dias_atraso'] != 1 else ''}.", ok=False),
            s._passo("Plano", "Falar com o fornecedor primeiro; se não houver solução, há alternativas abaixo."
                     if alternativas else "Falar com o fornecedor; não há alternativa dentro das suas regras."),
            s._passo("Decisão", "O agente não cancela pedidos sozinho. Você decide."),
        ]
        t = TarefaAgente.objects.create(
            comerciante=comerciante, tipo=TarefaAgente.ATRASO, chave=chave, prioridade=2,
            titulo=f"Pedido #{ped.pk} de {ped.fornecedor.nome_negocio} está {a['dias_atraso']} dia{'s' if a['dias_atraso'] != 1 else ''} atrasado",
            resumo=f"{a['produtos']} · previsto para {ped.entrega_prevista:%d/%m}. Contato: {ped.fornecedor.telefone or 'sem telefone'}.",
            passos=s._json(passos),
            dados=s._json({"pedido_id": ped.pk, "telefone": ped.fornecedor.telefone, "alternativas": alternativas}))
        s.registrar(comerciante, RegistroAcao.AGENTE, "alerta_atraso", t.titulo, tarefa=t)
        novas.append(t)

    # 3) economia ----------------------------------------------------------------------------
    for e in estoque:
        p = e["previsao"]
        produto = p["produto"]
        if f"reposicao:{produto.pk}" in vivas:
            continue  # a proposta de reposição já escolhe o melhor
        habitual = p["fornecedor"]
        av = s.avaliar_ofertas(comerciante, produto, p["quantidade_sugerida"])
        atual = next((a for a in av["aprovadas"] + av["rejeitadas"] if a["fornecedor_id"] == habitual.pk), None)
        melhor = av["aprovadas"][0] if av["aprovadas"] else None
        if not atual or not melhor or melhor["fornecedor_id"] == habitual.pk:
            continue
        ganho = (atual["preco"] - melhor["preco"]) / atual["preco"]
        if ganho < ECONOMIA_MINIMA:
            continue
        chave = f"economia:{produto.pk}:{melhor['fornecedor_id']}"
        vivas.add(chave)
        if _ja_tratada(comerciante, chave):
            continue
        q = p["quantidade_sugerida"]
        ctx = [s._passo("Contexto", f"Você costuma comprar {produto.nome.lower()} de {habitual.nome_negocio} a "
                        f"{brl(atual['preco'])}/un. {melhor['fornecedor']} cobra {brl(melhor['preco'])}/un "
                        f"({round(ganho * 100)}% menos) e cumpre as suas regras.")]
        m = s.montar_proposta_compra(comerciante, produto, q, tipo=TarefaAgente.ECONOMIA, chave=chave, contexto=ctx,
                                     fornecedor_id=melhor["fornecedor_id"])
        if m["ok"]:
            titulo = f"Economize {brl((atual['preco'] - melhor['preco']) * q)} em {produto.nome.lower()}"
            resumo = (f"Na próxima compra ({q} un, até {p['pedir_ate']:%d/%m}), {melhor['fornecedor']} sai "
                      f"{round(ganho * 100)}% mais barato que {habitual.nome_negocio}.")
            novas.append(s.salvar_proposta(comerciante, m, titulo, resumo, prioridade=3))

    # expira o que perdeu o motivo ou ficou velho -----------------------------------------------
    velhas = timezone.now() - timedelta(days=s.DIAS_VALIDADE_PROPOSTA)
    for t in TarefaAgente.objects.filter(comerciante=comerciante, status=TarefaAgente.PROPOSTA):
        if (t.tipo != TarefaAgente.CONVERSA and t.chave not in vivas) or t.criada_em < velhas:
            t.status = TarefaAgente.EXPIRADA
            t.decidida_em = timezone.now()
            t.save()
            s.registrar(comerciante, RegistroAcao.SISTEMA, "expirou",
                        f"“{t.titulo}” expirou (o motivo não existe mais).", tarefa=t)
    if novas:
        s.registrar(comerciante, RegistroAcao.AGENTE, "ciclo",
                    f"Verificação automática: {len(novas)} nova{'s' if len(novas) != 1 else ''} sugest"
                    f"{'ões' if len(novas) != 1 else 'ão'}.")
    return novas
