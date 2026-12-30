"""منطق کسب‌وکار موجودی: همه تغییرات موجودی فقط از این مسیر انجام می‌شود.

هر تغییر داخل تراکنش اتمیک و با قفل ردیف (select_for_update) انجام می‌شود
و هم‌زمان یک ردیف در کاردکس (StockMovement) ثبت می‌گردد.
"""
from django.core.exceptions import ValidationError
from django.db import transaction

from .models import Invoice, Stock, StockMovement, Transfer


def _locked_stock(product, warehouse):
    stock, _ = Stock.objects.get_or_create(product=product, warehouse=warehouse)
    return Stock.objects.select_for_update().get(pk=stock.pk)


def adjust_stock(*, product, warehouse, delta, movement_type,
                 reference="", note="", user=None):
    """موجودی را به اندازه delta تغییر می‌دهد و گردش آن را ثبت می‌کند.

    باید داخل transaction.atomic صدا زده شود (توابع عمومی این ماژول همین کار را می‌کنند).
    """
    if delta == 0:
        raise ValidationError("تغییر موجودی نمی‌تواند صفر باشد.")
    if abs(delta) > 1_000_000_000:
        raise ValidationError("تغییر موجودی بیش از حد مجاز است.")
    stock = _locked_stock(product, warehouse)
    new_quantity = stock.quantity + delta
    if new_quantity > 2_147_483_647:
        raise ValidationError("موجودی از حد مجاز بیشتر می‌شود.")
    if new_quantity < 0:
        raise ValidationError(
            f"موجودی «{product.name}» در «{warehouse.name}» کافی نیست: "
            f"موجودی فعلی {stock.quantity} {product.unit} است."
        )
    stock.quantity = new_quantity
    stock.save(update_fields=["quantity", "updated_at"])
    return StockMovement.objects.create(
        product=product, warehouse=warehouse, quantity_delta=delta,
        balance_after=new_quantity, movement_type=movement_type,
        reference=reference, note=note,
        created_by=user if getattr(user, "is_authenticated", False) else None,
    )


@transaction.atomic
def set_initial_stock(*, product, warehouse, quantity, user=None):
    if quantity <= 0:
        raise ValidationError("موجودی اولیه باید بزرگ‌تر از صفر باشد.")
    if StockMovement.objects.filter(
            product=product, warehouse=warehouse,
            movement_type=StockMovement.Type.INITIAL).exists():
        raise ValidationError(
            "موجودی اولیه این کالا در این انبار قبلاً ثبت شده است؛ "
            "برای تغییر از «اصلاح دستی موجودی» استفاده کنید.")
    return adjust_stock(
        product=product, warehouse=warehouse, delta=quantity,
        movement_type=StockMovement.Type.INITIAL,
        reference="موجودی اولیه", user=user,
    )


@transaction.atomic
def manual_adjustment(*, product, warehouse, delta, note="", user=None):
    return adjust_stock(
        product=product, warehouse=warehouse, delta=delta,
        movement_type=StockMovement.Type.ADJUSTMENT,
        reference="اصلاح دستی", note=note, user=user,
    )


@transaction.atomic
def execute_transfer(transfer, user=None):
    """انتقال ثبت‌شده را اجرا می‌کند: کسر از مبدأ، افزودن به مقصد، ثبت کاردکس."""
    transfer = Transfer.objects.select_for_update().get(pk=transfer.pk)
    if transfer.executed:
        raise ValidationError("این انتقال قبلاً اجرا شده است.")
    if transfer.source_id == transfer.destination_id:
        raise ValidationError("انبار مبدأ و مقصد نمی‌توانند یکسان باشند.")
    if not transfer.source.is_active or not transfer.destination.is_active:
        raise ValidationError("انبار مبدأ و مقصد باید فعال باشند.")
    items = list(transfer.items.select_related("product").all())
    if not items:
        raise ValidationError("انتقال باید دست‌کم یک قلم کالا داشته باشد.")
    if any(not item.product.is_active for item in items):
        raise ValidationError("انتقال کالای غیرفعال ممکن نیست.")
    if not transfer.number:
        transfer.number = f"TRF-{1000 + transfer.pk}"
    # قفل‌کردن ردیف‌ها با ترتیب ثابت برای جلوگیری از بن‌بست (deadlock)
    for item in sorted(items, key=lambda i: i.product_id):
        adjust_stock(
            product=item.product, warehouse=transfer.source,
            delta=-item.quantity,
            movement_type=StockMovement.Type.TRANSFER_OUT,
            reference=transfer.number,
            note=f"انتقال به {transfer.destination.name}", user=user,
        )
        adjust_stock(
            product=item.product, warehouse=transfer.destination,
            delta=item.quantity,
            movement_type=StockMovement.Type.TRANSFER_IN,
            reference=transfer.number,
            note=f"انتقال از {transfer.source.name}", user=user,
        )
    transfer.executed = True
    transfer.save(update_fields=["number", "executed", "updated_at"])
    return transfer


