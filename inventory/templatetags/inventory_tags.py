from django import template

register = template.Library()


@register.filter
def money(value):
    """1234567 -> «۱٬۲۳۴٬۵۶۷» با جداکننده هزارگان فارسی."""
    try:
        number = int(round(float(value or 0)))
    except (TypeError, ValueError):
        return value
    text = f"{number:,}".replace(",", "٬")
    return text.translate(str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹"))


@register.filter
def fa_number(value):
    return money(value)
