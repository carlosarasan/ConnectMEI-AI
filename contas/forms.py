from django import forms
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm
from django.contrib.auth.models import User

from catalogo.models import Regiao

from .models import Perfil


class EntrarForm(AuthenticationForm):
    username = forms.CharField(label="Usuário", widget=forms.TextInput(attrs={"autofocus": True, "class": "form-control"}))
    password = forms.CharField(label="Senha", strip=False, widget=forms.PasswordInput(attrs={"class": "form-control"}))


class CadastroForm(UserCreationForm):
    tipo = forms.ChoiceField(label="Eu sou", choices=Perfil.TIPOS, widget=forms.RadioSelect)
    nome_negocio = forms.CharField(label="Nome do negócio", max_length=120)
    regiao = forms.ModelChoiceField(label="Cidade", queryset=Regiao.objects.all(), empty_label="Selecione a cidade")
    telefone = forms.CharField(label="Telefone / WhatsApp", max_length=30, required=False)
    email = forms.EmailField(label="E-mail", required=False)

    class Meta(UserCreationForm.Meta):
        model = User
        fields = ("username", "email")
        labels = {"username": "Usuário"}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["password1"].label = "Senha"
        self.fields["password2"].label = "Confirme a senha"
        for name, f in self.fields.items():
            if name != "tipo":
                f.widget.attrs.setdefault("class", "form-select" if isinstance(f.widget, forms.Select) else "form-control")
            f.help_text = ""

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data.get("email", "")
        if commit:
            user.save()
            Perfil.objects.create(
                usuario=user, tipo=self.cleaned_data["tipo"], nome_negocio=self.cleaned_data["nome_negocio"],
                regiao=self.cleaned_data["regiao"], telefone=self.cleaned_data.get("telefone", ""),
            )
        return user


class PerfilForm(forms.ModelForm):
    class Meta:
        model = Perfil
        fields = ("nome_negocio", "regiao", "telefone")
        widgets = {
            "nome_negocio": forms.TextInput(attrs={"class": "form-control"}),
            "regiao": forms.Select(attrs={"class": "form-select"}),
            "telefone": forms.TextInput(attrs={"class": "form-control"}),
        }
