"""مدیریت پویای متن، ایموجی پرمیوم (Custom Emoji) و رنگ دکمه‌های ربات.

تمام تنظیمات در جدول settings دیتابیس ذخیره می‌شوند و به‌صورت آنی
بدون نیاز به ریستارت ربات روی دکمه‌ها اعمال می‌شوند.
"""

from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import Any

from aiogram.types import InlineKeyboardButton, KeyboardButton

logger = logging.getLogger("roobah_market.buttons")

SUPPORTED_STYLES: tuple[tuple[str, str], ...] = (
    ("", "⚪ پیش‌فرض (بدون رنگ)"),
    ("primary", "🔵 آبی (primary)"),
    ("success", "🟢 سبز (success)"),
    ("danger", "🔴 قرمز (danger)"),
)

_STYLE_LABELS = {code: label for code, label in SUPPORTED_STYLES}


@dataclass(frozen=True)
class ButtonMeta:
    """تعریف پایه هر دکمه قابل ویرایش."""

    key: str
    title: str
    default_text: str
    default_style: str = ""
    is_reply: bool = False


BUTTON_CATALOG: tuple[ButtonMeta, ...] = (
    ButtonMeta("btn_shop", "دکمه فروشگاه (منوی اصلی)", "🛒 فروشگاه محصولات", "primary", is_reply=True),
    ButtonMeta("btn_orders", "دکمه سفارش‌های من (منوی اصلی)", "📦 سفارش‌های من", "", is_reply=True),
    ButtonMeta("btn_wallet", "دکمه کیف پول (منوی اصلی)", "💳 کیف پول / حساب کاربری", "", is_reply=True),
    ButtonMeta("btn_support", "دکمه پشتیبانی (منوی اصلی)", "🎧 پشتیبانی", "", is_reply=True),
    ButtonMeta("btn_buy", "دکمه خرید محصول", "🛍 خرید محصول", "success", is_reply=False),
    ButtonMeta("btn_apply_discount", "دکمه اعمال کد تخفیف", "🎟 اعمال کد تخفیف", "primary", is_reply=False),
    ButtonMeta("btn_cancel_order", "دکمه لغو سفارش", "❌ لغو سفارش", "danger", is_reply=False),
    ButtonMeta("btn_out_of_stock", "دکمه محصول ناموجود", "🚫 ناموجود", "", is_reply=False),
)

_META_MAP: dict[str, ButtonMeta] = {m.key: m for m in BUTTON_CATALOG}

# کش سریع در حافظه (همگام با جدول settings)
_RUNTIME_BUTTONS: dict[str, dict[str, str]] = {}

_HAS_INLINE_EMOJI = "icon_custom_emoji_id" in getattr(InlineKeyboardButton, "model_fields", {})
_HAS_INLINE_STYLE = "style" in getattr(InlineKeyboardButton, "model_fields", {})
_HAS_REPLY_EMOJI = "icon_custom_emoji_id" in getattr(KeyboardButton, "model_fields", {})
_HAS_REPLY_STYLE = "style" in getattr(KeyboardButton, "model_fields", {})


def get_style_label(style: str) -> str:
    return _STYLE_LABELS.get(style, "⚪ پیش‌فرض")


def get_button_meta(key: str) -> ButtonMeta | None:
    return _META_MAP.get(key)


def get_button_config(key: str) -> dict[str, str]:
    """دریافت تنظیم فعلی یک دکمه (متن، ایموجی پرمیوم، رنگ)."""
    meta = _META_MAP.get(key)
    default_text = meta.default_text if meta else key
    default_style = meta.default_style if meta else ""
    current = _RUNTIME_BUTTONS.get(key, {})
    return {
        "text": current.get("text") or default_text,
        "emoji_id": current.get("emoji_id") or "",
        "style": current.get("style", default_style),
    }


def get_button_text(key: str) -> str:
    """متن فعلی یک دکمه بر اساس تنظیمات ادمین."""
    return get_button_config(key)["text"]


def is_reply_button_match(key: str, incoming_text: str | None) -> bool:
    """تطبیق متن پیام با متن فعلی یا متن پیش‌فرض دکمه منوی اصلی."""
    if not incoming_text:
        return False
    cleaned = incoming_text.strip()
    meta = _META_MAP.get(key)
    if meta is None:
        return False
    return cleaned == get_button_text(key) or cleaned == meta.default_text


