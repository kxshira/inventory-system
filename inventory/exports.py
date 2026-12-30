"""خروجی اکسل (.xlsx) با openpyxl: سربرگ فارسی، راست‌به‌چپ و عرض ستون مناسب."""
from django.http import HttpResponse
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

from .models import Invoice, Product, Stock, StockMovement, Transfer

HEADER_FILL = PatternFill("solid", fgColor="1F4E5F")
HEADER_FONT = Font(bold=True, color="FFFFFF", size=11)
MONEY_FORMAT = '#,##0'


def _workbook(title, headers, widths):
    wb = Workbook()
    ws = wb.active
    ws.title = title[:31]
    ws.sheet_view.rightToLeft = True
    ws.append(headers)
    for cell in ws[1]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")
    ws.row_dimensions[1].height = 24
    for index, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(index)].width = width
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}1"
    return wb, ws


def _response(wb, filename):
    response = HttpResponse(
        content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
    )
    stamp = timezone.localdate().isoformat()
    response["Content-Disposition"] = f'attachment; filename="{filename}-{stamp}.xlsx"'
    wb.save(response)
    return response


def _safe(value):
    """جلوگیری از تزریق فرمول در اکسل: سلول متنی با = + - @ شروع نشود."""
    if isinstance(value, str) and value[:1] in ("=", "+", "-", "@", "\t", "\r"):
        return "'" + value
    return value


def _append(ws, row):
    ws.append([_safe(value) for value in row])


def _money_cells(ws, columns):
    for row in ws.iter_rows(min_row=2):
        for index in columns:
            row[index].number_format = MONEY_FORMAT


def products_xlsx():
    wb, ws = _workbook(
        "کالاها",
        ["کد کالا", "نام کالا", "دسته‌بندی", "ویژگی‌ها", "واحد",
         "قیمت خرید (تومان)", "قیمت فروش (تومان)", "حداقل موجودی",
         "موجودی کل", "وضعیت"],
        [16, 34, 20, 44, 10, 18, 18, 14, 14, 12],
    )
    products = (Product.objects.select_related("category")
                .prefetch_related("stocks", "attributes"))
    for p in products:
        _append(ws, [
            p.sku, p.name, p.category.name if p.category else "—",
            p.attributes_summary or "—", p.unit,
            float(p.purchase_price), float(p.sale_price), p.min_stock,
            p.total_stock, "فعال" if p.is_active else "غیرفعال",
        ])
    _money_cells(ws, [5, 6])
    return _response(wb, "products")


def stock_xlsx():
    wb, ws = _workbook(
        "موجودی انبارها",
        ["انبار", "کد انبار", "کد کالا", "نام کالا", "دسته‌بندی", "موجودی",
         "واحد", "حداقل موجودی", "ارزش موجودی (تومان)"],
        [24, 12, 16, 34, 20, 12, 10, 14, 20],
    )
    stocks = (Stock.objects.select_related("product", "product__category", "warehouse")
              .order_by("warehouse__name", "product__name"))
    for s in stocks:
        _append(ws, [
            s.warehouse.name, s.warehouse.code, s.product.sku, s.product.name,
            s.product.category.name if s.product.category else "—",
            s.quantity, s.product.unit, s.product.min_stock, float(s.value),
        ])
    _money_cells(ws, [8])
    return _response(wb, "stock")


def invoices_xlsx():
    wb, ws = _workbook(
        "فاکتورها",
        ["شماره فاکتور", "نوع", "وضعیت", "مشتری / تأمین‌کننده", "انبار", "تاریخ",
         "جمع اقلام (تومان)", "تخفیف (تومان)", "مالیات (تومان)", "مبلغ نهایی (تومان)"],
        [16, 10, 14, 28, 22, 14, 18, 16, 16, 20],
    )
    invoices = (Invoice.objects.select_related("warehouse")
                .prefetch_related("items").order_by("-date", "-id"))
    for inv in invoices:
        _append(ws, [
            inv.number or f"#{inv.pk}", inv.get_invoice_type_display(),
            inv.get_status_display(), inv.party_name, inv.warehouse.name,
            inv.date.isoformat(), float(inv.subtotal), float(inv.discount_amount),
            float(inv.tax_amount), float(inv.grand_total),
        ])
    _money_cells(ws, [6, 7, 8, 9])
    return _response(wb, "invoices")


def movements_xlsx():
    wb, ws = _workbook(
        "کاردکس",
        ["زمان", "کد کالا", "نام کالا", "انبار", "نوع گردش", "تغییر موجودی",
         "موجودی پس از تغییر", "مرجع", "توضیح", "کاربر"],
        [20, 16, 34, 22, 24, 14, 18, 16, 30, 16],
    )
    movements = (StockMovement.objects.select_related("product", "warehouse", "created_by")
                 .order_by("-created_at", "-id"))
    for m in movements:
        _append(ws, [
            timezone.localtime(m.created_at).strftime("%Y-%m-%d %H:%M"),
            m.product.sku, m.product.name, m.warehouse.name,
            m.get_movement_type_display(), m.quantity_delta, m.balance_after,
            m.reference, m.note,
            m.created_by.get_username() if m.created_by else "—",
        ])
    return _response(wb, "movements")


def transfers_xlsx():
    wb, ws = _workbook(
        "انتقال‌ها",
        ["شماره انتقال", "تاریخ", "انبار مبدأ", "انبار مقصد", "کد کالا",
         "نام کالا", "تعداد", "توضیحات"],
        [16, 14, 24, 24, 16, 34, 12, 30],
    )
    transfers = (Transfer.objects.select_related("source", "destination")
                 .prefetch_related("items__product").order_by("-date", "-id"))
    for t in transfers:
        for item in t.items.all():
            _append(ws, [
                t.number or f"#{t.pk}", t.date.isoformat(), t.source.name,
                t.destination.name, item.product.sku, item.product.name,
                item.quantity, t.note,
            ])
    return _response(wb, "transfers")


def price_list_xlsx():
    """اعلامیه قیمت: قیمت فروش کالاهای فعال برای ارسال به مشتری."""
    wb, ws = _workbook(
        "اعلامیه قیمت",
        ["کد کالا", "نام کالا", "دسته‌بندی", "ویژگی‌ها", "واحد",
         "قیمت فروش (تومان)"],
        [16, 34, 20, 44, 10, 20],
    )
    products = (Product.objects.filter(is_active=True)
                .select_related("category").prefetch_related("attributes")
                .order_by("category__name", "name"))
    for p in products:
        _append(ws, [
            p.sku, p.name, p.category.name if p.category else "—",
            p.attributes_summary or "—", p.unit, float(p.sale_price),
        ])
    _money_cells(ws, [5])
    return _response(wb, "price-list")
