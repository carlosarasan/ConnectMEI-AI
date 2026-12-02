from functools import wraps

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.shortcuts import redirect


def _exige(tipo):
    def deco(view):
        @login_required
        @wraps(view)
        def wrapper(request, *args, **kwargs):
            perfil = getattr(request.user, "perfil", None)
            if perfil is None or perfil.tipo != tipo:
                messages.warning(request, f"Esta área é exclusiva para contas do tipo {tipo}.")
                return redirect("contas:inicio")
            return view(request, *args, **kwargs)
        return wrapper
    return deco


comerciante_required = _exige("comerciante")
fornecedor_required = _exige("fornecedor")
