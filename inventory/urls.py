from django.urls import path

from . import views

urlpatterns = [
    path("", views.dashboard, name="dashboard"),
    # کالا و دسته‌بندی
    path("products/", views.product_list, name="product_list"),
    path("products/new/", views.product_create, name="product_create"),
    path("products/<int:pk>/", views.product_detail, name="product_detail"),
    path("products/<int:pk>/edit/", views.product_update, name="product_update"),
    path("products/<int:pk>/delete/", views.product_delete, name="product_delete"),
    path("categories/", views.category_list, name="category_list"),
    path("categories/new/", views.category_create, name="category_create"),
    path("categories/<int:pk>/edit/", views.category_update, name="category_update"),
    path("categories/<int:pk>/delete/", views.category_delete, name="category_delete"),
    # انبار و موجودی
    path("warehouses/", views.warehouse_list, name="warehouse_list"),
    path("warehouses/new/", views.warehouse_create, name="warehouse_create"),
    path("warehouses/<int:pk>/", views.warehouse_detail, name="warehouse_detail"),
    path("warehouses/<int:pk>/edit/", views.warehouse_update, name="warehouse_update"),
    path("warehouses/<int:pk>/delete/", views.warehouse_delete, name="warehouse_delete"),
    path("stock/", views.stock_list, name="stock_list"),
    path("stock/initial/", views.initial_stock, name="initial_stock"),
    path("stock/adjust/", views.stock_adjust, name="stock_adjust"),
    # انتقال بین انبار
    path("transfers/", views.transfer_list, name="transfer_list"),
    path("transfers/new/", views.transfer_create, name="transfer_create"),
    path("transfers/<int:pk>/", views.transfer_detail, name="transfer_detail"),
    # فاکتور
    path("invoices/", views.invoice_list, name="invoice_list"),
    path("invoices/new/", views.invoice_create, name="invoice_create"),
    path("invoices/new/purchase/", views.invoice_create,
         {"invoice_type": "purchase"}, name="purchase_invoice_create"),
    path("invoices/<int:pk>/", views.invoice_detail, name="invoice_detail"),
    path("invoices/<int:pk>/print/", views.invoice_print, name="invoice_print"),
    path("invoices/<int:pk>/edit/", views.invoice_update, name="invoice_update"),
    path("invoices/<int:pk>/delete/", views.invoice_delete, name="invoice_delete"),
    path("invoices/<int:pk>/issue/", views.invoice_issue, name="invoice_issue"),
    path("invoices/<int:pk>/pay/", views.invoice_pay, name="invoice_pay"),
    path("invoices/<int:pk>/cancel/", views.invoice_cancel, name="invoice_cancel"),
    # کاردکس و گزارش‌ها
    path("movements/", views.movement_list, name="movement_list"),
    path("reports/", views.reports, name="reports"),
    path("export/products.xlsx", views.export_products, name="export_products"),
    path("export/stock.xlsx", views.export_stock, name="export_stock"),
    path("export/invoices.xlsx", views.export_invoices, name="export_invoices"),
    path("export/movements.xlsx", views.export_movements, name="export_movements"),
    path("export/transfers.xlsx", views.export_transfers, name="export_transfers"),
    # اعلامیه قیمت
    path("price-list/", views.price_list, name="price_list"),
    path("export/price-list.xlsx", views.export_price_list,
         name="export_price_list"),
]
