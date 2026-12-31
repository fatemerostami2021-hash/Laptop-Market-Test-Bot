"""What a seller can list, and the questions asked for each kind of item.

The category is stored inside Listing.fields, so no migration is needed; old listings are laptops.
"""
COMMON_START, COMMON_END = ["brand", "model"], ["price", "condition", "contact"]

# key: (button label, icon, extra questions, brands)
CATEGORIES = {
    "laptop": ("لپ‌تاپ", "💻", ["ram", "storage"], ["Lenovo", "HP", "Dell", "Asus", "Acer", "Apple", "MSI", "Samsung"]),
    "phone": ("گوشی", "📱", ["storage", "color", "battery", "registry"], ["Apple", "Samsung", "Xiaomi", "Huawei"]),
    "tablet": ("تبلت", "📲", ["storage", "color", "network"], ["Apple", "Samsung", "Xiaomi", "Lenovo"]),
    "watch": ("ساعت", "⌚", ["size", "color", "battery"], ["Apple", "Samsung", "Xiaomi", "Huawei"]),
    "accessory": ("لوازم جانبی", "🎧", ["kind", "compatible"], ["Apple", "Samsung", "Baseus", "McDodo", "Yesido"]),
}
LABELS = {"color": "رنگ", "battery": "سلامت باتری", "registry": "رجیستری", "network": "نوع اتصال",
          "size": "سایز", "kind": "نوع کالا", "compatible": "سازگار با"}
# questions answered with buttons; "other" still lets the seller type
CHOICES = {
    "battery": ["۱۰۰٪", "۹۰ تا ۹۹٪", "۸۰ تا ۸۹٪", "زیر ۸۰٪"],
    "registry": ["رجیستر شده", "رجیستر نشده"],
    "network": ["Wi-Fi", "Wi-Fi + سیم‌کارت"],
    "kind": ["شارژر", "کابل", "قاب", "هدفون", "محافظ صفحه", "پاوربانک"],
}
PHONE_STORAGE = ["64GB", "128GB", "256GB", "512GB", "1TB"]


def category_of(fields: dict) -> str:
    return fields.get("category", "laptop")


def field_order(fields: dict) -> list[str]:
    return COMMON_START + CATEGORIES[category_of(fields)][2] + COMMON_END


def specs(fields: dict) -> str:
    """The category's own answers in one line, for the web pages."""
    return " · ".join(str(fields[k]) for k in CATEGORIES[category_of(fields)][2] if fields.get(k))
