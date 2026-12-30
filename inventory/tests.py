"""آزمون‌های سامانه انبارداری: احراز هویت، کالا، انتقال، فاکتور و خروجی اکسل."""
import io
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from . import services
from .models import (
    Category, Invoice, Product, ProductAttribute, Stock, StockMovement,
    Transfer, Warehouse,
)


class InventoryBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = get_user_model().objects.create_user(
            username="admin", password="admin12345", is_staff=True, is_superuser=True)
        cls.category = Category.objects.create(name="الکترونیکی")
        cls.w1 = Warehouse.objects.create(name="انبار مرکزی", code="WH-01")
        cls.w2 = Warehouse.objects.create(name="انبار فروشگاه", code="WH-02")
        cls.product = Product.objects.create(
            name="هدفون", sku="EL-1", category=cls.category, unit="عدد",
            purchase_price=Decimal("800000"), sale_price=Decimal("1000000"),
            min_stock=5)
        cls.product2 = Product.objects.create(
            name="ماوس", sku="EL-2", category=cls.category, unit="عدد",
            purchase_price=Decimal("500000"), sale_price=Decimal("700000"),
            min_stock=2)
        services.set_initial_stock(product=cls.product, warehouse=cls.w1,
                                   quantity=20, user=cls.user)
        services.set_initial_stock(product=cls.product2, warehouse=cls.w1,
                                   quantity=10, user=cls.user)

    def setUp(self):
        self.client.force_login(self.user)

    def stock_qty(self, product, warehouse):
        stock = Stock.objects.filter(product=product, warehouse=warehouse).first()
        return stock.quantity if stock else 0


class AuthAndProductTests(InventoryBase):
    def test_pages_require_login(self):
        self.client.logout()
        for name in ["dashboard", "product_list", "warehouse_list", "stock_list",
                     "transfer_list", "invoice_list", "movement_list", "reports"]:
            response = self.client.get(reverse(name))
            self.assertEqual(response.status_code, 302, name)
            self.assertIn("/login/", response.url)

    def test_login_page_and_login_flow(self):
        self.client.logout()
        self.assertEqual(self.client.get(reverse("login")).status_code, 200)
        response = self.client.post(reverse("login"), {
            "username": "admin", "password": "admin12345"})
        self.assertRedirects(response, reverse("dashboard"))

    def test_product_crud_and_search(self):
        response = self.client.post(reverse("product_create"), {
            "name": "کیبورد", "sku": "EL-3", "category": self.category.pk,
            "unit": "عدد", "purchase_price": "900000", "sale_price": "1200000",
            "min_stock": "3", "description": "", "is_active": "on", "attributes-TOTAL_FORMS": "0", "attributes-INITIAL_FORMS": "0",
            "attributes-MIN_NUM_FORMS": "0", "attributes-MAX_NUM_FORMS": "1000", })
        product = Product.objects.get(sku="EL-3")
        self.assertRedirects(response, product.get_absolute_url())
        self.assertContains(self.client.get(
            reverse("product_list"), {"q": "کیبورد"}), "کیبورد")
        self.assertNotContains(self.client.get(
            reverse("product_list"), {"q": "ناموجود"}), "کیبورد")
        self.client.post(reverse("product_update", args=[product.pk]), {
            "name": "کیبورد مکانیکی", "sku": "EL-3", "category": self.category.pk,
            "unit": "عدد", "purchase_price": "950000", "sale_price": "1300000",
            "min_stock": "3", "description": "", "is_active": "on", "attributes-TOTAL_FORMS": "0", "attributes-INITIAL_FORMS": "0",
            "attributes-MIN_NUM_FORMS": "0", "attributes-MAX_NUM_FORMS": "1000", })
        product.refresh_from_db()
        self.assertEqual(product.name, "کیبورد مکانیکی")
        self.client.post(reverse("product_delete", args=[product.pk]))
        self.assertFalse(Product.objects.filter(sku="EL-3").exists())

    def test_duplicate_sku_rejected(self):
        response = self.client.post(reverse("product_create"), {
            "name": "تکراری", "sku": "EL-1", "category": self.category.pk,
            "unit": "عدد", "purchase_price": "1", "sale_price": "2",
            "min_stock": "0", "description": "", "is_active": "on", "attributes-TOTAL_FORMS": "0", "attributes-INITIAL_FORMS": "0",
            "attributes-MIN_NUM_FORMS": "0", "attributes-MAX_NUM_FORMS": "1000", })
        self.assertEqual(response.status_code, 200)  # فرم با خطا برمی‌گردد
        self.assertEqual(Product.objects.filter(sku="EL-1").count(), 1)

    def test_category_and_warehouse_crud(self):
        self.client.post(reverse("category_create"),
                         {"name": "اداری", "description": ""})
        self.assertTrue(Category.objects.filter(name="اداری").exists())
        response = self.client.post(reverse("warehouse_create"), {
            "name": "انبار سوم", "code": "WH-03", "address": "تهران",
            "manager": "مسئول", "is_active": "on"})
        warehouse = Warehouse.objects.get(code="WH-03")
        self.assertRedirects(response, warehouse.get_absolute_url())
        self.assertContains(self.client.get(
            warehouse.get_absolute_url()), "انبار سوم")

    def test_dashboard_and_stock_pages_render(self):
        for name in ["dashboard", "stock_list", "movement_list", "reports",
                     "warehouse_list", "category_list"]:
            self.assertEqual(self.client.get(reverse(name)).status_code, 200, name)
        self.assertContains(self.client.get(reverse("stock_list")), "هدفون")


