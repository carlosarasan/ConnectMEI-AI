// Agente de compras: chat sem recarregar, sugestões clicáveis, edição de quantidade com total ao vivo.
(function () {
  const brl = (v) => v.toLocaleString("pt-BR", { style: "currency", currency: "BRL" });

  // ---------------------------------------------------------------- chat
  const form = document.getElementById("form-chat");
  const campo = document.getElementById("campo-chat");
  const lista = document.getElementById("chat-lista");
  const botao = document.getElementById("btn-enviar");
  const rolar = () => { if (lista) lista.scrollTop = lista.scrollHeight; };
  rolar();

  function bolha(classe, html) {
    const d = document.createElement("div");
    d.className = "msg " + classe;
    d.innerHTML = "<div class='balao'>" + html + "</div>";
    lista.appendChild(d);
    rolar();
    return d;
  }
  const esc = (t) => t.replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));

  async function enviar(texto) {
    texto = (texto || "").trim();
    if (!texto || botao.disabled) return;
    document.getElementById("chat-boas-vindas")?.remove();
    const minha = bolha("msg-usuario", esc(texto));
    const pensando = bolha("msg-agente pensando", "<span class='spinner-grow spinner-grow-sm' aria-hidden='true'></span> Consultando seus dados…");
    botao.disabled = true;
    botao.querySelector(".spinner-border").classList.remove("d-none");
    campo.value = "";
    try {
      const r = await fetch(form.action, {
        method: "POST",
        headers: { "X-Requested-With": "fetch", "X-CSRFToken": form.querySelector("[name=csrfmiddlewaretoken]").value },
        body: new URLSearchParams({ texto }),
      });
      if (!r.ok) throw new Error(r.status);
      const dados = await r.json();
      minha.remove();
      pensando.remove();
      lista.insertAdjacentHTML("beforeend", dados.html);
      rolar();
      if (dados.tarefa) {
        // uma sugestão nova foi criada: recarrega para mostrá-la no topo, pronta para aprovar
        window.location.hash = "tarefa-" + dados.tarefa;
        window.location.reload();
      }
    } catch (e) {
      pensando.remove();
      bolha("msg-agente erro", "Não consegui responder agora. Verifique a conexão e tente de novo.");
      campo.value = texto;
    } finally {
      botao.disabled = false;
      botao.querySelector(".spinner-border").classList.add("d-none");
      campo.focus();
    }
  }

  if (form) {
    form.addEventListener("submit", (ev) => { ev.preventDefault(); enviar(campo.value); });
    campo.addEventListener("keydown", (ev) => {
      if (ev.key === "Enter" && !ev.shiftKey) { ev.preventDefault(); enviar(campo.value); }
    });
    document.addEventListener("click", (ev) => {
      const b = ev.target.closest(".acao-chat");
      if (b) { enviar(b.dataset.mensagem); }
    });
  }

  // ---------------------------------------------------------------- sugestões: quantidade e total
  document.querySelectorAll(".form-aprovar").forEach((f) => {
    const campos = f.querySelectorAll(".campo-qtd");
    const erro = f.querySelector(".erro-qtd");
    const recalcular = () => {
      let total = 0;
      const problemas = [];
      campos.forEach((c) => {
        const q = parseInt(c.value || "0", 10);
        const preco = parseFloat(c.dataset.preco);
        const linha = c.closest("tr");
        linha.querySelector("[data-total-item]").textContent = brl(q * preco);
        total += q * preco;
        const min = parseInt(c.min, 10), max = parseInt(c.max, 10);
        const ruim = !(q >= min && q <= max);
        c.classList.toggle("is-invalid", ruim);
        c.setAttribute("aria-invalid", ruim ? "true" : "false");
        if (ruim) problemas.push(q < min ? `A quantidade mínima é ${min}.` : `O fornecedor tem só ${max} unidades.`);
      });
      f.querySelector("[data-total-tarefa]").textContent = brl(total);
      erro.textContent = problemas.join(" ");
      erro.classList.toggle("d-none", !problemas.length);
      return !problemas.length;
    };
    campos.forEach((c) => c.addEventListener("input", recalcular));
    f.querySelector(".btn-alterar")?.addEventListener("click", () => {
      campos.forEach((c) => c.removeAttribute("readonly"));
      campos[0].focus();
      campos[0].select();
    });
    f.addEventListener("submit", (ev) => {
      if (!recalcular()) { ev.preventDefault(); campos[0].focus(); return; }
      const b = f.querySelector("button.btn-success");
      b.disabled = true;
      b.innerHTML = "<span class='spinner-border spinner-border-sm' aria-hidden='true'></span> Aprovando…";
    });
  });

  // ---------------------------------------------------------------- botões com carregamento
  document.querySelectorAll(".form-carregando").forEach((f) =>
    f.addEventListener("submit", () => {
      const b = f.querySelector("button");
      b.disabled = true;
      b.querySelector(".spinner-border")?.classList.remove("d-none");
    }));

  // destaca a sugestão aberta pelo link "Ver sugestão"
  const alvo = window.location.hash && document.querySelector(window.location.hash);
  if (alvo && alvo.classList.contains("tarefa")) {
    alvo.classList.add("destaque");
    alvo.scrollIntoView({ behavior: "smooth", block: "start" });
  }
})();
