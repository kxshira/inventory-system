"""مدل‌های سامانه انبارداری: کالا، انبار، موجودی، انتقال، فاکتور و کاردکس."""
from decimal import Decimal

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.db.models import F, Sum
from django.urls import reverse

MONEY = dict(max_digits=16, decimal_places=0, default=0,
             validators=[MinValueValidator(Decimal("0"))])


class TimeStamped(models.Model):
    created_at = models.DateTimeField("تاریخ ایجاد", auto_now_add=True)
    updated_at = models.DateTimeField("آخرین ویرایش", auto_now=True)

    class Meta:
        abstract = True


class Category(TimeStamped):
    name = models.CharField("نام دسته", max_length=120, unique=True)
    description = models.TextField("توضیحات", blank=True)

    class Meta:
        verbose_name = "دسته‌بندی کالا"
        verbose_name_plural = "دسته‌بندی‌های کالا"
        ordering = ["name"]

    def __str__(self):
        return self.name


class Warehouse(TimeStamped):
    name = models.CharField("نام انبار", max_length=150)
    code = models.CharField("کد انبار", max_length=30, unique=True)
    address = models.TextField("نشانی / محل", blank=True)
    manager = models.CharField("مسئول انبار", max_length=120, blank=True)
    is_active = models.BooleanField("فعال", default=True)

    class Meta:
        verbose_name = "انبار"
        verbose_name_plural = "انبارها"
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} ({self.code})"

    def get_absolute_url(self):
        return reverse("warehouse_detail", args=[self.pk])

    @property
    def total_quantity(self):
        return self.stocks.aggregate(total=Sum("quantity"))["total"] or 0

    @property
    def stock_value(self):
        return self.stocks.aggregate(
            total=Sum(F("quantity") * F("product__purchase_price"))
        )["total"] or Decimal("0")


class Product(TimeStamped):
    name = models.CharField("نام کالا", max_length=200)
    sku = models.CharField("کد کالا (SKU)", max_length=50, unique=True)
    category = models.ForeignKey(
        Category, verbose_name="دسته‌بندی", on_delete=models.SET_NULL,
        null=True, blank=True, related_name="products",
    )
    unit = models.CharField("واحد", max_length=30, default="عدد")
    purchase_price = models.DecimalField("قیمت خرید (تومان)", **MONEY)
    sale_price = models.DecimalField("قیمت فروش (تومان)", **MONEY)
    min_stock = models.PositiveIntegerField("حداقل موجودی (هشدار)", default=0)
    description = models.TextField("توضیحات", blank=True)
    is_active = models.BooleanField("فعال", default=True)

    class Meta:
        verbose_name = "کالا"
        verbose_name_plural = "کالاها"
        ordering = ["name"]

    def __str__(self):
        return f"{self.name} [{self.sku}]"

    def get_absolute_url(self):
        return reverse("product_detail", args=[self.pk])

    @property
    def total_stock(self):
        return self.stocks.aggregate(total=Sum("quantity"))["total"] or 0

    @property
    def is_low_stock(self):
        return self.min_stock > 0 and self.total_stock <= self.min_stock

    @property
    def attributes_summary(self):
        """خلاصه ویژگی‌ها: «رنگ: مشکی | گارانتی: ۱۲ ماه»"""
        return " | ".join(f"{a.name}: {a.value}" for a in self.attributes.all())


class ProductAttribute(models.Model):
    """ویژگی کالا: جفت نام/مقدار ساخت‌یافته، مثل رنگ، گارانتی، ابعاد."""

    product = models.ForeignKey(Product, verbose_name="کالا",
                                on_delete=models.CASCADE,
                                related_name="attributes")
    name = models.CharField("نام ویژگی", max_length=100)
    value = models.CharField("مقدار ویژگی", max_length=200)

    class Meta:
        verbose_name = "ویژگی کالا"
        verbose_name_plural = "ویژگی‌های کالا"
        ordering = ["id"]
        constraints = [
            models.UniqueConstraint(fields=["product", "name"],
                                    name="unique_product_attribute_name"),
        ]

    def __str__(self):
        return f"{self.product.sku} — {self.name}: {self.value}"


