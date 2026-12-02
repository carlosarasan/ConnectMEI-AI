from django import forms

from .models import Oferta


class OfertaForm(forms.ModelForm):
    class Meta:
        model = Oferta
        fields = ("produto", "preco", "estoque", "prazo_producao_dias", "pedido_minimo", "ativa")
        widgets = {
            "produto": forms.Select(attrs={"class": "form-select"}),
            "preco": forms.NumberInput(attrs={"class": "form-control", "step": "0.01", "min": "0.01"}),
            "estoque": forms.NumberInput(attrs={"class": "form-control", "min": "0"}),
            "prazo_producao_dias": forms.NumberInput(attrs={"class": "form-control", "min": "0"}),
            "pedido_minimo": forms.NumberInput(attrs={"class": "form-control", "min": "1"}),
            "ativa": forms.CheckboxInput(attrs={"class": "form-check-input"}),
        }

    def __init__(self, *args, fornecedor=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fornecedor = fornecedor

    def clean_produto(self):
        produto = self.cleaned_data["produto"]
        qs = Oferta.objects.filter(fornecedor=self.fornecedor, produto=produto)
        if self.instance.pk:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise forms.ValidationError("Você já tem uma oferta deste produto. Edite a oferta existente.")
        return produto
