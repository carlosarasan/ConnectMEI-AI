from django.contrib import messages
from django.contrib.auth import login
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import LoginView
from django.shortcuts import redirect, render

from .forms import CadastroForm, EntrarForm, PerfilForm


def home(request):
    from catalogo.models import Oferta, Produto, Regiao
    from contas.models import Perfil
    from pedidos.models import Pedido
    stats = {
        "fornecedores": Perfil.objects.filter(tipo="fornecedor").count(),
        "lojas": Perfil.objects.filter(tipo="comerciante").count(),
        "produtos": Produto.objects.count(),
        "regioes": Regiao.objects.count(),
        "ofertas": Oferta.objects.filter(ativa=True).count(),
        "pedidos": Pedido.objects.count(),
    }
    return render(request, "home.html", {"stats": stats})


class EntrarView(LoginView):
    template_name = "contas/entrar.html"
    authentication_form = EntrarForm
    redirect_authenticated_user = True


def cadastro(request):
    if request.user.is_authenticated:
        return redirect("contas:inicio")
    form = CadastroForm(request.POST or None, initial={"tipo": request.GET.get("tipo", "comerciante")})
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, f"Bem-vindo(a), {user.perfil.nome_negocio}! Sua conta foi criada.")
        return redirect("contas:inicio")
    return render(request, "contas/cadastro.html", {"form": form})


@login_required
def inicio(request):
    perfil = getattr(request.user, "perfil", None)
    if perfil is None:
        if request.user.is_staff:
            return redirect("admin:index")
        messages.info(request, "Complete o cadastro do seu negócio.")
        return redirect("home")
    if perfil.is_fornecedor:
        return redirect("painel:fornecedor")
    return redirect("painel:loja")


@login_required
def meu_perfil(request):
    perfil = getattr(request.user, "perfil", None)
    if perfil is None:
        return redirect("admin:index")
    form = PerfilForm(request.POST or None, instance=perfil)
    if request.method == "POST" and form.is_valid():
        form.save()
        messages.success(request, "Perfil atualizado.")
        return redirect("contas:perfil")
    return render(request, "contas/perfil.html", {"form": form, "perfil": perfil})
