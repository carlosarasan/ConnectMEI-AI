// Troca de prioridade instantânea (reaproveita os resultados) + mapa de entrega com fallback offline
(function () {
  const chips = document.querySelectorAll(".chip[data-perfil]");
  const paineis = document.querySelectorAll(".painel-ranking");
  chips.forEach((chip) => {
    chip.addEventListener("click", () => {
      const p = chip.dataset.perfil;
      chips.forEach((c) => {
        const ativo = c.dataset.perfil === p;
        c.classList.toggle("ativo", ativo);
        c.setAttribute("aria-pressed", ativo ? "true" : "false");
      });
      paineis.forEach((pn) => (pn.hidden = pn.dataset.perfil !== p));
      document.querySelectorAll(".painel-modelo").forEach((el) => (el.hidden = p !== "ia"));
      document.querySelectorAll(".campo-perfil").forEach((i) => (i.value = p));
      const url = new URL(window.location);
      url.searchParams.set("perfil", p);
      window.history.replaceState({}, "", url);
    });
  });

  // ---------------------------------------------------------------- busca: indicador de carregamento
  const formBusca = document.getElementById("form-busca");
  formBusca?.addEventListener("submit", () => {
    const b = document.getElementById("btn-buscar");
    if (!b) return;
    b.disabled = true;
    b.querySelector(".spinner-border")?.classList.remove("d-none");
  });

  // ---------------------------------------------------------------- mapa de entrega
  const el = document.getElementById("dados-mapa");
  const caixa = document.getElementById("mapa");
  const aviso = document.getElementById("aviso-mapa");
  const lista = document.getElementById("lista-rotas");
  if (!el || !caixa) return;
  const dados = JSON.parse(el.textContent);
  const avisar = (txt) => { if (aviso) { aviso.textContent = txt; aviso.classList.remove("d-none"); } };

  // a lista em texto vem primeiro: funciona mesmo sem mapa (acessibilidade e modo offline)
  const itens = {};
  dados.fornecedores.forEach((f) => {
    if (!lista) return;
    const li = document.createElement("li");
    li.className = "py-1";
    li.dataset.fornecedor = f.id;
    const marca = f.aprovado ? "<span class='text-success' aria-hidden='true'>●</span> " : "<span class='excluido' aria-hidden='true'>●</span> ";
    const nome = f.nome.replace(/</g, "&lt;");
    const caminho = f.rota.length ? f.rota.map((p) => p[2]).join(" → ") : "sem rota";
    li.innerHTML = marca + "<b>" + nome + "</b>: " + caminho + " (" + f.km + " km)" + (f.aprovado ? "" : " <span class='visually-hidden'>não atende</span>");
    lista.appendChild(li);
    itens[f.id] = li;
  });

  if (typeof L === "undefined" || !dados.origem) {
    caixa.classList.add("d-none");
    avisar("Mapa indisponível neste navegador; as rotas estão listadas abaixo.");
    return;
  }

  const mapa = L.map(caixa, { scrollWheelZoom: false, zoomSnap: 0.5 });
  // Provedores gratuitos de mapa de fundo: se o primeiro falhar (bloqueio, rede), tenta o próximo;
  // sem nenhum, o mapa continua com cidades e rotas sobre fundo neutro.
  // (sem provedores que exigem chave: eles devolvem uma imagem "API key required" que não conta como erro)
  const provedores = [
    ["https://tile.openstreetmap.org/{z}/{x}/{y}.png", "&copy; OpenStreetMap", ""],
    ["https://{s}.tile.openstreetmap.fr/hot/{z}/{x}/{y}.png", "&copy; OpenStreetMap France", "abc"],
  ];
  let indice = 0, camada = null;
  function usarProvedor(i) {
    if (camada) mapa.removeLayer(camada);
    if (i >= provedores.length) {
      caixa.classList.add("mapa-offline");
      avisar("Sem conexão com o mapa de fundo: mostrando só cidades e rotas.");
      return;
    }
    let erros = 0, carregou = false;
    camada = L.tileLayer(provedores[i][0], { maxZoom: 18, attribution: provedores[i][1], subdomains: provedores[i][2] || "abc" });
    camada.on("tileload", () => { carregou = true; });
    camada.on("tileerror", () => {
      erros += 1;
      if (!carregou && erros >= 3) usarProvedor(++indice);
    });
    camada.addTo(mapa);
    setTimeout(() => { if (!carregou && indice === i) usarProvedor(++indice); }, 6000);
  }
  usarProvedor(0);

  const cor = (f) => (f.aprovado ? "#2E6DA4" : "#B03A48");
  const pontos = [[dados.origem.lat, dados.origem.lng]];
  const cidades = {};
  L.circleMarker([dados.origem.lat, dados.origem.lng], { radius: 9, color: "#fff", weight: 2, fillColor: "#1F3A5F", fillOpacity: 1 })
    .addTo(mapa).bindTooltip("Sua loja: " + dados.origem.nome, { permanent: true, direction: "top", offset: [0, -8] });
  cidades[dados.origem.nome] = true;

  const camadas = {};
  dados.fornecedores.forEach((f) => {
    if (!f.rota.length) return;
    const latlngs = f.rota.map((p) => [p[0], p[1]]);
    latlngs.forEach((p) => pontos.push(p));
    f.rota.forEach((p) => {
      if (!cidades[p[2]]) {
        cidades[p[2]] = true;
        L.circleMarker([p[0], p[1]], { radius: 3, color: "#5d7290", fillOpacity: 1 }).addTo(mapa)
          .bindTooltip(p[2], { permanent: true, direction: "right", className: "rotulo-cidade", offset: [4, 0] });
      }
    });
    const linha = latlngs.length > 1
      ? L.polyline(latlngs, { color: cor(f), weight: f.aprovado ? 4 : 2, opacity: f.aprovado ? 0.85 : 0.55, dashArray: f.aprovado ? null : "6 6" }).addTo(mapa)
      : null;
    const fim = latlngs[latlngs.length - 1];
    const ponto = L.circleMarker(fim, { radius: 7, color: "#fff", weight: 2, fillColor: f.aprovado ? "#3A8F5C" : "#B03A48", fillOpacity: 1 })
      .addTo(mapa).bindPopup("<b>" + f.nome.replace(/</g, "&lt;") + "</b><br>" + f.km + " km até " + dados.origem.nome + (f.aprovado ? "" : "<br><span style='color:#B03A48'>não atende ao pedido</span>"));
    camadas[f.id] = { linha, ponto, latlngs, f };
  });
  mapa.fitBounds(pontos, { padding: [30, 30] });
  // o card pode mudar de largura depois de montado (layout responsivo)
  setTimeout(() => mapa.invalidateSize(), 200);
  window.addEventListener("resize", () => mapa.invalidateSize());

  function destacar(id) {
    Object.values(camadas).forEach((c) => c.linha && c.linha.setStyle({ weight: c.f.aprovado ? 4 : 2, opacity: c.f.aprovado ? 0.35 : 0.3 }));
    Object.values(itens).forEach((li) => li.classList.remove("fw-semibold", "bg-light"));
    const c = camadas[id];
    if (!c) return;
    if (c.linha) { c.linha.setStyle({ weight: 6, opacity: 1 }); c.linha.bringToFront(); }
    mapa.fitBounds(L.latLngBounds(c.latlngs.concat([[dados.origem.lat, dados.origem.lng]])), { padding: [40, 40], maxZoom: 9 });
    c.ponto.openPopup();
    itens[id]?.classList.add("fw-semibold", "bg-light");
  }
  document.querySelectorAll(".ver-rota").forEach((a) => a.addEventListener("click", (ev) => {
    ev.preventDefault();
    document.getElementById("card-mapa").scrollIntoView({ behavior: "smooth", block: "center" });
    destacar(parseInt(a.dataset.fornecedor, 10));
  }));
  Object.entries(itens).forEach(([id, li]) => {
    li.style.cursor = "pointer";
    li.addEventListener("click", () => destacar(parseInt(id, 10)));
  });
})();
