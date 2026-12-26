"""کیبورد ثابت منوی اصلی ربات (Reply Keyboard)."""

from __future__ import annotations

from aiogram.types import KeyboardButton, ReplyKeyboardMarkup

# ثابت‌های متن دکمه‌ها برای جلوگیری از خطای تایپی در هندلرها
BTN_SHOP = "🛒 فروشگاه محصولات"
BTN_ORDERS = "📦 سفارش‌های من"
BTN_WALLET = "💳 کیف پول / حساب کاربری"
BTN_SUPPORT = "🎧 پشتیبانی"


def get_main_menu_keyboard() -> ReplyKeyboardMarkup:
    """ساخت منوی اصلی فارسی و صمیمی با ۴ دکمه واضح."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [KeyboardButton(text=BTN_SHOP), KeyboardButton(text=BTN_ORDERS)],
            [KeyboardButton(text=BTN_WALLET), KeyboardButton(text=BTN_SUPPORT)],
        ],
        resize_keyboard=True,
        input_field_placeholder="از دکمه‌های پایین یکی را انتخاب کنید...",
    )
