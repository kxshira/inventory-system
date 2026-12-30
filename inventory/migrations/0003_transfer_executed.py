from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("inventory", "0002_productattribute"),
    ]

    operations = [
        # انتقال‌های موجود قبلاً اجرا شده‌اند؛ پیش‌فرض True برای ردیف‌های قدیمی
        migrations.AddField(
            model_name="transfer",
            name="executed",
            field=models.BooleanField(default=True, verbose_name="اجرا شده"),
        ),
        migrations.AlterField(
            model_name="transfer",
            name="executed",
            field=models.BooleanField(default=False, verbose_name="اجرا شده"),
        ),
    ]
