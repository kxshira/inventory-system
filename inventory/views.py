"""ویوهای سامانه انبارداری — همه صفحات نیازمند ورود هستند."""
from decimal import Decimal

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.db import transaction
from django.db.models import Count, F, Q, Sum
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from . import exports, services
from .forms import (
    CategoryForm, InitialStockForm, InvoiceForm, InvoiceItemFormSet,
    ProductAttributeFormSet, ProductForm, StockAdjustmentForm, TransferForm,
    TransferItemFormSet,
    WarehouseForm,
)
from .models import (
    Category, Invoice, Product, Stock, StockMovement, Transfer, Warehouse,
)


def _paginate(request, queryset, per_page=25):
    return Paginator(queryset, per_page).get_page(request.GET.get("page"))


def _int_param(request, name):
    """پارامتر عددی GET؛ مقدار نامعتبر یعنی «بدون فیلتر» (نه خطای ۵۰۰)."""
    raw = request.GET.get(name, "")
    return str(int(raw)) if raw.isdigit() else ""


# ---------------------------------------------------------------- داشبورد
@login_required
def dashboard(request):
    products = Product.objects.filter(is_active=True)
    low_stock = [p for p in products.prefetch_related("stocks") if p.is_low_stock]
    stock_value = Stock.objects.aggregate(
        total=Sum(F("quantity") * F("product__purchase_price"))
    )["total"] or Decimal("0")
    context = {
        "product_count": products.count(),
        "warehouse_count": Warehouse.objects.filter(is_active=True).count(),
        "total_quantity": Stock.objects.aggregate(t=Sum("quantity"))["t"] or 0,
        "stock_value": stock_value,
        "low_stock": low_stock[:10],
        "low_stock_count": len(low_stock),
        "recent_invoices": Invoice.objects.select_related("warehouse")[:5],
        "recent_transfers": Transfer.objects.select_related("source", "destination")[:5],
        "recent_movements": StockMovement.objects.select_related(
            "product", "warehouse")[:8],
        "warehouses": Warehouse.objects.filter(is_active=True).annotate(
            items=Count("stocks", filter=Q(stocks__quantity__gt=0))),
    }
    return render(request, "inventory/dashboard.html", context)


# ---------------------------------------------------------------- کالا
@login_required
def product_list(request):
    products = (Product.objects.select_related("category")
                .prefetch_related("stocks", "attributes"))
    query = request.GET.get("q", "").strip()
    category_id = _int_param(request, "category")
    if query:
        products = products.filter(Q(name__icontains=query) | Q(sku__icontains=query))
    if category_id:
        products = products.filter(category_id=category_id)
    context = {
        "page": _paginate(request, products),
        "categories": Category.objects.all(),
        "q": query, "selected_category": category_id,
    }
    return render(request, "inventory/product_list.html", context)


@login_required
def product_detail(request, pk):
    product = get_object_or_404(
        Product.objects.select_related("category")
        .prefetch_related("stocks__warehouse", "attributes"),
        pk=pk)
    movements = product.movements.select_related("warehouse")[:15]
    return render(request, "inventory/product_detail.html",
                  {"product": product, "movements": movements})


def _product_form(request, instance=None):
    if request.method == "POST":
        form = ProductForm(request.POST, instance=instance)
        formset = ProductAttributeFormSet(request.POST, instance=instance)
        if form.is_valid() and formset.is_valid():
            with transaction.atomic():
                product = form.save()
                formset.instance = product
                formset.save()
            messages.success(request, f"کالای «{product.name}» ذخیره شد.")
            return redirect(product.get_absolute_url())
    else:
        form = ProductForm(instance=instance)
        formset = ProductAttributeFormSet(instance=instance)
    title = "ویرایش کالا" if instance else "تعریف کالای جدید"
    return render(request, "inventory/product_form.html",
                  {"form": form, "formset": formset, "title": title})


@login_required
def product_create(request):
    return _product_form(request)


@login_required
def product_update(request, pk):
    return _product_form(request, get_object_or_404(Product, pk=pk))


