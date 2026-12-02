from django import forms

from .models import Avaliacao

PAGAMENTOS = [
    ("pix_simulado", "Pix (simulado)"),
    ("boleto_simulado", "Boleto (simulado)"),
    ("cartao_simulado", "Cartão (simulado – nenhum dado é pedido)"),
]


class CheckoutForm(forms.Form):
    endereco_entrega = forms.CharField(label="Endereço de entrega", max_length=200,
                                       widget=forms.TextInput(attrs={"class": "form-control"}))
    pagamento = forms.ChoiceField(label="Pagamento", choices=PAGAMENTOS, initial="pix_simulado",
                                  widget=forms.RadioSelect)


class AvaliacaoForm(forms.ModelForm):
    nota = forms.TypedChoiceField(label="Nota", coerce=int, choices=[(i, f"{i} ★") for i in range(5, 0, -1)],
                                  widget=forms.RadioSelect)

    class Meta:
        model = Avaliacao
        fields = ("nota", "comentario")
        widgets = {"comentario": forms.Textarea(attrs={"class": "form-control", "rows": 3,
                                                       "placeholder": "Como foi a experiência com este fornecedor?"})}
