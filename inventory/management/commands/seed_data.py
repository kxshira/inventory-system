"""داده اولیه: کاربر مدیر، سه انبار، کالا و موجودی، یک انتقال و یک فاکتور.

اجرا:  python manage.py seed_data
اگر داده قبلاً ساخته شده باشد دوباره ساخته نمی‌شود (idempotent).
"""
from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from inventory import services
from inventory.models import Category, Invoice, Product, Warehouse

ADMIN_USERNAME = "admin"
ADMIN_PASSWORD = "admin12345"

WAREHOUSES = [
    ("انبار مرکزی", "WH-01", "شهرک صنعتی، خیابان اول", "مسئول انبار مرکزی"),
    ("انبار فروشگاه", "WH-02", "خیابان اصلی، پلاک ۱۲", "مسئول فروشگاه"),
    ("انبار پشتیبان", "WH-03", "جاده کمربندی، انبار شماره ۳", "مسئول انبار پشتیبان"),
]

# (دسته, نام, کد, واحد, قیمت خرید, قیمت فروش, حداقل موجودی, موجودی در انبارها)
CATALOGUE = [
    ("لوازم الکترونیکی", "هدفون بی‌سیم", "EL-100", "عدد", 850000, 1200000, 10, [40, 15, 0]),
    ("لوازم الکترونیکی", "ماوس گیمینگ", "EL-101", "عدد", 620000, 890000, 8, [25, 10, 5]),
    ("لوازم الکترونیکی", "کیبورد مکانیکی", "EL-102", "عدد", 1450000, 1980000, 5, [12, 4, 0]),
    ("لوازم الکترونیکی", "کابل HDMI دو متری", "EL-103", "عدد", 180000, 260000, 20, [60, 30, 20]),
    ("لوازم اداری", "کاغذ A4 (بسته ۵۰۰ برگ)", "OF-200", "بسته", 210000, 275000, 15, [50, 20, 0]),
    ("لوازم اداری", "خودکار آبی (بسته ۱۰ عددی)", "OF-201", "بسته", 45000, 68000, 10, [8, 6, 0]),
    ("لوازم اداری", "زونکن اداری", "OF-202", "عدد", 95000, 140000, 10, [30, 0, 12]),
    ("مواد مصرفی", "تونر پرینتر لیزری", "CS-300", "عدد", 780000, 1050000, 4, [9, 3, 0]),
    ("مواد مصرفی", "باتری قلمی (بسته ۴ عددی)", "CS-301", "بسته", 72000, 98000, 12, [45, 25, 10]),
    ("مواد مصرفی", "چسب نواری پهن", "CS-302", "حلقه", 38000, 55000, 10, [5, 2, 0]),
]


class Command(BaseCommand):
    help = "ساخت کاربر و داده اولیه سامانه انبارداری (فقط یک بار)."

    @transaction.atomic
    def handle(self, *args, **options):
        user_model = get_user_model()
        user, created = user_model.objects.get_or_create(
            username=ADMIN_USERNAME,
            defaults={"is_staff": True, "is_superuser": True,
                      "first_name": "مدیر سامانه"},
        )
        if created:
            user.set_password(ADMIN_PASSWORD)
            user.save()
            self.stdout.write(f"مدیر سامانه ساخته شد: {ADMIN_USERNAME} / {ADMIN_PASSWORD}")

        if Product.objects.exists():
            self.stdout.write("داده اولیه از قبل وجود دارد؛ چیزی ساخته نشد.")
            return

        warehouses = [
            Warehouse.objects.create(name=name, code=code, address=address,
                                     manager=manager)
            for name, code, address, manager in WAREHOUSES
        ]
        products = {}
        for (category_name, name, sku, unit, buy, sell, min_stock,
             quantities) in CATALOGUE:
            category, _ = Category.objects.get_or_create(name=category_name)
            product = Product.objects.create(
                name=name, sku=sku, category=category, unit=unit,
                purchase_price=Decimal(buy), sale_price=Decimal(sell),
                min_stock=min_stock,
            )
            products[sku] = product
            for warehouse, quantity in zip(warehouses, quantities):
                if quantity:
                    services.set_initial_stock(
                        product=product, warehouse=warehouse,
                        quantity=quantity, user=user)

        today = timezone.localdate()
        services.create_transfer(
            source=warehouses[0], destination=warehouses[1],
            date=today - timedelta(days=2),
            note="تأمین موجودی فروشگاه",
            items=[(products["EL-100"], 5), (products["OF-200"], 10)],
            user=user,
        )

        invoice = Invoice.objects.create(
            invoice_type=Invoice.Type.SALE, party_name="شرکت بازرگانی پارس",
            party_phone="09120000000", warehouse=warehouses[1],
            date=today - timedelta(days=1), discount_percent=Decimal("5"),
            tax_percent=Decimal("10"), created_by=user,
            note="",
        )
        invoice.items.create(product=products["EL-100"], quantity=2,
                             unit_price=products["EL-100"].sale_price)
        invoice.items.create(product=products["EL-103"], quantity=3,
                             unit_price=products["EL-103"].sale_price)
        services.issue_invoice(invoice, user=user)

        self.stdout.write(self.style.SUCCESS(
            "داده اولیه آماده است: ۳ انبار، ۱۰ کالا، یک انتقال و یک فاکتور فروش."))