class Stock(models.Model):
    """موجودی یک کالا در یک انبار (یک ردیف برای هر ترکیب)."""

    product = models.ForeignKey(Product, verbose_name="کالا",
                                on_delete=models.CASCADE, related_name="stocks")
    warehouse = models.ForeignKey(Warehouse, verbose_name="انبار",
                                  on_delete=models.CASCADE, related_name="stocks")
    quantity = models.IntegerField("موجودی", default=0)
    updated_at = models.DateTimeField("آخرین تغییر", auto_now=True)

    class Meta:
        verbose_name = "موجودی انبار"
        verbose_name_plural = "موجودی انبارها"
        ordering = ["warehouse__name", "product__name"]
        constraints = [
            models.UniqueConstraint(fields=["product", "warehouse"],
                                    name="unique_product_warehouse_stock"),
            models.CheckConstraint(condition=models.Q(quantity__gte=0),
                                   name="stock_quantity_non_negative"),
        ]

    def __str__(self):
        return f"{self.product} @ {self.warehouse}: {self.quantity}"

    @property
    def is_low(self):
        return self.product.min_stock > 0 and self.quantity <= self.product.min_stock

    @property
    def value(self):
        return Decimal(self.quantity) * self.product.purchase_price


class StockMovement(models.Model):
    """کاردکس: دفتر ثبت همه تغییرات موجودی."""

    class Type(models.TextChoices):
        INITIAL = "initial", "موجودی اولیه"
        ADJUSTMENT = "adjustment", "اصلاح دستی"
        TRANSFER_OUT = "transfer_out", "خروج بابت انتقال"
        TRANSFER_IN = "transfer_in", "ورود بابت انتقال"
        SALE_OUT = "sale_out", "خروج بابت فاکتور فروش"
        SALE_CANCEL = "sale_cancel", "برگشت ابطال فاکتور فروش"
        PURCHASE_IN = "purchase_in", "ورود بابت فاکتور خرید"
        PURCHASE_CANCEL = "purchase_cancel", "خروج ابطال فاکتور خرید"

    product = models.ForeignKey(Product, verbose_name="کالا",
                                on_delete=models.CASCADE, related_name="movements")
    warehouse = models.ForeignKey(Warehouse, verbose_name="انبار",
                                  on_delete=models.CASCADE, related_name="movements")
    quantity_delta = models.IntegerField("تغییر موجودی")
    balance_after = models.IntegerField("موجودی پس از تغییر")
    movement_type = models.CharField("نوع گردش", max_length=20, choices=Type.choices)
    reference = models.CharField("مرجع", max_length=80, blank=True)
    note = models.CharField("توضیح", max_length=255, blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="کاربر", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="stock_movements",
    )
    created_at = models.DateTimeField("زمان", auto_now_add=True)

    class Meta:
        verbose_name = "گردش موجودی (کاردکس)"
        verbose_name_plural = "گردش موجودی (کاردکس)"
        ordering = ["-created_at", "-id"]

    def __str__(self):
        return f"{self.product} {self.quantity_delta:+d} ({self.get_movement_type_display()})"


class Transfer(TimeStamped):
    """انتقال کالا بین دو انبار؛ پس از ثبت بلافاصله اجرا می‌شود."""

    number = models.CharField("شماره انتقال", max_length=30, unique=True, blank=True)
    executed = models.BooleanField("اجرا شده", default=False)
    source = models.ForeignKey(Warehouse, verbose_name="انبار مبدأ",
                               on_delete=models.PROTECT, related_name="transfers_out")
    destination = models.ForeignKey(Warehouse, verbose_name="انبار مقصد",
                                    on_delete=models.PROTECT, related_name="transfers_in")
    date = models.DateField("تاریخ انتقال")
    note = models.TextField("توضیحات", blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="ثبت‌کننده", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="transfers",
    )

    class Meta:
        verbose_name = "انتقال بین انبار"
        verbose_name_plural = "انتقال‌های بین انبار"
        ordering = ["-date", "-id"]
        constraints = [
            models.CheckConstraint(condition=~models.Q(source=models.F("destination")),
                                   name="transfer_source_ne_destination"),
        ]

    def __str__(self):
        return self.number or f"انتقال #{self.pk}"

    def get_absolute_url(self):
        return reverse("transfer_detail", args=[self.pk])

    @property
    def total_quantity(self):
        return self.items.aggregate(total=Sum("quantity"))["total"] or 0


