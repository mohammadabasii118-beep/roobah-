"""کیبورد ثابت منوی اصلی ربات (پویا و قابل ویرایش از پنل مدیریت)."""

from __future__ import annotations

from aiogram.types import ReplyKeyboardMarkup

from utils.buttons import build_reply_button, get_button_text

# مقادیر مرجع (برای سازگاری)
BTN_SHOP = "🛒 فروشگاه محصولات"
BTN_ORDERS = "📦 سفارش‌های من"
BTN_WALLET = "💳 کیف پول / حساب کاربری"
BTN_SUPPORT = "🎧 پشتیبانی"


def get_main_menu_button_texts() -> set[str]:
    """مجموعه متن‌های فعلی و پیش‌فرض دکمه‌های منوی اصلی."""
    return {
        BTN_SHOP,
        BTN_ORDERS,
        BTN_WALLET,
        BTN_SUPPORT,
        get_button_text("btn_shop"),
        get_button_text("btn_orders"),
        get_button_text("btn_wallet"),
        get_button_text("btn_support"),
    }


def get_main_menu_keyboard() -> ReplyKeyboardMarkup:
    """ساخت منوی اصلی فارسی با متن، ایموجی پرمیوم و رنگ قابل ویرایش توسط ادمین."""
    return ReplyKeyboardMarkup(
        keyboard=[
            [build_reply_button("btn_shop"), build_reply_button("btn_orders")],
            [build_reply_button("btn_wallet"), build_reply_button("btn_support")],
        ],
        resize_keyboard=True,
        input_field_placeholder="از دکمه‌های پایین یکی را انتخاب کنید...",
    )
