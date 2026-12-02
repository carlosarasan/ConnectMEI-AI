from django import template

from grafo.algoritmos import brl as _brl

register = template.Library()


@register.filter
def brl(v):
    try:
        return _brl(float(v))
    except (TypeError, ValueError):
        return v


@register.filter
def pct(v):
    """Largura da barra de score (0–100%)."""
    try:
        return max(0, min(100, round(float(v) * 100)))
    except (TypeError, ValueError):
        return 0


@register.filter
def decimal_br(v, casas=3):
    try:
        return f"{float(v):.{int(casas)}f}".replace(".", ",")
    except (TypeError, ValueError):
        return v


@register.filter
def estrelas(nota):
    try:
        n = round(float(nota))
    except (TypeError, ValueError):
        return ""
    return "★" * n + "☆" * (5 - n)


@register.filter
def get(d, k):
    try:
        return d.get(k)
    except AttributeError:
        return None


@register.filter
def mul(a, b):
    try:
        return float(a) * float(b)
    except (TypeError, ValueError):
        return 0
