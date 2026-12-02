import time

from django.shortcuts import render

from contas.decorators import comerciante_required
from grafo import algoritmos as alg
from grafo.construtor import nid, obter_grafo
from inteligencia.modelo_escolha import pesos_aprendidos
from inteligencia.perfil import perfil_aprendido
from inteligencia.recomendacao import recomendar
from inteligencia.reposicao import alertas

from .forms import BuscaForm
from .servicos import executar_busca, rotas


@comerciante_required
def buscar(request):
    perfil_loja = request.user.perfil
    ia = perfil_aprendido(perfil_loja)
    modelo = pesos_aprendidos(perfil_loja)
    params = request.GET.copy()
    if "regiao" not in params:
        params["regiao"] = perfil_loja.regiao_id
    form = BuscaForm(params if "produto" in request.GET else None, initial={"regiao": perfil_loja.regiao_id})

    contexto = {
        "form": form, "ia": ia, "modelo": modelo, "perfis": alg.NOMES_PERFIS,
        "alertas": alertas(perfil_loja), "recomendacoes": recomendar(perfil_loja)[:3],
    }
    perfil_ativo = request.GET.get("perfil") if request.GET.get("perfil") in alg.NOMES_PERFIS else ia["perfil"]
    contexto["perfil_ativo"] = perfil_ativo

    if form.is_bound and form.is_valid():
        d = form.cleaned_data
        t0 = time.perf_counter()
        res = executar_busca(d["produto"].pk, d["quantidade"], d["preco_max"], d["prazo_max"], d["regiao"].pk,
                             pesos_ia=modelo["pesos"])
        res["tempo_ms"] = round((time.perf_counter() - t0) * 1000, 1)

        G, R = obter_grafo()
        destinos = set()
        dados_mapa = {"origem": None, "fornecedores": []}
        origem = R.nodes.get(nid("regiao", d["regiao"].pk))
        if origem:
            dados_mapa["origem"] = {"lat": origem["lat"], "lng": origem["lng"], "nome": origem["label"]}
        todos = res["aprovadas"] + res["excluidas"]
        regiao_de = {}
        for o in todos:
            fn = G.nodes[nid("fornecedor", o.fornecedor)]
            regiao_de[o.fornecedor] = fn["regiao"]
            destinos.add(fn["regiao"])
        caminhos = rotas(d["regiao"].pk, destinos)
        for o in todos:
            r = regiao_de[o.fornecedor]
            dados_mapa["fornecedores"].append({
                "id": o.fornecedor, "nome": o.nome, "km": int(o.dist), "aprovado": not o.motivos,
                "rota": caminhos.get(r, []),
            })
        contexto.update(res=res, dados_mapa=dados_mapa, pedido=d)
        request.session["ultima_busca"] = {"perfil": perfil_ativo, "quantidade": d["quantidade"]}
    return render(request, "busca/buscar.html", contexto)
