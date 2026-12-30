from django import forms
from django.core.exceptions import ValidationError
from django.forms import inlineformset_factory
from django.utils import timezone

from .models import (
    Category, Invoice, InvoiceItem, Product, ProductAttribute, Transfer,
    TransferItem, Warehouse,
)

INPUT = {"class": "input"}
SELECT = {"class": "input"}
TEXTAREA = {"class": "input", "rows": 3}


class CategoryForm(forms.ModelForm):
    class Meta:
        model = Category
        fields = ["name", "description"]
        widgets = {"name": forms.TextInput(INPUT), "description": forms.Textarea(TEXTAREA)}


class WarehouseForm(forms.ModelForm):
    class Meta:
        model = Warehouse
        fields = ["name", "code", "address", "manager", "is_active"]
        widgets = {
            "name": forms.TextInput(INPUT), "code": forms.TextInput(INPUT),
            "address": forms.Textarea(TEXTAREA), "manager": forms.TextInput(INPUT),
        }


class ProductForm(forms.ModelForm):
    class Meta:
        model = Product
        fields = ["name", "sku", "category", "unit", "purchase_price",
                  "sale_price", "min_stock", "description", "is_active"]
        widgets = {
            "name": forms.TextInput(INPUT), "sku": forms.TextInput(INPUT),
            "category": forms.Select(SELECT), "unit": forms.TextInput(INPUT),
            "purchase_price": forms.NumberInput({**INPUT, "min": 0, "step": 1}),
            "sale_price": forms.NumberInput({**INPUT, "min": 0, "step": 1}),
            "min_stock": forms.NumberInput({**INPUT, "min": 0}),
            "description": forms.Textarea(TEXTAREA),
        }


class ProductAttributeForm(forms.ModelForm):
    class Meta:
        model = ProductAttribute
        fields = ["name", "value"]
        widgets = {
            "name": forms.TextInput({**INPUT, "placeholder": "مثلاً رنگ، گارانتی، ابعاد"}),
            "value": forms.TextInput({**INPUT, "placeholder": "مثلاً مشکی، ۱۲ ماه"}),
        }


ProductAttributeFormSet = inlineformset_factory(
    Product, ProductAttribute, form=ProductAttributeForm, extra=3,
    can_delete=True,
)


class TransferForm(forms.ModelForm):
    class Meta:
        model = Transfer
        fields = ["source", "destination", "date", "note"]
        widgets = {
            "source": forms.Select(SELECT), "destination": forms.Select(SELECT),
            "date": forms.DateInput({**INPUT, "type": "date"}, format="%Y-%m-%d"),
            "note": forms.Textarea(TEXTAREA),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        active = Warehouse.objects.filter(is_active=True)
        self.fields["source"].queryset = active
        self.fields["destination"].queryset = active
        if not self.instance.pk:
            self.fields["date"].initial = timezone.localdate()

    def clean(self):
        cleaned = super().clean()
        source, destination = cleaned.get("source"), cleaned.get("destination")
        if source and destination and source.pk == destination.pk:
            raise ValidationError("انبار مبدأ و مقصد نمی‌توانند یکسان باشند.")
        return cleaned


class TransferItemForm(forms.ModelForm):
    class Meta:
        model = TransferItem
        fields = ["product", "quantity"]
        widgets = {
            "product": forms.Select({**SELECT, "class": "input product-select"}),
            "quantity": forms.NumberInput({**INPUT, "min": 1, "class": "input qty-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["product"].queryset = Product.objects.filter(is_active=True)


TransferItemFormSet = inlineformset_factory(
    Transfer, TransferItem, form=TransferItemForm, extra=3, can_delete=True,
    min_num=1, validate_min=True,
)


class InvoiceForm(forms.ModelForm):
    class Meta:
        model = Invoice
        fields = ["party_name", "party_phone", "party_address", "warehouse",
                  "date", "discount_percent", "tax_percent", "note"]
        widgets = {
            "party_name": forms.TextInput(INPUT),
            "party_phone": forms.TextInput(INPUT),
            "party_address": forms.Textarea(TEXTAREA),
            "warehouse": forms.Select(SELECT),
            "date": forms.DateInput({**INPUT, "type": "date"}, format="%Y-%m-%d"),
            "discount_percent": forms.NumberInput({**INPUT, "min": 0, "max": 100, "step": "0.01"}),
            "tax_percent": forms.NumberInput({**INPUT, "min": 0, "max": 100, "step": "0.01"}),
            "note": forms.Textarea(TEXTAREA),
        }

    def __init__(self, *args, invoice_type=Invoice.Type.SALE, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["warehouse"].queryset = Warehouse.objects.filter(is_active=True)
        party = "مشتری" if invoice_type == Invoice.Type.SALE else "تأمین‌کننده"
        self.fields["party_name"].label = f"نام {party}"
        if not self.instance.pk:
            self.fields["date"].initial = timezone.localdate()


class InvoiceItemForm(forms.ModelForm):
    class Meta:
        model = InvoiceItem
        fields = ["product", "quantity", "unit_price"]
        widgets = {
            "product": forms.Select({**SELECT, "class": "input product-select"}),
            "quantity": forms.NumberInput({**INPUT, "min": 1, "class": "input qty-input"}),
            "unit_price": forms.NumberInput({**INPUT, "min": 0, "step": 1, "class": "input price-input"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["product"].queryset = Product.objects.filter(is_active=True)
        # قیمت واحد خالی یعنی «قیمت پیش‌فرض کالا»؛ در ویو پر می‌شود.
        self.fields["unit_price"].required = False
        # پیش‌فرض مدل (۰) نباید ردیف خالی فرم‌ست را «تغییرکرده» حساب کند.
        self.fields["unit_price"].initial = None
        if not self.instance.pk:
            self.initial["unit_price"] = None


InvoiceItemFormSet = inlineformset_factory(
    Invoice, InvoiceItem, form=InvoiceItemForm, extra=3, can_delete=True,
    min_num=1, validate_min=True,
)


class StockAdjustmentForm(forms.Form):
    product = forms.ModelChoiceField(
        label="کالا", queryset=Product.objects.filter(is_active=True),
        widget=forms.Select(SELECT))
    warehouse = forms.ModelChoiceField(
        label="انبار", queryset=Warehouse.objects.filter(is_active=True),
        widget=forms.Select(SELECT))
    delta = forms.IntegerField(
        min_value=-1_000_000_000, max_value=1_000_000_000,
        label="تغییر موجودی (مثبت = ورود، منفی = خروج)",
        widget=forms.NumberInput(INPUT),
        help_text="مثلاً ۱۰ برای افزودن ده واحد و ‎-۳ برای کسر سه واحد.")
    note = forms.CharField(label="توضیح", required=False,
                           widget=forms.TextInput(INPUT))

    def clean_delta(self):
        delta = self.cleaned_data["delta"]
        if delta == 0:
            raise ValidationError("تغییر موجودی نمی‌تواند صفر باشد.")
        return delta


class InitialStockForm(forms.Form):
    product = forms.ModelChoiceField(
        label="کالا", queryset=Product.objects.filter(is_active=True),
        widget=forms.Select(SELECT))
    warehouse = forms.ModelChoiceField(
        label="انبار", queryset=Warehouse.objects.filter(is_active=True),
        widget=forms.Select(SELECT))
    quantity = forms.IntegerField(
        label="موجودی اولیه", min_value=1, max_value=1_000_000_000,
        widget=forms.NumberInput({**INPUT, "min": 1}))