@login_required
def product_delete(request, pk):
    product = get_object_or_404(Product, pk=pk)
    if request.method == "POST":
        if (product.total_stock > 0 or product.movements.exists()
                or product.invoiceitem_set.exists()
                or product.transferitem_set.exists()):
            product.is_active = False
            product.save(update_fields=["is_active"])
            messages.warning(
                request,
                "این کالا موجودی یا سابقه گردش/فاکتور/انتقال دارد؛ "
                "به‌جای حذف، غیرفعال شد.")
        else:
            product.delete()
            messages.success(request, "کالا حذف شد.")
        return redirect("product_list")
    return render(request, "inventory/confirm_delete.html",
                  {"object": product, "back_url": "product_list"})


# ---------------------------------------------------------------- دسته‌بندی
@login_required
def category_list(request):
    categories = Category.objects.annotate(product_count=Count("products"))
    return render(request, "inventory/category_list.html",
                  {"categories": categories})


def _category_form(request, instance=None):
    if request.method == "POST":
        form = CategoryForm(request.POST, instance=instance)
        if form.is_valid():
            form.save()
            messages.success(request, "دسته‌بندی ذخیره شد.")
            return redirect("category_list")
    else:
        form = CategoryForm(instance=instance)
    title = "ویرایش دسته‌بندی" if instance else "دسته‌بندی جدید"
    return render(request, "inventory/form.html",
                  {"form": form, "title": title, "back_url": "category_list"})


@login_required
def category_create(request):
    return _category_form(request)


@login_required
def category_update(request, pk):
    return _category_form(request, get_object_or_404(Category, pk=pk))


@login_required
def category_delete(request, pk):
    category = get_object_or_404(Category, pk=pk)
    if request.method == "POST":
        category.delete()  # کالاها با SET_NULL بدون دسته می‌شوند
        messages.success(request, "دسته‌بندی حذف شد.")
        return redirect("category_list")
    return render(request, "inventory/confirm_delete.html",
                  {"object": category, "back_url": "category_list"})


# ---------------------------------------------------------------- انبار
@login_required
def warehouse_list(request):
    warehouses = Warehouse.objects.all()
    return render(request, "inventory/warehouse_list.html",
                  {"warehouses": warehouses})


@login_required
def warehouse_detail(request, pk):
    warehouse = get_object_or_404(Warehouse, pk=pk)
    stocks = (warehouse.stocks.select_related("product", "product__category")
              .order_by("product__name"))
    movements = warehouse.movements.select_related("product")[:15]
    return render(request, "inventory/warehouse_detail.html",
                  {"warehouse": warehouse, "stocks": stocks, "movements": movements})


def _warehouse_form(request, instance=None):
    if request.method == "POST":
        form = WarehouseForm(request.POST, instance=instance)
        if form.is_valid():
            warehouse = form.save()
            messages.success(request, f"انبار «{warehouse.name}» ذخیره شد.")
            return redirect(warehouse.get_absolute_url())
    else:
        form = WarehouseForm(instance=instance)
    title = "ویرایش انبار" if instance else "تعریف انبار جدید"
    return render(request, "inventory/form.html",
                  {"form": form, "title": title, "back_url": "warehouse_list"})


@login_required
def warehouse_create(request):
    return _warehouse_form(request)


@login_required
def warehouse_update(request, pk):
    return _warehouse_form(request, get_object_or_404(Warehouse, pk=pk))


@login_required
def warehouse_delete(request, pk):
    warehouse = get_object_or_404(Warehouse, pk=pk)
    if request.method == "POST":
        if (warehouse.total_quantity > 0 or warehouse.movements.exists()
                or warehouse.invoices.exists()
                or warehouse.transfers_out.exists()
                or warehouse.transfers_in.exists()):
            warehouse.is_active = False
            warehouse.save(update_fields=["is_active"])
            messages.warning(
                request,
                "این انبار موجودی یا سابقه گردش/فاکتور/انتقال دارد؛ "
                "به‌جای حذف، غیرفعال شد.")
        else:
            warehouse.delete()
            messages.success(request, "انبار حذف شد.")
        return redirect("warehouse_list")
    return render(request, "inventory/confirm_delete.html",
                  {"object": warehouse, "back_url": "warehouse_list"})


