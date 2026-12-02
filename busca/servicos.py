"""Liga o grafo em memória aos algoritmos da busca (RF05–RF11)."""
from grafo import algoritmos as alg
from grafo.construtor import nid, obter_grafo


def montar_opcoes(produto_id: int, regiao_id: int):
    """BFS (candidatos) + Dijkstra (distância) → lista de Opcao com prazo total."""
    G, R = obter_grafo()
    p = nid("produto", produto_id)
    fornecedores = alg.candidatos(G, p)
    dist = alg.distancias(R, nid("regiao", regiao_id))
    opcoes, sem_rota = [], []
    for f in fornecedores:
        fd = G.nodes[f]
        aresta = G.edges[f, p]
        km = dist.get(fd["regiao"])
        nome = f"{fd['label']} ({fd['codigo']})" if fd.get("codigo") else fd["label"]
        if km is None:
            sem_rota.append(nome)
            continue
        opcoes.append(alg.Opcao(
            fornecedor=fd["pk"], nome=nome, preco=aresta["preco"], dist=km,
            prazo_producao=aresta["prazo_producao"], estoque=aresta["estoque"],
            pedido_minimo=aresta["pedido_minimo"], nota=fd["nota"], novo=fd["novo"],
            oferta_id=aresta["oferta_id"], regiao=G.nodes[fd["regiao"]]["label"],
        ))
    return opcoes, sem_rota


def executar_busca(produto_id, quantidade, preco_max, prazo_max, regiao_id, pesos_ia=None):
    opcoes, sem_rota = montar_opcoes(produto_id, regiao_id)
    pedido = alg.Pedido(quantidade=quantidade, preco_max=float(preco_max), prazo_max=prazo_max)
    res = alg.buscar(opcoes, pedido, pesos_ia)
    res["sem_rota"] = sem_rota
    res["total_candidatos"] = len(opcoes) + len(sem_rota)
    res["n_nao_atendem"] = len(res["excluidas"]) + len(sem_rota)
    return res


def rotas(regiao_id, regioes_destino):
    """Caminhos de Dijkstra (lista de [lat, lng]) para o mapa de rotas (RF11)."""
    G, R = obter_grafo()
    origem = nid("regiao", regiao_id)
    paths = alg.caminhos(R, origem)
    saida = {}
    for destino in regioes_destino:
        caminho = paths.get(destino)
        if caminho:
            saida[destino] = [[R.nodes[n]["lat"], R.nodes[n]["lng"], R.nodes[n]["label"]] for n in caminho]
    return saida


def snapshot_escolha(oferta, regiao_id, quantidade, preco_max=None, prazo_max=None):
    """Fotografa o conjunto de alternativas que o comerciante tinha no momento da escolha.

    Alternativas = fornecedores do mesmo produto (BFS) que atendem à quantidade e, se a compra
    veio da busca, aos limites de preço/prazo que ele digitou. A oferta escolhida sempre entra.
    Esse conjunto é o dado de treino do modelo de escolha (logit condicional) e define
    era_mais_barato / era_mais_rapido (RF17).
    """
    opcoes, _ = montar_opcoes(oferta.produto_id, regiao_id)
    escolhida = next((o for o in opcoes if o.oferta_id == oferta.pk), None)
    if escolhida is None:
        return None

    def cabe(o):
        ok = o.estoque >= quantidade and quantidade >= o.pedido_minimo
        if preco_max is not None:
            ok = ok and o.preco <= float(preco_max)
        if prazo_max is not None:
            ok = ok and o.prazo_total <= int(prazo_max)
        return ok

    alternativas = [o for o in opcoes if o is escolhida or cabe(o)]
    pmax = float(preco_max) if preco_max is not None else max(o.preco for o in alternativas)
    tmax = int(prazo_max) if prazo_max is not None else max(1, max(o.prazo_total for o in alternativas))
    return {
        "escolhida": escolhida,
        "alternativas": alternativas,
        "preco_max": pmax,
        "prazo_max": tmax,
        "mais_barato": all(escolhida.preco <= o.preco for o in alternativas),
        "mais_rapido": all(escolhida.prazo_total <= o.prazo_total for o in alternativas),
    }


def flags_escolha(oferta, regiao_id, quantidade, preco_max=None, prazo_max=None):
    """(era_mais_barato, era_mais_rapido, prazo_total, km) da oferta escolhida."""
    s = snapshot_escolha(oferta, regiao_id, quantidade, preco_max, prazo_max)
    if s is None:
        return False, False, 0, 0
    e = s["escolhida"]
    return s["mais_barato"], s["mais_rapido"], e.prazo_total, int(e.dist)
