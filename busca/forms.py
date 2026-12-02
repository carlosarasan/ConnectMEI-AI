from django import forms

from catalogo.models import Produto, Regiao


class BuscaForm(forms.Form):
    produto = forms.ModelChoiceField(label="Produto", queryset=Produto.objects.all(), empty_label="Selecione o produto",
                                     widget=forms.Select(attrs={"class": "form-select"}))
    quantidade = forms.IntegerField(label="Quantidade", min_value=1, initial=100,
                                    widget=forms.NumberInput(attrs={"class": "form-control"}))
    preco_max = forms.DecimalField(label="Preço máximo por unidade (R$)", min_value=0.01, decimal_places=2, initial=25,
                                   widget=forms.NumberInput(attrs={"class": "form-control", "step": "0.01"}))
    prazo_max = forms.IntegerField(label="Prazo máximo de entrega (dias)", min_value=1, initial=7,
                                   widget=forms.NumberInput(attrs={"class": "form-control"}))
    regiao = forms.ModelChoiceField(label="Entregar em", queryset=Regiao.objects.all(),
                                    widget=forms.Select(attrs={"class": "form-select"}))
