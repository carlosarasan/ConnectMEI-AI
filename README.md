# ConnectMEI AI · Marketplace Inteligente de Fornecedores

Grafos + Inteligência Artificial · Projeto Final de Teoria dos Grafos (IFNMG – Januária).
Implementação completa do *Plano de Desenvolvimento*: Django 5 + NetworkX + Bootstrap 5 + Leaflet + vis-network + Chart.js.

## Como rodar (Windows)

```powershell
powershell -ExecutionPolicy Bypass -File .\rodar.ps1
```

O script cria o ambiente virtual, instala as dependências, cria o banco, carrega os dados de demonstração e abre o servidor em **http://localhost:8000**.
Para recriar os dados de demonstração (por exemplo, antes da banca): `.\rodar.ps1 --reset`.

Manualmente:

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python manage.py migrate
.\.venv\Scripts\python manage.py seed_demo
.\.venv\Scripts\python manage.py runserver
```

Testes automáticos (seção 13 + modelos de IA + agente): `.\.venv\Scripts\python manage.py test` → 48 testes.

Tudo funciona **sem internet** (bibliotecas JS/CSS ficam em `static/vendor`), exceto o fundo do mapa (OpenStreetMap, com OSM France de reserva). Sem conexão, o mapa mostra cidades e rotas sobre fundo neutro e avisa; a lista de rotas em texto continua abaixo dele.

## Contas de demonstração (senha `demo1234`)

| Usuário | Quem é |
|---|---|
| `ana` | Loja da Ana (Januária): perfil Economia aprendido, alerta de reposição, pedido de boné atrasado, regras do agente (camiseta até R$ 20, entrega até 7 dias, avaliação ≥ 4) |
| `lojab` … `lojaf` | Outras 5 lojas da região |
| `f1` … `f8` | Fornecedores F1 Confecções Norte (Montes Claros), F2 Malharia BH, F3 Têxtil Paulista (SP), F4 Camisaria Januária, F5–F8 |
| `admin` / `admin1234` | Django Admin em `/admin/` e telas técnicas (menu do usuário: *Desempenho da IA* e *Rede de dados*) |

## Onde está cada parte do plano

| Plano | Código |
|---|---|
| Construtor do grafo 4-partido + cache invalidado por sinais | `grafo/construtor.py`, `grafo/signals.py` |
| BFS, Dijkstra, prazo, filtros, score, perfis, explicação | `grafo/algoritmos.py` (funções puras) |
| Tela "Visualizar grafo" (RF23) – só para a equipe (`is_staff`) | `grafo/views.py`, `templates/grafo/visualizar.html` |
| Busca + ranking + troca de perfil instantânea + mapa de rotas (RF05–RF11) | `busca/`, `static/js/busca.js` |
| Carrinho, checkout simulado, pedidos, baixa de estoque, avaliação verificada (RF12–RF16) | `pedidos/servicos.py`, `pedidos/views.py` |
| Perfil aprendido (RF17) | `inteligencia/perfil.py` |
| Previsão de reposição + "comprar de novo" (RF18) | `inteligencia/reposicao.py` |
| Lojas parecidas – Jaccard no bipartido (RF19) | `inteligencia/recomendacao.py` |
| Painel do fornecedor com gráfico (RF20) | `painel/views.py` |
| Agente de compras (modo proativo, conversa, regras, aprovação, auditoria) | `agente/` |
| Contas por tipo, perfil do negócio (RF01–RF02) | `contas/` |
| Ofertas do fornecedor (RF03) e admin (RF04, RF24) | `catalogo/` |
| Dados de demonstração (seção 12) | `seed/management/commands/seed_demo.py` |

## Números conferidos pelos testes (seção 13)

Dijkstra a partir de Januária: Montes Claros 170 km · BH 600 km · SP 1.185 km → 1, 2 e 4 dias ·
F3 excluído por prazo (8 > 7) e F4 por preço (27 > 25) · Padrão: F1 0,534 / F2 0,439 · Economia: F2 0,371 / F1 0,318 ·
Jaccard {F1,F5,F7}×{F1,F5,F8} = 0,5 · Reposição 01/09, 01/10, 31/10 com prazo 3 → pedir até 27/11 ·
4 votos "economia" em 5 → Economia · fluxo carrinho → checkout → estoque baixado → avaliação só após entrega.

## Roteiro da demonstração (seção 17)

1. `f1` → **Minhas ofertas** → cadastrar uma oferta (ex.: Moletom). (`admin` → menu → *Rede de dados* mostra a nova ligação.)
2. `ana` → **Início**: cartão do agente com 2 decisões pendentes e faixa roxa de reposição.
3. **Agente** → *Repor 110 camiseta básica com Malharia BH (F2)* · R$ 1.980 · 5 dias → abrir "Por que estou sugerindo isto?" e
   "Outras opções avaliadas" (F1 e F4 barrados pela regra de R$ 20; F3 chega depois de o estoque acabar) → **Alterar quantidade** →
   **Aprovar pedido** → checkout → confirmar. O histórico registra cada passo.
4. No chat do agente: "Compare fornecedores de 100 camisetas", "Tenho pedido atrasado?", "Nunca pagar mais de R$ 30 em moletom".
5. **Buscar**: Camiseta básica, 100, R$ 25, 7 dias, Januária → Economia (sugerido pela IA), F3 e F4 excluídos com motivo; "ver rota" destaca a rota no mapa.
6. Clicar em **Padrão** → F1 sobe para 1º.
7. **Carrinho → Checkout → pedido criado**.
8. `f1` → **Pedidos recebidos** → Confirmar → Enviado → Entregue; `ana` → **Meus pedidos** → Avaliar.
9. Cartão "Lojas parecidas" (Têxtil Pirapora F8, semelhança 0,5 com a Loja B) e **Painel** do fornecedor.

> Fazer uma compra de camisetas pela Ana recalcula a previsão e o alerta some (comportamento correto). Rode `.\rodar.ps1 --reset` antes de ensaiar de novo (com o servidor parado: o grafo fica em cache na memória do servidor).

## Agente de compras (módulo `agente/`)

Coordena as três IAs abaixo e age em nome do comerciante **até o limite da aprovação**:

| Parte | O que faz | Código |
|---|---|---|
| Modo proativo | Ciclo objetivo → contexto → plano → ferramentas → verificação → proposta. Políticas: reposição (prazo limitado aos dias até o estoque acabar), pedido atrasado, oportunidade de economia (≥ 8%). Sem duplicar; descartes silenciam 7 dias; propostas sem motivo expiram. Roda ao abrir o Início/Agente (máx. a cada 10 min), no botão *Verificar agora* e em `python manage.py agente_ciclo` | `planejador.py` |
| Ferramentas | `consultar_estoque`, `prever_reposicao`, `buscar_fornecedores`, `comparar_ofertas`, `recomendar_fornecedores`, `consultar_pedidos`, `consultar_regras`, `salvar_regra`, `preparar_proposta` (esquema JSON de *function calling*) | `ferramentas.py` |
| Conversa | Com LLM gratuito configurado (Gemini, Groq ou Ollama – ver `.env.exemplo`): laço de *tool calling* de até 6 passos. Sem LLM, ou se ele falhar: intérprete de intenções offline com as mesmas ferramentas | `conversa.py`, `llm.py` |
| Memória | Regras declaradas (preço por produto e geral, prazo, avaliação mínima, distância, valor por pedido, quantidade, fornecedores bloqueados, priorizar próximos) – separadas do que a IA aprende; podem ser ditas no chat | `models.py` (`RegrasAgente`, `RegraProduto`) |
| Segurança | O agente nunca cria pedido nem paga: **Aprovar** coloca no carrinho; o pagamento é confirmado no checkout. Regras e estoque são verificados ao sugerir e de novo ao aprovar. Toda consulta, sugestão e decisão vai para o histórico (somente leitura no Admin) | `servicos.py`, `RegistroAcao` |

## Sobre a IA (módulo `inteligencia/`)

Três modelos treinados com os dados do próprio marketplace, retreinados
automaticamente quando entra uma compra, entrega ou avaliação, e medidos em `/ia/` (tela **Desempenho da IA**).

| Modelo | O que faz | Algoritmo | Como é medido |
|---|---|---|---|
| Modelo de escolha (`modelo_escolha.py`) | Aprende quanto cada loja valoriza preço, prazo, nota e distância → perfil **Personalizado (IA)** na busca | Logit condicional (McFadden), máxima verossimilhança por Newton-Raphson, regularização hierárquica global → loja | Acurácia deixa-um-fora vs perfis fixos, regra RF17 e acaso; log-loss |
| Recomendação (`recomendacao.py`) | "Lojas parecidas com a sua também compram de…" com motivo | PageRank personalizado (random walk with restart) no grafo Comprador–Fornecedor–Produto, com desconto de popularidade | Hit@3 deixa-um-fora vs popularidade e Jaccard |
| Reposição (`reposicao.py`) | Quando o estoque acaba, quando pedir, quanto pedir, com confiança | Taxa de consumo (quantidade ÷ dias) com média móvel exponencial; incerteza pelos resíduos do modelo | Backtest (erro médio em dias) vs intervalo médio |

**Dado de treino:** a cada compra o sistema grava o *conjunto de alternativas* que a loja tinha (o resultado da busca, respeitando
os limites de preço e prazo digitados) e qual foi escolhida (`ConjuntoEscolha` / `AlternativaEscolha`, visíveis no Admin).
As versões do plano (regra de votos RF17, Jaccard, intervalo médio) continuam no código e nos testes como linha de base.

Com os dados de demonstração: modelo de escolha 63% de acerto vs 59% do melhor perfil fixo e 56% da regra de votos;
reposição com erro de 0 dia vs 3 dias. Na recomendação, com só 6 lojas, PageRank (62%) e popularidade (69%) ficam
empatados dentro da margem de 1 caso (~6 pontos) — a tela mostra isso abertamente.

## Produção (opcional)

Defina `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=0`, `DJANGO_ALLOWED_HOSTS` e, para PostgreSQL, `POSTGRES_DB`, `POSTGRES_USER`,
`POSTGRES_PASSWORD`, `POSTGRES_HOST` (instale `psycopg[binary]`). Rode `python manage.py collectstatic`.