class TransferTests(InventoryBase):
    def test_transfer_moves_stock_and_writes_ledger(self):
        transfer = services.create_transfer(
            source=self.w1, destination=self.w2, date=timezone.localdate(),
            note="", items=[(self.product, 6), (self.product2, 4)], user=self.user)
        self.assertEqual(transfer.number, f"TRF-{1000 + transfer.pk}")
        self.assertEqual(self.stock_qty(self.product, self.w1), 14)
        self.assertEqual(self.stock_qty(self.product, self.w2), 6)
        self.assertEqual(self.stock_qty(self.product2, self.w2), 4)
        movements = StockMovement.objects.filter(reference=transfer.number)
        self.assertEqual(movements.count(), 4)
        self.assertEqual(
            movements.filter(movement_type="transfer_out").count(), 2)
        self.assertEqual(
            movements.filter(movement_type="transfer_in").count(), 2)

    def test_transfer_insufficient_stock_rejected_without_side_effects(self):
        before = StockMovement.objects.count()
        with self.assertRaises(ValidationError):
            services.create_transfer(
                source=self.w1, destination=self.w2, date=timezone.localdate(),
                note="", items=[(self.product, 5), (self.product2, 999)],
                user=self.user)
        # هیچ تغییری نباید اعمال شده باشد (تراکنش اتمیک)
        self.assertEqual(self.stock_qty(self.product, self.w1), 20)
        self.assertEqual(self.stock_qty(self.product, self.w2), 0)
        self.assertEqual(Transfer.objects.count(), 0)
        self.assertEqual(StockMovement.objects.count(), before)

    def test_transfer_same_warehouse_rejected(self):
        with self.assertRaises(ValidationError):
            services.create_transfer(
                source=self.w1, destination=self.w1, date=timezone.localdate(),
                note="", items=[(self.product, 1)], user=self.user)

    def test_transfer_via_ui(self):
        response = self.client.post(reverse("transfer_create"), {
            "source": self.w1.pk, "destination": self.w2.pk,
            "date": timezone.localdate().isoformat(), "note": "تأمین فروشگاه",
            "items-TOTAL_FORMS": "3", "items-INITIAL_FORMS": "0",
            "items-MIN_NUM_FORMS": "1", "items-MAX_NUM_FORMS": "1000",
            "items-0-product": self.product.pk, "items-0-quantity": "3",
            "items-1-product": "", "items-1-quantity": "",
            "items-2-product": "", "items-2-quantity": "",
        })
        transfer = Transfer.objects.get()
        self.assertRedirects(response, transfer.get_absolute_url())
        self.assertEqual(self.stock_qty(self.product, self.w2), 3)
        self.assertContains(self.client.get(
            transfer.get_absolute_url()), transfer.number)

    def test_transfer_ui_insufficient_stock_shows_error(self):
        response = self.client.post(reverse("transfer_create"), {
            "source": self.w2.pk, "destination": self.w1.pk,
            "date": timezone.localdate().isoformat(), "note": "",
            "items-TOTAL_FORMS": "1", "items-INITIAL_FORMS": "0",
            "items-MIN_NUM_FORMS": "1", "items-MAX_NUM_FORMS": "1000",
            "items-0-product": self.product.pk, "items-0-quantity": "5",
        })
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "کافی نیست")
        self.assertEqual(Transfer.objects.count(), 0)