# ---------------------------------------------------------------- موجودی
@login_required
def stock_list(request):
    stocks = Stock.objects.select_related(
        "product", "product__category", "warehouse")
    warehouse_id = _int_param(request, "warehouse")
    query = request.GET.get("q", "").strip()
    if warehouse_id:
        stocks = stocks.filter(warehouse_id=warehouse_id)
    if query:
        stocks = stocks.filter(
            Q(product__name__icontains=query) | Q(product__sku__icontains=query))
    context = {
        "page": _paginate(request, stocks),
        "warehouses": Warehouse.objects.all(),
        "selected_warehouse": warehouse_id, "q": query,
    }
    return render(request, "inventory/stock_list.html", context)


@login_required
def initial_stock(request):
    if request.method == "POST":
        form = InitialStockForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            try:
                services.set_initial_stock(
                    product=data["product"], warehouse=data["warehouse"],
                    quantity=data["quantity"], user=request.user)
                messages.success(request, "موجودی اولیه ثبت شد.")
                return redirect("stock_list")
            except ValidationError as exc:
                form.add_error(None, exc.messages)
    else:
        form = InitialStockForm()
    return render(request, "inventory/form.html",
                  {"form": form, "title": "ثبت موجودی اولیه", "back_url": "stock_list"})


@login_required
def stock_adjust(request):
    if request.method == "POST":
        form = StockAdjustmentForm(request.POST)
        if form.is_valid():
            data = form.cleaned_data
            try:
                services.manual_adjustment(
                    product=data["product"], warehouse=data["warehouse"],
                    delta=data["delta"], note=data["note"], user=request.user)
                messages.success(request, "اصلاح موجودی ثبت شد.")
                return redirect("stock_list")
            except ValidationError as exc:
                form.add_error(None, exc.messages)
    else:
        form = StockAdjustmentForm()
    return render(request, "inventory/form.html",
                  {"form": form, "title": "اصلاح دستی موجودی", "back_url": "stock_list"})


# ---------------------------------------------------------------- انتقال
@login_required
def transfer_list(request):
    transfers = Transfer.objects.select_related(
        "source", "destination").prefetch_related("items")
    return render(request, "inventory/transfer_list.html",
                  {"page": _paginate(request, transfers)})


@login_required
def transfer_detail(request, pk):
    transfer = get_object_or_404(
        Transfer.objects.select_related("source", "destination", "created_by")
        .prefetch_related("items__product"), pk=pk)
    return render(request, "inventory/transfer_detail.html", {"transfer": transfer})


@login_required
def transfer_create(request):
    if request.method == "POST":
        form = TransferForm(request.POST)
        formset = TransferItemFormSet(request.POST)
        if form.is_valid() and formset.is_valid():
            items = [
                (item.cleaned_data["product"], item.cleaned_data["quantity"])
                for item in formset
                if item.cleaned_data and not item.cleaned_data.get("DELETE")
                and item.cleaned_data.get("product")
            ]
            try:
                with transaction.atomic():
                    transfer = form.save(commit=False)
                    transfer.created_by = request.user
                    transfer.save()
                    for product, quantity in items:
                        transfer.items.create(product=product, quantity=quantity)
                    services.execute_transfer(transfer, user=request.user)
                messages.success(
                    request, f"انتقال {transfer.number} با موفقیت انجام شد.")
                return redirect(transfer.get_absolute_url())
            except ValidationError as exc:
                form.add_error(None, exc.messages)
    else:
        form = TransferForm()
        formset = TransferItemFormSet()
    return render(request, "inventory/transfer_form.html",
                  {"form": form, "formset": formset})


