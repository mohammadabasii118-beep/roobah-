"""توابع قالب‌بندی اعداد، قیمت به تومان و برچسب‌های فارسی."""

from __future__ import annotations

import html

_ENGLISH_DIGITS = "0123456789"
_PERSIAN_DIGITS = "۰۱۲۳۴۵۶۷۸۹"
_DIGIT_TRANSLATION = str.maketrans(_ENGLISH_DIGITS, _PERSIAN_DIGITS)

PRODUCT_TYPE_LABELS: dict[str, str] = {
    "telegram_stars": "⭐️ استارز تلگرام",
    "telegram_premium": "💎 تلگرام پرمیوم",
    "subscription": "🔐 اشتراک دیجیتال",
    "account": "👤 اکانت آماده",
}

DELIVERY_MODE_LABELS: dict[str, str] = {
    "manual": "✋ تحویل دستی توسط ادمین",
    "auto_stock": "⚡ تحویل آنی از انبار اکانت/کد",
    "api_fragment": "🤖 تحویل خودکار (Fragment API)",
}

REQUIRED_INPUT_LABELS: dict[str, str] = {
    "username": "آیدی تلگرام (مثلاً @username)",
    "email": "آدرس ایمیل شخصی",
    "none": "بدون نیاز به ارسال اطلاعات (تحویل اکانت آماده)",
}

ORDER_STATUS_LABELS: dict[str, str] = {
    "pending_payment": "⏳ در انتظار پرداخت",
    "waiting_approval": "🕵️ در انتظار تأیید ادمین",
    "completed": "✅ تکمیل شده",
    "rejected": "❌ رد شده",
}


def to_persian_digits(value: str | int) -> str:
    """تبدیل ارقام انگلیسی به ارقام فارسی."""
    return str(value).translate(_DIGIT_TRANSLATION)


def format_toman(amount: int) -> str:
    """قالب‌بندی مبلغ عددی به تومان فارسی، مانند: ۱۵۰,۰۰۰ تومان."""
    formatted = f"{int(amount):,}"
    return f"{to_persian_digits(formatted)} تومان"


def escape_html(value: str) -> str:
    """ایمن‌سازی متن کاربر برای نمایش در حالت HTML تلگرام."""
    return html.escape(value, quote=True)