class InvoiceTests(InventoryBase):
    def make_invoice(self, **kwargs):
        invoice = Invoice.objects.create(
            party_name="مشتری", warehouse=self.w1, date=timezone.localdate(),
            discount_percent=Decimal("10"), tax_percent=Decimal("10"),
            created_by=self.user, **kwargs)
        invoice.items.create(product=self.product, quantity=2,
                             unit_price=Decimal("1000000"))
        invoice.items.create(product=self.product2, quantity=1,
                             unit_price=Decimal("700000"))
        return invoice

    def test_invoice_totals_discount_tax(self):
        invoice = self.make_invoice()
        self.assertEqual(invoice.subtotal, Decimal("2700000"))
        self.assertEqual(invoice.discount_amount, Decimal("270000"))
        self.assertEqual(invoice.tax_amount, Decimal("243000"))
        self.assertEqual(invoice.grand_total, Decimal("2673000"))

    def test_issue_deducts_stock_and_cancel_restores(self):
        invoice = self.make_invoice()
        services.issue_invoice(invoice, user=self.user)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, Invoice.Status.ISSUED)
        self.assertTrue(invoice.number.startswith("INV-"))
        self.assertEqual(self.stock_qty(self.product, self.w1), 18)
        self.assertEqual(self.stock_qty(self.product2, self.w1), 9)
        self.assertEqual(StockMovement.objects.filter(
            reference=invoice.number, movement_type="sale_out").count(), 2)
        services.mark_invoice_paid(invoice)
        services.cancel_invoice(invoice, user=self.user)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, Invoice.Status.CANCELLED)
        self.assertEqual(self.stock_qty(self.product, self.w1), 20)
        self.assertEqual(self.stock_qty(self.product2, self.w1), 10)

    def test_issue_insufficient_stock_rejected(self):
        invoice = Invoice.objects.create(
            party_name="مشتری", warehouse=self.w2, date=timezone.localdate())
        invoice.items.create(product=self.product, quantity=1,
                             unit_price=Decimal("1000000"))
        with self.assertRaises(ValidationError):
            services.issue_invoice(invoice, user=self.user)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, Invoice.Status.DRAFT)
        self.assertEqual(self.stock_qty(self.product, self.w1), 20)

    def test_purchase_invoice_adds_stock(self):
        invoice = Invoice.objects.create(
            invoice_type=Invoice.Type.PURCHASE, party_name="تأمین‌کننده",
            warehouse=self.w2, date=timezone.localdate())
        invoice.items.create(product=self.product, quantity=7,
                             unit_price=Decimal("800000"))
        services.issue_invoice(invoice, user=self.user)
        self.assertEqual(self.stock_qty(self.product, self.w2), 7)
        services.cancel_invoice(invoice, user=self.user)
        self.assertEqual(self.stock_qty(self.product, self.w2), 0)

    def test_invoice_via_ui_issue_and_print(self):
        response = self.client.post(reverse("invoice_create"), {
            "party_name": "شرکت پارس", "party_phone": "0912", "party_address": "",
            "warehouse": self.w1.pk, "date": timezone.localdate().isoformat(),
            "discount_percent": "0", "tax_percent": "10", "note": "",
            "action": "issue",
            "items-TOTAL_FORMS": "2", "items-INITIAL_FORMS": "0",
            "items-MIN_NUM_FORMS": "1", "items-MAX_NUM_FORMS": "1000",
            "items-0-product": self.product.pk, "items-0-quantity": "2",
            "items-0-unit_price": "",  # قیمت پیش‌فرض فروش
            "items-1-product": "", "items-1-quantity": "", "items-1-unit_price": "",
        })
        invoice = Invoice.objects.get()
        self.assertRedirects(response, invoice.get_absolute_url())
        self.assertEqual(invoice.status, Invoice.Status.ISSUED)
        self.assertEqual(invoice.items.get().unit_price, Decimal("1000000"))
        self.assertEqual(self.stock_qty(self.product, self.w1), 18)
        print_page = self.client.get(reverse("invoice_print", args=[invoice.pk]))
        self.assertContains(print_page, invoice.number)
        self.assertContains(print_page, "شرکت پارس")
        # ابطال از رابط کاربری موجودی را برمی‌گرداند
        self.client.post(reverse("invoice_cancel", args=[invoice.pk]))
        self.assertEqual(self.stock_qty(self.product, self.w1), 20)