# ---------------------------------------------------------------- فاکتور
@login_required
def invoice_list(request):
    invoices = Invoice.objects.select_related("warehouse").prefetch_related("items")
    invoice_type = request.GET.get("type", "")
    status = request.GET.get("status", "")
    query = request.GET.get("q", "").strip()
    if invoice_type:
        invoices = invoices.filter(invoice_type=invoice_type)
    if status:
        invoices = invoices.filter(status=status)
    if query:
        invoices = invoices.filter(
            Q(number__icontains=query) | Q(party_name__icontains=query))
    context = {
        "page": _paginate(request, invoices),
        "type_choices": Invoice.Type.choices,
        "status_choices": Invoice.Status.choices,
        "selected_type": invoice_type, "selected_status": status, "q": query,
    }
    return render(request, "inventory/invoice_list.html", context)


@login_required
def invoice_detail(request, pk):
    invoice = get_object_or_404(
        Invoice.objects.select_related("warehouse", "created_by")
        .prefetch_related("items__product"), pk=pk)
    return render(request, "inventory/invoice_detail.html", {"invoice": invoice})


@login_required
def invoice_print(request, pk):
    invoice = get_object_or_404(
        Invoice.objects.select_related("warehouse").prefetch_related("items__product"),
        pk=pk)
    return render(request, "inventory/invoice_print.html", {"invoice": invoice})


def _invoice_form(request, invoice_type, instance=None):
    if instance is not None and instance.status != Invoice.Status.DRAFT:
        messages.error(request, "فقط فاکتور پیش‌نویس قابل ویرایش است.")
        return redirect(instance.get_absolute_url())
    if request.method == "POST":
        form = InvoiceForm(request.POST, instance=instance, invoice_type=invoice_type)
        formset = InvoiceItemFormSet(request.POST, instance=instance)
        issue_now = request.POST.get("action") == "issue"
        if form.is_valid() and formset.is_valid():
            try:
                with transaction.atomic():
                    invoice = form.save(commit=False)
                    invoice.invoice_type = invoice_type
                    if not invoice.pk:
                        invoice.created_by = request.user
                    invoice.save()
                    items = formset.save(commit=False)
                    for deleted in formset.deleted_objects:
                        deleted.delete()
                    for item in items:
                        item.invoice = invoice
                        if item.unit_price is None:
                            item.unit_price = (
                                item.product.sale_price
                                if invoice_type == Invoice.Type.SALE
                                else item.product.purchase_price)
                        item.save()
                    formset.save_m2m()
                    if not invoice.items.exists():
                        raise ValidationError("فاکتور باید دست‌کم یک قلم کالا داشته باشد.")
                    if issue_now:
                        services.issue_invoice(invoice, user=request.user)
                if issue_now:
                    messages.success(request, f"فاکتور {invoice.number} صادر شد و موجودی انبار به‌روز شد.")
                else:
                    messages.success(request, "فاکتور به‌صورت پیش‌نویس ذخیره شد.")
                return redirect(invoice.get_absolute_url())
            except ValidationError as exc:
                form.add_error(None, exc.messages)
    else:
        form = InvoiceForm(instance=instance, invoice_type=invoice_type)
        formset = InvoiceItemFormSet(instance=instance)
    party = "مشتری" if invoice_type == Invoice.Type.SALE else "تأمین‌کننده"
    title = ("ویرایش فاکتور" if instance else
             f"صدور فاکتور {'فروش' if invoice_type == Invoice.Type.SALE else 'خرید'}")
    prices = {
        p.pk: {"sale": float(p.sale_price), "purchase": float(p.purchase_price)}
        for p in Product.objects.filter(is_active=True)
    }
    return render(request, "inventory/invoice_form.html", {
        "form": form, "formset": formset, "title": title,
        "invoice_type": invoice_type, "party_label": party, "prices": prices,
    })


@login_required
def invoice_create(request, invoice_type=Invoice.Type.SALE):
    return _invoice_form(request, invoice_type)


@login_required
def invoice_update(request, pk):
    invoice = get_object_or_404(Invoice, pk=pk)
    return _invoice_form(request, invoice.invoice_type, instance=invoice)


