import re

from django import template
from django.utils.html import escape
from django.utils.safestring import mark_safe

register = template.Library()


@register.filter
def texto_agente(txt):
    """Markdown mínimo e seguro: escapa tudo, depois **negrito** e listas com '- ' ou '1. '."""
    linhas, lista, saida = escape(txt or "").splitlines(), None, []
    for ln in linhas:
        ln = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", ln)
        m = re.match(r"^\s*(?:-|\d+\.)\s+(.*)", ln)
        if m:
            if lista is None:
                lista = []
            lista.append(f"<li>{m.group(1)}</li>")
            continue
        if lista is not None:
            saida.append("<ul class='mb-1 ps-3'>" + "".join(lista) + "</ul>")
            lista = None
        if ln.strip():
            saida.append(f"<p class='mb-1'>{ln}</p>")
    if lista is not None:
        saida.append("<ul class='mb-1 ps-3'>" + "".join(lista) + "</ul>")
    return mark_safe("".join(saida))


NOMES = {"consultar_estoque": "estoque", "prever_reposicao": "previsão de reposição",
         "buscar_fornecedores": "fornecedores", "comparar_ofertas": "ofertas", "recomendar_fornecedores":
         "recomendações", "consultar_pedidos": "pedidos", "consultar_regras": "suas regras",
         "salvar_regra": "suas regras (salvou)", "preparar_proposta": "preparou sugestão"}


@register.filter
def nomes_ferramentas(lista):
    vistos = []
    for n in lista or []:
        nome = NOMES.get(n, n.replace("_", " "))
        if nome not in vistos:
            vistos.append(nome)
    return ", ".join(vistos)


@register.filter
def quando(dt):
    from django.utils import timezone
    from django.utils.timesince import timesince
    if dt is None:
        return ""
    if (timezone.now() - dt).total_seconds() < 60:
        return "agora"
    return "há " + timesince(dt).split(",")[0]
