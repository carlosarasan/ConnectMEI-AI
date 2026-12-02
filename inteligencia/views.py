"""Tela "Desempenho da IA": o que cada modelo aprendeu e quão bem acerta (validação)."""
from django.contrib.admin.views.decorators import staff_member_required
from django.shortcuts import render

from contas.models import Perfil

from . import modelo_escolha as me
from .models import AlternativaEscolha, ConjuntoEscolha
from .perfil import perfil_aprendido
from .recomendacao import ALFA, BETA, PESO_OFERECE, avaliar_hit_at_k
from .reposicao import backtest

NOMES_BASE = {
    "ia": "Modelo de escolha (IA)",
    "economia": "Perfil fixo Economia",
    "regra": "Regra de votos (RF17)",
    "aleatorio": "Sorteio (acaso)",
    "urgencia": "Perfil fixo Urgência",
    "padrao": "Perfil fixo Padrão",
}


@staff_member_required
def desempenho(request):
    modelo = me.ajustar_todos()
    lojas = []
    for p in Perfil.objects.filter(tipo="comerciante").select_related("regiao"):
        info = me.pesos_aprendidos(p)
        lojas.append({"perfil": p, "info": info, "regra": perfil_aprendido(p)["perfil"]})
    loo = me.avaliar_loo()
    acuracias = sorted(((NOMES_BASE[k], v, k == "ia") for k, v in loo.get("acuracia", {}).items()),
                       key=lambda t: -t[1])
    rec = avaliar_hit_at_k()
    rep = backtest()
    nomes_lojas = dict(Perfil.objects.values_list("pk", "nome_negocio"))
    for c in rep["casos"]:
        c["loja"] = nomes_lojas.get(c["loja_id"], "?")
        c["erro_v1"] = abs((c["v1"] - c["real"]).days)
        c["erro_v2"] = abs((c["v2"] - c["real"]).days)
    return render(request, "inteligencia/desempenho.html", {
        "n_conjuntos": ConjuntoEscolha.objects.count(),
        "n_alternativas": AlternativaEscolha.objects.count(),
        "utilidades_globais": [(me.ROTULOS[a], round(float(u), 2)) for a, u in zip(me.ATRIBUTOS, modelo["global"])],
        "pesos_globais": [(me.ROTULOS[a], round(p * 100)) for a, p in zip(me.ATRIBUTOS, me.pesos_para_score(modelo["global"]))],
        "lojas": lojas, "loo": loo, "acuracias": acuracias,
        "rec": rec, "rep": rep,
        "params": {"temperatura": me.TEMPERATURA, "lambda_global": me.LAMBDA_GLOBAL, "lambda_loja": me.LAMBDA_LOJA,
                   "alfa": ALFA, "beta": BETA, "peso_oferece": PESO_OFERECE},
    })