class ExcelExportTests(InventoryBase):
    def assert_xlsx(self, url_name, expected_header, expected_value=None):
        response = self.client.get(reverse(url_name))
        self.assertEqual(response.status_code, 200, url_name)
        self.assertEqual(
            response["Content-Type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        workbook = load_workbook(io.BytesIO(response.content))
        sheet = workbook.active
        headers = [cell.value for cell in sheet[1]]
        self.assertIn(expected_header, headers)
        if expected_value is not None:
            values = [cell.value for row in sheet.iter_rows(min_row=2)
                      for cell in row]
            self.assertIn(expected_value, values)
        return sheet

    def test_all_exports_are_parseable_xlsx(self):
        self.assert_xlsx("export_products", "نام کالا", "هدفون")
        self.assert_xlsx("export_stock", "انبار", "انبار مرکزی")
        self.assert_xlsx("export_movements", "نوع گردش", "موجودی اولیه")
        services.create_transfer(
            source=self.w1, destination=self.w2, date=timezone.localdate(),
            note="", items=[(self.product, 2)], user=self.user)
        self.assert_xlsx("export_transfers", "شماره انتقال")
        invoice = Invoice.objects.create(
            party_name="مشتری اکسل", warehouse=self.w1,
            date=timezone.localdate())
        invoice.items.create(product=self.product, quantity=1,
                             unit_price=Decimal("1000000"))
        services.issue_invoice(invoice, user=self.user)
        self.assert_xlsx("export_invoices", "شماره فاکتور", "مشتری اکسل")

    def test_exports_require_login(self):
        self.client.logout()
        response = self.client.get(reverse("export_products"))
        self.assertEqual(response.status_code, 302)


class StockAdjustmentTests(InventoryBase):
    def test_manual_adjustment_and_ledger(self):
        services.manual_adjustment(product=self.product, warehouse=self.w1,
                                   delta=-3, note="ضایعات", user=self.user)
        self.assertEqual(self.stock_qty(self.product, self.w1), 17)
        movement = StockMovement.objects.latest("id")
        self.assertEqual(movement.movement_type, "adjustment")
        self.assertEqual(movement.balance_after, 17)
        with self.assertRaises(ValidationError):
            services.manual_adjustment(product=self.product, warehouse=self.w1,
                                       delta=-100, user=self.user)
        self.assertEqual(self.stock_qty(self.product, self.w1), 17)

    def test_low_stock_flag(self):
        self.assertFalse(self.product.is_low_stock)
        services.manual_adjustment(product=self.product, warehouse=self.w1,
                                   delta=-16, user=self.user)
        self.assertTrue(self.product.is_low_stock)


class AttributeAndPriceListTests(InventoryBase):
    """ویژگی کالا، کد کالا و اعلامیه قیمت (خواسته استاد)."""

    def _product_post(self, **extra):
        data = {
            "name": "اسپیکر", "sku": "EL-9", "category": self.category.pk,
            "unit": "عدد", "purchase_price": "400000", "sale_price": "650000",
            "min_stock": "2", "description": "", "is_active": "on",
            "attributes-TOTAL_FORMS": "3", "attributes-INITIAL_FORMS": "0",
            "attributes-MIN_NUM_FORMS": "0", "attributes-MAX_NUM_FORMS": "1000",
            "attributes-0-name": "رنگ", "attributes-0-value": "مشکی",
            "attributes-1-name": "گارانتی", "attributes-1-value": "۱۲ ماه",
            "attributes-2-name": "", "attributes-2-value": "",
        }
        data.update(extra)
        return data

    def test_product_attributes_via_form_and_detail(self):
        response = self.client.post(reverse("product_create"), self._product_post())
        product = Product.objects.get(sku="EL-9")
        self.assertRedirects(response, product.get_absolute_url())
        self.assertEqual(product.attributes.count(), 2)  # ردیف خالی نادیده گرفته شد
        self.assertEqual(product.attributes_summary, "رنگ: مشکی | گارانتی: ۱۲ ماه")
        detail = self.client.get(product.get_absolute_url())
        self.assertContains(detail, "ویژگی‌های کالا")
        self.assertContains(detail, "مشکی")
        self.assertContains(self.client.get(reverse("product_list")),
                            "رنگ: مشکی")

    def test_product_attribute_edit_and_delete_via_form(self):
        self.client.post(reverse("product_create"), self._product_post())
        product = Product.objects.get(sku="EL-9")
        color, warranty = list(product.attributes.all())
        data = self._product_post(**{
            "attributes-TOTAL_FORMS": "3", "attributes-INITIAL_FORMS": "2",
            "attributes-0-id": color.pk, "attributes-0-value": "سفید",
            "attributes-1-id": warranty.pk, "attributes-1-DELETE": "on",
            "attributes-2-name": "توان", "attributes-2-value": "۲۰ وات",
        })
        response = self.client.post(
            reverse("product_update", args=[product.pk]), data)
        self.assertRedirects(response, product.get_absolute_url())
        self.assertEqual(
            sorted(product.attributes.values_list("name", "value")),
            [("توان", "۲۰ وات"), ("رنگ", "سفید")])

    def test_product_code_search(self):
        response = self.client.get(reverse("product_list"), {"q": "EL-2"})
        self.assertContains(response, "ماوس")
        self.assertNotContains(response, "هدفون")

    def test_price_list_page(self):
        ProductAttribute.objects.create(
            product=self.product, name="رنگ", value="مشکی")
        inactive = Product.objects.create(
            name="کالای غیرفعال", sku="EL-99", sale_price=Decimal("1"),
            is_active=False)
        response = self.client.get(reverse("price_list"))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "اعلامیه قیمت")
        self.assertContains(response, "EL-1")          # کد کالا
        self.assertContains(response, "رنگ: مشکی")      # ویژگی‌ها
        self.assertContains(response, "۱٬۰۰۰٬۰۰۰")      # قیمت فروش
        self.assertNotContains(response, inactive.name)
        filtered = self.client.get(reverse("price_list"), {"q": "EL-2"})
        self.assertContains(filtered, "ماوس")
        self.assertNotContains(filtered, "هدفون")

    def test_price_list_and_products_excel_include_attributes(self):
        ProductAttribute.objects.create(
            product=self.product, name="گارانتی", value="۱۲ ماه")
        for url_name, header in [("export_price_list", "قیمت فروش (تومان)"),
                                 ("export_products", "ویژگی‌ها")]:
            response = self.client.get(reverse(url_name))
            self.assertEqual(response.status_code, 200, url_name)
            sheet = load_workbook(io.BytesIO(response.content)).active
            headers = [cell.value for cell in sheet[1]]
            self.assertIn("کد کالا", headers)
            self.assertIn(header, headers)
            values = [cell.value for row in sheet.iter_rows(min_row=2)
                      for cell in row]
            self.assertIn("EL-1", values)
            self.assertIn("گارانتی: ۱۲ ماه", values)

    def test_price_list_requires_login(self):
        self.client.logout()
        response = self.client.get(reverse("price_list"))
        self.assertEqual(response.status_code, 302)
        self.assertIn("/login/", response.url)


class DeleteRowButtonTests(InventoryBase):
    """حذف ردیف: هر ردیف اقلام (اولیه و افزوده‌شده با JS) دکمه حذف دارد."""

    def test_item_forms_render_delete_button_on_every_row(self):
        # rendered extra rows + 1 empty-form template row, each with a button
        # (items formsets: min_num=1 + extra=3; attributes: extra=3)
        for url_name, expected in [("transfer_create", 5),
                                   ("invoice_create", 5),
                                   ("purchase_invoice_create", 5),
                                   ("product_create", 4)]:
            response = self.client.get(reverse(url_name))
            self.assertEqual(response.status_code, 200, url_name)
            self.assertEqual(
                response.content.count(b"data-delete-row"), expected, url_name)

    def test_transfer_submit_after_row_removed_renumbered(self):
        # Simulate JS removing the middle row: remaining rows renumbered
        # 0..1 and TOTAL_FORMS decremented; submit must keep both items.
        response = self.client.post(reverse("transfer_create"), {
            "source": self.w1.pk, "destination": self.w2.pk,
            "date": timezone.localdate().isoformat(), "note": "",
            "items-TOTAL_FORMS": "2", "items-INITIAL_FORMS": "0",
            "items-MIN_NUM_FORMS": "1", "items-MAX_NUM_FORMS": "1000",
            "items-0-product": self.product.pk, "items-0-quantity": "2",
            "items-1-product": self.product2.pk, "items-1-quantity": "4",
        })
        transfer = Transfer.objects.get()
        self.assertRedirects(response, transfer.get_absolute_url())
        self.assertEqual(transfer.items.count(), 2)
        self.assertEqual(self.stock_qty(self.product, self.w2), 2)
        self.assertEqual(self.stock_qty(self.product2, self.w2), 4)


class QARegressionTests(InventoryBase):
    """رگرسیون باگ‌های QA سخت‌گیرانه پیش از تحویل."""

    def test_bad_filter_params_do_not_500(self):
        for url in ["/products/?category=abc", "/stock/?warehouse=abc",
                    "/movements/?warehouse=xyz", "/price-list/?category=1x"]:
            self.assertEqual(self.client.get(url).status_code, 200, url)

    def test_delete_product_with_draft_invoice_deactivates(self):
        product = Product.objects.create(
            name="پیش‌نویس", sku="EL-D", purchase_price=1, sale_price=2)
        invoice = Invoice.objects.create(
            party_name="x", warehouse=self.w1, date=timezone.localdate())
        invoice.items.create(product=product, quantity=1, unit_price=2)
        response = self.client.post(reverse("product_delete", args=[product.pk]))
        self.assertRedirects(response, reverse("product_list"))
        product.refresh_from_db()
        self.assertFalse(product.is_active)

    def test_delete_warehouse_with_draft_invoice_deactivates(self):
        warehouse = Warehouse.objects.create(name="موقت", code="WH-T")
        Invoice.objects.create(
            party_name="x", warehouse=warehouse, date=timezone.localdate())
        response = self.client.post(
            reverse("warehouse_delete", args=[warehouse.pk]))
        self.assertRedirects(response, reverse("warehouse_list"))
        warehouse.refresh_from_db()
        self.assertFalse(warehouse.is_active)

    def test_transfer_cannot_execute_twice(self):
        transfer = services.create_transfer(
            source=self.w1, destination=self.w2, date=timezone.localdate(),
            note="", items=[(self.product, 3)], user=self.user)
        self.assertTrue(transfer.executed)
        with self.assertRaises(ValidationError):
            services.execute_transfer(transfer, user=self.user)
        self.assertEqual(self.stock_qty(self.product, self.w1), 17)
        self.assertEqual(self.stock_qty(self.product, self.w2), 3)

    def test_initial_stock_cannot_be_registered_twice(self):
        with self.assertRaises(ValidationError):
            services.set_initial_stock(
                product=self.product, warehouse=self.w1, quantity=5,
                user=self.user)
        self.assertEqual(self.stock_qty(self.product, self.w1), 20)

    def test_huge_adjustment_rejected(self):
        response = self.client.post(reverse("stock_adjust"), {
            "product": self.product.pk, "warehouse": self.w1.pk,
            "delta": "999999999999", "note": ""})
        self.assertEqual(response.status_code, 200)
        self.assertEqual(self.stock_qty(self.product, self.w1), 20)
        with self.assertRaises(ValidationError):
            services.manual_adjustment(
                product=self.product, warehouse=self.w1,
                delta=2_000_000_000, user=self.user)

    def test_issue_invoice_inactive_warehouse_or_product_blocked(self):
        invoice = Invoice.objects.create(
            party_name="x", warehouse=self.w1, date=timezone.localdate())
        invoice.items.create(product=self.product, quantity=1,
                             unit_price=Decimal("1000000"))
        self.w1.is_active = False
        self.w1.save(update_fields=["is_active"])
        with self.assertRaises(ValidationError):
            services.issue_invoice(invoice, user=self.user)
        self.w1.is_active = True
        self.w1.save(update_fields=["is_active"])
        self.product.is_active = False
        self.product.save(update_fields=["is_active"])
        with self.assertRaises(ValidationError):
            services.issue_invoice(invoice, user=self.user)
        invoice.refresh_from_db()
        self.assertEqual(invoice.status, Invoice.Status.DRAFT)
        self.assertEqual(self.stock_qty(self.product, self.w1), 20)

    def test_xlsx_formula_injection_neutralized(self):
        Product.objects.create(
            name="=HYPERLINK(evil)", sku="=2+5",
            purchase_price=1, sale_price=2)
        response = self.client.get(reverse("export_products"))
        sheet = load_workbook(io.BytesIO(response.content)).active
        formulas = [c.value for row in sheet.iter_rows(min_row=2) for c in row
                    if c.data_type == "f"]
        self.assertEqual(formulas, [])

    def test_admin_cannot_delete_stock(self):
        stock = Stock.objects.get(product=self.product, warehouse=self.w1)
        self.client.post(f"/admin/inventory/stock/{stock.pk}/delete/",
                         {"post": "yes"})
        self.assertTrue(Stock.objects.filter(pk=stock.pk).exists())
