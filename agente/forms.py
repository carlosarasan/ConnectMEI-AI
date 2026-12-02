from django import forms

from catalogo.models import Produto
from contas.models import Perfil

from .models import RegrasAgente


class RegrasForm(forms.ModelForm):
    class Meta:
        model = RegrasAgente
        fields = ["agente_ativo", "prazo_max_dias", "nota_minima", "preco_max_unitario", "orcamento_max_pedido",
                  "quantidade_max_pedido", "distancia_max_km", "priorizar_regiao", "fornecedores_bloqueados"]
        widgets = {"fornecedores_bloqueados": forms.CheckboxSelectMultiple}
        help_texts = {"prazo_max_dias": "Deixe em branco para não limitar.",
                      "nota_minima": "De 0 a 5. Fornecedores novos (sem avaliações) ficam de fora.",
                      "orcamento_max_pedido": "O agente não sugere pedidos acima deste valor."}

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.fields["fornecedores_bloqueados"].queryset = Perfil.objects.filter(tipo=Perfil.FORNECEDOR).order_by("codigo")
        self.fields["fornecedores_bloqueados"].label_from_instance = lambda p: f"{p.nome_negocio} ({p.codigo})"
        for nome, f in self.fields.items():
            if isinstance(f.widget, (forms.NumberInput, forms.TextInput)):
                f.widget.attrs.update({"class": "form-control form-control-sm", "min": 0})
            elif isinstance(f.widget, forms.CheckboxInput):
                f.widget.attrs.update({"class": "form-check-input"})

    def clean_nota_minima(self):
        v = self.cleaned_data.get("nota_minima")
        if v is not None and not 0 <= v <= 5:
            raise forms.ValidationError("Use um valor entre 0 e 5.")
        return v


class RegraProdutoForm(forms.Form):
    produto = forms.ModelChoiceField(Produto.objects.all(), widget=forms.Select(attrs={"class": "form-select form-select-sm"}))
    preco_max = forms.DecimalField(label="Até R$ por unidade", min_value=0.01, max_digits=10, decimal_places=2,
                                   widget=forms.NumberInput(attrs={"class": "form-control form-control-sm", "step": "0.01"}))


class EstoqueForm(forms.Form):
    produto = forms.ModelChoiceField(Produto.objects.all(), widget=forms.Select(attrs={"class": "form-select form-select-sm"}))
    quantidade = forms.IntegerField(label="Quantidade em estoque hoje", min_value=0,
                                    widget=forms.NumberInput(attrs={"class": "form-control form-control-sm"}))
