"""اعتبارسنجی ورودی‌های کاربر در فرآیند خرید (آیدی تلگرام و ایمیل)."""

from __future__ import annotations

import re

# قانون رسمی تلگرام: ۵ تا ۳۲ کاراکتر، شروع با حرف انگلیسی، شامل حروف، اعداد و زیرخط
_USERNAME_REGEX = re.compile(r"^[A-Za-z][A-Za-z0-9_]{4,31}$")

# الگوی استاندارد ایمیل
_EMAIL_REGEX = re.compile(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$")


def validate_telegram_username(raw_value: str) -> str | None:
    """اعتبارسنجی آیدی تلگرام و بازگرداندن قالب استاندارد با @."""
    cleaned = raw_value.strip()
    if cleaned.startswith("@"):
        cleaned = cleaned[1:]
    if not _USERNAME_REGEX.match(cleaned):
        return None
    return f"@{cleaned}"


def validate_email(raw_value: str) -> str | None:
    """اعتبارسنجی آدرس ایمیل و بازگرداندن نسخه استاندارد با حروف کوچک."""
    cleaned = raw_value.strip().lower()
    if not _EMAIL_REGEX.match(cleaned):
        return None
    return cleaned