def set_button_config_in_memory(
    key: str,
    text: str | None = None,
    emoji_id: str | None = None,
    style: str | None = None,
) -> dict[str, str]:
    """به‌روزرسانی فوری کش حافظه یک دکمه."""
    current = get_button_config(key)
    updated = {
        "text": text.strip() if text is not None and text.strip() else current["text"],
        "emoji_id": emoji_id.strip() if emoji_id is not None else current["emoji_id"],
        "style": style if style is not None else current["style"],
    }
    _RUNTIME_BUTTONS[key] = updated
    return updated


def reset_button_in_memory(key: str) -> dict[str, str]:
    """بازگرداندن تنظیمات یک دکمه به حالت پیش‌فرض."""
    _RUNTIME_BUTTONS.pop(key, None)
    return get_button_config(key)


def load_buttons_from_json(raw_json: str) -> None:
    """بارگذاری تنظیمات دکمه‌ها از رشته JSON ذخیره‌شده در دیتابیس."""
    _RUNTIME_BUTTONS.clear()
    if not raw_json or not raw_json.strip():
        return
    try:
        parsed = json.loads(raw_json)
        if not isinstance(parsed, dict):
            return
        for key, value in parsed.items():
            if key in _META_MAP and isinstance(value, dict):
                _RUNTIME_BUTTONS[key] = {
                    "text": str(value.get("text") or _META_MAP[key].default_text),
                    "emoji_id": str(value.get("emoji_id") or ""),
                    "style": str(value.get("style") or ""),
                }
    except json.JSONDecodeError:
        logger.warning("فرمت JSON تنظیمات دکمه‌ها نامعتبر بود؛ مقادیر پیش‌فرض استفاده می‌شوند.")


def dump_buttons_to_json() -> str:
    """تبدیل تنظیمات سفارشی دکمه‌ها به JSON برای ذخیره در دیتابیس."""
    return json.dumps(_RUNTIME_BUTTONS, ensure_ascii=False)


def build_inline_button(
    text: str,
    callback_data: str | None = None,
    url: str | None = None,
    button_key: str | None = None,
    style: str = "",
    emoji_id: str = "",
) -> InlineKeyboardButton:
    """ساخت ایمن دکمه شیشه‌ای با پشتیبانی از ایموجی پرمیوم و رنگ دکمه."""
    final_text = text
    final_style = style
    final_emoji = emoji_id

    if button_key:
        cfg = get_button_config(button_key)
        final_text = cfg["text"]
        final_style = cfg["style"] if not style else style
        final_emoji = cfg["emoji_id"] if not emoji_id else emoji_id

    kwargs: dict[str, Any] = {"text": final_text}
    if callback_data is not None:
        kwargs["callback_data"] = callback_data
    if url is not None:
        kwargs["url"] = url
    if final_emoji and _HAS_INLINE_EMOJI:
        kwargs["icon_custom_emoji_id"] = final_emoji
    if final_style and _HAS_INLINE_STYLE:
        kwargs["style"] = final_style

    try:
        return InlineKeyboardButton(**kwargs)
    except Exception:
        # بازگشت امن در صورت پشتیبانی نکردن نسخه قدیمی تلگرام/aiogram
        kwargs.pop("icon_custom_emoji_id", None)
        kwargs.pop("style", None)
        return InlineKeyboardButton(**kwargs)


def build_reply_button(button_key: str) -> KeyboardButton:
    """ساخت ایمن دکمه کیبورد اصلی با پشتیبانی از متن سفارشی، ایموجی پرمیوم و رنگ."""
    cfg = get_button_config(button_key)
    kwargs: dict[str, Any] = {"text": cfg["text"]}
    if cfg["emoji_id"] and _HAS_REPLY_EMOJI:
        kwargs["icon_custom_emoji_id"] = cfg["emoji_id"]
    if cfg["style"] and _HAS_REPLY_STYLE:
        kwargs["style"] = cfg["style"]

    try:
        return KeyboardButton(**kwargs)
    except Exception:
        kwargs.pop("icon_custom_emoji_id", None)
        kwargs.pop("style", None)
        return KeyboardButton(**kwargs)