@transaction.atomic
def create_transfer(*, source, destination, date, note, items, user=None):
    """items: فهرست (product, quantity). انتقال را می‌سازد و اجرا می‌کند."""
    if source.pk == destination.pk:
        raise ValidationError("انبار مبدأ و مقصد نمی‌توانند یکسان باشند.")
    if not items:
        raise ValidationError("انتقال باید دست‌کم یک قلم کالا داشته باشد.")
    transfer = Transfer.objects.create(
        source=source, destination=destination, date=date, note=note,
        created_by=user if getattr(user, "is_authenticated", False) else None,
    )
    for product, quantity in items:
        if quantity <= 0:
            raise ValidationError("تعداد هر قلم انتقال باید بزرگ‌تر از صفر باشد.")
        transfer.items.create(product=product, quantity=quantity)
    return execute_transfer(transfer, user=user)


def _invoice_stock_delta(invoice, quantity, *, reverse=False):
    """علامت تغییر موجودی فاکتور: فروش کسر، خرید افزودن (و برعکس هنگام ابطال)."""
    delta = -quantity if invoice.invoice_type == Invoice.Type.SALE else quantity
    return -delta if reverse else delta


@transaction.atomic
def issue_invoice(invoice, user=None):
    """صدور فاکتور: برای فروش از انبار کسر و برای خرید به انبار اضافه می‌شود."""
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if invoice.status != Invoice.Status.DRAFT:
        raise ValidationError("فقط فاکتور پیش‌نویس قابل صدور است.")
    if not invoice.warehouse.is_active:
        raise ValidationError("صدور فاکتور برای انبار غیرفعال ممکن نیست.")
    items = list(invoice.items.select_related("product").all())
    if not items:
        raise ValidationError("فاکتور باید دست‌کم یک قلم کالا داشته باشد.")
    if any(not item.product.is_active for item in items):
        raise ValidationError("صدور فاکتور برای کالای غیرفعال ممکن نیست.")
    if not invoice.number:
        prefix = "INV" if invoice.invoice_type == Invoice.Type.SALE else "PUR"
        invoice.number = f"{prefix}-{1000 + invoice.pk}"
    movement_type = (
        StockMovement.Type.SALE_OUT
        if invoice.invoice_type == Invoice.Type.SALE
        else StockMovement.Type.PURCHASE_IN
    )
    for item in sorted(items, key=lambda i: i.product_id):
        adjust_stock(
            product=item.product, warehouse=invoice.warehouse,
            delta=_invoice_stock_delta(invoice, item.quantity),
            movement_type=movement_type, reference=invoice.number, user=user,
        )
    invoice.status = Invoice.Status.ISSUED
    invoice.save(update_fields=["status", "number", "updated_at"])
    return invoice


@transaction.atomic
def cancel_invoice(invoice, user=None):
    """ابطال فاکتور: اگر صادر شده باشد اثر موجودی آن برگردانده می‌شود."""
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if invoice.status == Invoice.Status.CANCELLED:
        raise ValidationError("این فاکتور قبلاً باطل شده است.")
    if invoice.status in (Invoice.Status.ISSUED, Invoice.Status.PAID):
        movement_type = (
            StockMovement.Type.SALE_CANCEL
            if invoice.invoice_type == Invoice.Type.SALE
            else StockMovement.Type.PURCHASE_CANCEL
        )
        for item in sorted(invoice.items.select_related("product").all(),
                           key=lambda i: i.product_id):
            adjust_stock(
                product=item.product, warehouse=invoice.warehouse,
                delta=_invoice_stock_delta(invoice, item.quantity, reverse=True),
                movement_type=movement_type, reference=invoice.number, user=user,
            )
    invoice.status = Invoice.Status.CANCELLED
    invoice.save(update_fields=["status", "updated_at"])
    return invoice


@transaction.atomic
def mark_invoice_paid(invoice):
    invoice = Invoice.objects.select_for_update().get(pk=invoice.pk)
    if invoice.status != Invoice.Status.ISSUED:
        raise ValidationError("فقط فاکتور صادرشده را می‌توان پرداخت‌شده کرد.")
    invoice.status = Invoice.Status.PAID
    invoice.save(update_fields=["status", "updated_at"])
    return invoice