class TransferItem(models.Model):
    transfer = models.ForeignKey(Transfer, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, verbose_name="کالا", on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField(
        "تعداد", validators=[MinValueValidator(1)])

    class Meta:
        verbose_name = "قلم انتقال"
        verbose_name_plural = "اقلام انتقال"
        constraints = [
            models.UniqueConstraint(fields=["transfer", "product"],
                                    name="unique_transfer_product"),
        ]

    def __str__(self):
        return f"{self.product} × {self.quantity}"


class Invoice(TimeStamped):
    """فاکتور فروش (و خرید): پیش‌نویس ← صادرشده ← پرداخت‌شده / باطل."""

    class Type(models.TextChoices):
        SALE = "sale", "فروش"
        PURCHASE = "purchase", "خرید"

    class Status(models.TextChoices):
        DRAFT = "draft", "پیش‌نویس"
        ISSUED = "issued", "صادرشده"
        PAID = "paid", "پرداخت‌شده"
        CANCELLED = "cancelled", "باطل‌شده"

    number = models.CharField("شماره فاکتور", max_length=30, unique=True, blank=True)
    invoice_type = models.CharField("نوع فاکتور", max_length=10,
                                    choices=Type.choices, default=Type.SALE)
    status = models.CharField("وضعیت", max_length=10,
                              choices=Status.choices, default=Status.DRAFT)
    party_name = models.CharField("نام مشتری / تأمین‌کننده", max_length=200)
    party_phone = models.CharField("تلفن", max_length=30, blank=True)
    party_address = models.TextField("نشانی", blank=True)
    warehouse = models.ForeignKey(Warehouse, verbose_name="انبار",
                                  on_delete=models.PROTECT, related_name="invoices")
    date = models.DateField("تاریخ فاکتور")
    discount_percent = models.DecimalField(
        "تخفیف (٪)", max_digits=5, decimal_places=2, default=0,
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("100"))])
    tax_percent = models.DecimalField(
        "مالیات بر ارزش افزوده (٪)", max_digits=5, decimal_places=2, default=0,
        validators=[MinValueValidator(Decimal("0")), MaxValueValidator(Decimal("100"))])
    note = models.TextField("توضیحات", blank=True)
    created_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, verbose_name="ثبت‌کننده", null=True, blank=True,
        on_delete=models.SET_NULL, related_name="invoices",
    )

    class Meta:
        verbose_name = "فاکتور"
        verbose_name_plural = "فاکتورها"
        ordering = ["-date", "-id"]

    def __str__(self):
        return f"{self.number or self.pk} - {self.party_name}"

    def get_absolute_url(self):
        return reverse("invoice_detail", args=[self.pk])

    @property
    def party_label(self):
        return "مشتری" if self.invoice_type == self.Type.SALE else "تأمین‌کننده"

    @property
    def subtotal(self):
        return sum((item.line_total for item in self.items.all()), Decimal("0"))

    @property
    def discount_amount(self):
        return (self.subtotal * self.discount_percent / Decimal("100")).quantize(Decimal("1"))

    @property
    def taxable_amount(self):
        return self.subtotal - self.discount_amount

    @property
    def tax_amount(self):
        return (self.taxable_amount * self.tax_percent / Decimal("100")).quantize(Decimal("1"))

    @property
    def grand_total(self):
        return self.taxable_amount + self.tax_amount


class InvoiceItem(models.Model):
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, related_name="items")
    product = models.ForeignKey(Product, verbose_name="کالا", on_delete=models.PROTECT)
    quantity = models.PositiveIntegerField("تعداد", validators=[MinValueValidator(1)])
    unit_price = models.DecimalField("قیمت واحد (تومان)", **MONEY)

    class Meta:
        verbose_name = "قلم فاکتور"
        verbose_name_plural = "اقلام فاکتور"
        constraints = [
            models.UniqueConstraint(fields=["invoice", "product"],
                                    name="unique_invoice_product"),
        ]

    def __str__(self):
        return f"{self.product} × {self.quantity}"

    @property
    def line_total(self):
        return Decimal(self.quantity) * self.unit_price
