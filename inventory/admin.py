from django.contrib import admin

from .models import (
    Category, Invoice, InvoiceItem, Product, ProductAttribute, Stock,
    StockMovement,
    Transfer, TransferItem, Warehouse,
)


@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    list_display = ["name", "created_at"]
    search_fields = ["name"]


@admin.register(Warehouse)
class WarehouseAdmin(admin.ModelAdmin):
    list_display = ["name", "code", "manager", "is_active"]
    search_fields = ["name", "code", "manager"]
    list_filter = ["is_active"]


class ProductAttributeInline(admin.TabularInline):
    model = ProductAttribute
    extra = 1


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    inlines = [ProductAttributeInline]
    list_display = ["name", "sku", "category", "unit", "purchase_price",
                    "sale_price", "min_stock", "is_active"]
    search_fields = ["name", "sku"]
    list_filter = ["category", "is_active"]
    list_select_related = ["category"]


@admin.register(Stock)
class StockAdmin(admin.ModelAdmin):
    list_display = ["product", "warehouse", "quantity", "updated_at"]
    search_fields = ["product__name", "product__sku", "warehouse__name"]
    list_filter = ["warehouse"]
    list_select_related = ["product", "warehouse"]
    readonly_fields = ["quantity", "updated_at"]


@admin.register(StockMovement)
class StockMovementAdmin(admin.ModelAdmin):
    list_display = ["created_at", "product", "warehouse", "movement_type",
                    "quantity_delta", "balance_after", "reference", "created_by"]
    search_fields = ["product__name", "product__sku", "reference"]
    list_filter = ["movement_type", "warehouse"]
    list_select_related = ["product", "warehouse", "created_by"]
    readonly_fields = [f.name for f in StockMovement._meta.fields]


class TransferItemInline(admin.TabularInline):
    model = TransferItem
    extra = 0


@admin.register(Transfer)
class TransferAdmin(admin.ModelAdmin):
    list_display = ["number", "date", "source", "destination", "created_by"]
    search_fields = ["number"]
    list_filter = ["source", "destination"]
    inlines = [TransferItemInline]


class InvoiceItemInline(admin.TabularInline):
    model = InvoiceItem
    extra = 0


@admin.register(Invoice)
class InvoiceAdmin(admin.ModelAdmin):
    list_display = ["number", "invoice_type", "status", "party_name",
                    "warehouse", "date", "grand_total"]
    search_fields = ["number", "party_name"]
    list_filter = ["invoice_type", "status", "warehouse"]
    inlines = [InvoiceItemInline]