@login_required
def invoice_delete(request, pk):
    invoice = get_object_or_404(Invoice, pk=pk)
    if request.method == "POST":
        if invoice.status != Invoice.Status.DRAFT:
            messages.error(request, "فقط پیش‌نویس فاکتور قابل حذف است؛ برای بقیه از ابطال استفاده کنید.")
            return redirect(invoice.get_absolute_url())
        invoice.delete()
        messages.success(request, "پیش‌نویس فاکتور حذف شد.")
        return redirect("invoice_list")
    return render(request, "inventory/confirm_delete.html",
                  {"object": invoice, "back_url": "invoice_list"})


def _invoice_action(request, pk, action, success_message):
    invoice = get_object_or_404(Invoice, pk=pk)
    try:
        action(invoice)
        messages.success(request, success_message.format(number=invoice.number or invoice.pk))
    except ValidationError as exc:
        for message in exc.messages:
            messages.error(request, message)
    return redirect(invoice.get_absolute_url())


@login_required
@require_POST
def invoice_issue(request, pk):
    return _invoice_action(
        request, pk,
        lambda inv: services.issue_invoice(inv, user=request.user),
        "فاکتور {number} صادر شد.")


@login_required
@require_POST
def invoice_pay(request, pk):
    return _invoice_action(
        request, pk, services.mark_invoice_paid,
        "فاکتور {number} پرداخت‌شده ثبت شد.")


@login_required
@require_POST
def invoice_cancel(request, pk):
    return _invoice_action(
        request, pk,
        lambda inv: services.cancel_invoice(inv, user=request.user),
        "فاکتور {number} باطل شد و اثر موجودی آن برگشت.")


# ---------------------------------------------------------------- کاردکس و گزارش
@login_required
def movement_list(request):
    movements = StockMovement.objects.select_related(
        "product", "warehouse", "created_by")
    warehouse_id = _int_param(request, "warehouse")
    movement_type = request.GET.get("type", "")
    query = request.GET.get("q", "").strip()
    if warehouse_id:
        movements = movements.filter(warehouse_id=warehouse_id)
    if movement_type:
        movements = movements.filter(movement_type=movement_type)
    if query:
        movements = movements.filter(
            Q(product__name__icontains=query) | Q(product__sku__icontains=query)
            | Q(reference__icontains=query))
    context = {
        "page": _paginate(request, movements),
        "warehouses": Warehouse.objects.all(),
        "type_choices": StockMovement.Type.choices,
        "selected_warehouse": warehouse_id,
        "selected_type": movement_type, "q": query,
    }
    return render(request, "inventory/movement_list.html", context)


@login_required
def reports(request):
    return render(request, "inventory/reports.html")


@login_required
def export_products(request):
    return exports.products_xlsx()


@login_required
def export_stock(request):
    return exports.stock_xlsx()


@login_required
def export_invoices(request):
    return exports.invoices_xlsx()


@login_required
def export_movements(request):
    return exports.movements_xlsx()


@login_required
def export_transfers(request):
    return exports.transfers_xlsx()


# ---------------------------------------------------------------- اعلامیه قیمت
@login_required
def price_list(request):
    """اعلامیه قیمت: فهرست قیمت فروش کالاهای فعال برای مشتری، آماده چاپ."""
    from django.utils import timezone

    products = (Product.objects.filter(is_active=True)
                .select_related("category").prefetch_related("attributes")
                .order_by("category__name", "name"))
    query = request.GET.get("q", "").strip()
    category_id = _int_param(request, "category")
    if query:
        products = products.filter(Q(name__icontains=query) | Q(sku__icontains=query))
    if category_id:
        products = products.filter(category_id=category_id)
    context = {
        "products": products,
        "categories": Category.objects.all(),
        "q": query, "selected_category": category_id,
        "today": timezone.localdate(),
    }
    return render(request, "inventory/price_list.html", context)


@login_required
def export_price_list(request):
    return exports.price_list_xlsx()
