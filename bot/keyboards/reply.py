"""کیبوردهای پایین صفحه (Reply Keyboards) — تمام بخش‌های کاربری و مدیریت بدون دکمه شیشه‌ای."""

from __future__ import annotations

from aiogram.types import ReplyKeyboardMarkup
from aiogram.utils.keyboard import ReplyKeyboardBuilder

from database.models import Category, DeliveryMode, DiscountCode, Order, Product, TopUpRequest
from utils.buttons import (
    BUTTON_CATALOG,
    SUPPORTED_STYLES,
    build_reply_button,
    get_button_config,
    get_button_text,
    make_reply_button,
)
from utils.formatting import format_toman, to_persian_digits

# ---------- ثابت‌های متن دکمه‌های عمومی و ناوبری ----------

BTN_SHOP = "🛒 فروشگاه محصولات"
BTN_ORDERS = "📦 سفارش‌های من"
BTN_WALLET = "💳 کیف پول / حساب کاربری"
BTN_SUPPORT = "🎧 پشتیبانی"

BTN_HOME = "🏠 منوی اصلی"
BTN_BACK_TO_CATS = "⬅️ بازگشت به دسته‌بندی‌ها"
BTN_BACK_TO_PRODS = "⬅️ بازگشت به محصولات"
BTN_BACK_TO_CHECKOUT = "↩️ بازگشت به پرداخت"
BTN_CANCEL = "❌ انصراف"
BTN_FORCE_JOIN_CHECK = "✅ عضو شدم (بررسی مجدد)"

# کیف پول
BTN_WALLET_TOPUP = "➕ شارژ کیف پول"
BTN_WALLET_REFERRAL = "🎁 دعوت از دوستان"
BTN_TOPUP_CUSTOM = "✏️ مبلغ دلخواه"

TOPUP_PRESET_MAP: dict[str, int] = {
    "۱۰۰,۰۰۰ تومان": 100_000,
    "۲۵۰,۰۰۰ تومان": 250_000,
    "۵۰۰,۰۰۰ تومان": 500_000,
    "۱,۰۰۰,۰۰۰ تومان": 1_000_000,
}

# پنل مدیریت
BTN_ADM_HOME = "🛡 پنل مدیریت"
BTN_ADM_ORDERS = "📥 سفارش‌های در انتظار"
BTN_ADM_TOPUPS = "💳 شارژهای در انتظار"
BTN_ADM_STATS = "📊 آمار ربات"
BTN_ADM_CURRENCY = "💱 تنظیم نرخ ارز"
BTN_ADM_CATALOG = "📦 محصولات و دسته‌ها"
BTN_ADM_STOCK = "📥 مدیریت انبار"
BTN_ADM_DISCOUNTS = "🎟 کدهای تخفیف"
BTN_ADM_BROADCAST = "📢 پیام همگانی"
BTN_ADM_BUTTONS = "🎨 ویرایش دکمه‌ها و ایموجی"
BTN_ADM_FORCE_JOIN = "📢 جوین اجباری کانال"
BTN_ADM_REFERRAL = "🎁 تنظیمات دعوت دوستان"
BTN_ADM_BACKUP = "💾 بکاپ فوری دیتابیس"
BTN_ADM_TO_SHOP = "🏠 بازگشت به فروشگاه"

# عملیات سفارش / شارژ در ادمین
BTN_ADM_APPROVE = "✅ تایید و تکمیل"
BTN_ADM_APPROVE_SKIP = "✅ تکمیل بدون پیام"
BTN_ADM_REJECT = "❌ رد کردن"
BTN_ADM_RETRY_API = "🔄 تلاش مجدد API"
BTN_ADM_MANUAL_COMPLETE = "✍️ تکمیل دستی"
BTN_ADM_FILL_STOCK = "📥 شارژ انبار این محصول"

# کاتالوگ
BTN_CAT_LIST = "📁 مدیریت دسته‌بندی‌ها"
BTN_CAT_ADD = "➕ افزودن دسته‌بندی"
BTN_PROD_LIST = "🛍 مدیریت محصولات"
BTN_PROD_ADD = "➕ افزودن محصول جدید"
BTN_TOGGLE_OFF = "🔴 غیرفعال کردن"
BTN_TOGGLE_ON = "🟢 فعال کردن"
BTN_DELETE = "🗑 حذف"
BTN_EDIT_NAME = "✏️ ویرایش نام"
BTN_EDIT_DESC = "📝 ویرایش توضیحات"
BTN_EDIT_PRICE = "💰 ویرایش قیمت"
BTN_EDIT_MODE = "🚚 تغییر حالت تحویل"
BTN_BACK = "⬅️ بازگشت"

# نرخ ارز و تخفیف
BTN_CURR_USD = "💵 تغییر نرخ دلار"
BTN_CURR_TON = "💎 تغییر نرخ تون (TON)"
BTN_CURR_MARGIN = "📈 تغییر درصد سود"
BTN_CURR_RECALC = "🔄 بازمحاسبه قیمت‌ها"
BTN_DISC_ADD = "➕ ایجاد کد تخفیف جدید"

# ویرایش دکمه‌ها
BTN_EDBTN_TEXT = "✏️ ویرایش متن"
BTN_EDBTN_STYLE = "🎨 تغییر رنگ دکمه"
BTN_EDBTN_EMOJI = "⭐️ تنظیم ایموجی پرمیوم"
BTN_EDBTN_CLEAR_EMOJI = "🧹 حذف ایموجی پرمیوم"
BTN_EDBTN_RESET = "🔄 بازگردانی پیش‌فرض"

# جوین اجباری و دعوت دوستان
BTN_FJ_ON = "🟢 روشن کردن جوین اجباری"
BTN_FJ_OFF = "🔴 خاموش کردن جوین اجباری"
BTN_FJ_CHANNEL = "📢 تنظیم آیدی کانال"
BTN_FJ_LINK = "🔗 تنظیم لینک عضویت"
BTN_REF_ON = "🟢 فعال کردن دعوت دوستان"
BTN_REF_OFF = "🔴 غیرفعال کردن دعوت دوستان"
BTN_REF_REWARD = "💰 تغییر مبلغ هدیه هر دعوت"

# انتخاب‌های ویزارد محصول
PRICING_CHOICE_MAP: dict[str, str] = {
    "💰 قیمت ثابت (تومان)": "fixed",
    "💵 دلاری (محاسبه خودکار USD)": "usd",
    "💎 تونی (محاسبه خودکار TON)": "ton",
}
PRODUCT_TYPE_CHOICE_MAP: dict[str, str] = {
    "⭐️ استارز تلگرام": "telegram_stars",
    "💎 تلگرام پرمیوم": "telegram_premium",
    "🔐 اشتراک دیجیتال": "subscription",
    "👤 اکانت آماده": "account",
}
REQ_INPUT_CHOICE_MAP: dict[str, str] = {
    "آیدی تلگرام (@username)": "username",
    "آدرس ایمیل شخصی": "email",
    "بدون نیاز به ورودی": "none",
}
DELIVERY_MODE_CHOICE_MAP: dict[str, str] = {
    "✋ تحویل دستی توسط ادمین": "manual",
    "⚡ تحویل آنی از انبار اکانت/کد": "auto_stock",
    "🤖 تحویل خودکار (Fragment API)": "api_fragment",
}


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


def _wrap(builder: ReplyKeyboardBuilder, placeholder: str = "از دکمه‌های پایین انتخاب کنید...") -> ReplyKeyboardMarkup:
    return builder.as_markup(resize_keyboard=True, input_field_placeholder=placeholder)


# ---------- کیبوردهای سمت کاربر ----------

def get_main_menu_keyboard() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(build_reply_button("btn_shop"), build_reply_button("btn_orders"))
    builder.row(build_reply_button("btn_wallet"), build_reply_button("btn_support"))
    return _wrap(builder)


def get_force_join_keyboard() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(make_reply_button(BTN_FORCE_JOIN_CHECK, style="success"))
    return _wrap(builder, "پس از عضویت در کانال، دکمه پایین را بزنید...")


def get_categories_keyboard(categories: list[Category]) -> tuple[ReplyKeyboardMarkup, dict[str, int]]:
    builder = ReplyKeyboardBuilder()
    mapping: dict[str, int] = {}
    for cat in categories:
        label = f"📁 {cat.name}"
        if label in mapping:
            label = f"📁 {cat.name} (#{to_persian_digits(cat.id)})"
        mapping[label] = cat.id
        builder.row(make_reply_button(label))
    builder.row(make_reply_button(BTN_HOME, style="primary"))
    return _wrap(builder), mapping


def get_products_keyboard(
    products: list[Product],
    stock_counts: dict[int, int] | None = None,
) -> tuple[ReplyKeyboardMarkup, dict[str, int]]:
    builder = ReplyKeyboardBuilder()
    stock_map = stock_counts or {}
    mapping: dict[str, int] = {}
    for product in products:
        price_label = format_toman(product.price_toman)
        if product.delivery_mode == DeliveryMode.AUTO_STOCK:
            qty = stock_map.get(product.id, 0)
            stock_tag = f" (موجود: {to_persian_digits(qty)})" if qty > 0 else " (ناموجود)"
        else:
            stock_tag = ""
        label = f"{product.name} — {price_label}{stock_tag}"
        if label in mapping:
            label = f"{product.name} (#{to_persian_digits(product.id)}) — {price_label}{stock_tag}"
        mapping[label] = product.id
        builder.row(make_reply_button(label))
    builder.row(make_reply_button(BTN_BACK_TO_CATS), make_reply_button(BTN_HOME, style="primary"))
    return _wrap(builder), mapping


def get_product_detail_keyboard(product: Product, available_stock: int | None = None) -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    is_out_of_stock = (
        product.delivery_mode == DeliveryMode.AUTO_STOCK
        and available_stock is not None
        and available_stock <= 0
    )
    if is_out_of_stock:
        builder.row(make_reply_button("🚫 ناموجود", button_key="btn_out_of_stock"))
    else:
        builder.row(make_reply_button("🛍 خرید محصول", button_key="btn_buy"))
    builder.row(make_reply_button(BTN_BACK_TO_PRODS), make_reply_button(BTN_HOME, style="primary"))
    return _wrap(builder)


def get_cancel_order_keyboard() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(make_reply_button("❌ لغو سفارش", button_key="btn_cancel_order"))
    return _wrap(builder)


def get_checkout_keyboard(
    has_discount: bool = False,
    can_pay_from_wallet: bool = False,
    wallet_balance: int = 0,
) -> tuple[ReplyKeyboardMarkup, str]:
    """بازگشت (کیبورد پایین پرداخت، متن دقیق دکمه پرداخت کیف پول در صورت نمایش)."""
    builder = ReplyKeyboardBuilder()
    wallet_pay_label = ""
    if can_pay_from_wallet:
        wallet_pay_label = f"💳 پرداخت فوری از کیف پول ({format_toman(wallet_balance)})"
        builder.row(make_reply_button(wallet_pay_label, style="success"))

    discount_cfg = get_button_config("btn_apply_discount")
    discount_text = "🎟 تغییر کد تخفیف" if has_discount else discount_cfg["text"]
    builder.row(
        make_reply_button(
            text=discount_text,
            style=discount_cfg["style"],
            emoji_id=discount_cfg["emoji_id"],
        )
    )
    builder.row(make_reply_button("❌ لغو سفارش", button_key="btn_cancel_order"))
    return _wrap(builder, "عکس فیش را ارسال کنید یا از دکمه‌ها استفاده نمایید..."), wallet_pay_label


def get_discount_input_keyboard() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(make_reply_button(BTN_BACK_TO_CHECKOUT))
    return _wrap(builder, "کد تخفیف خود را تایپ کنید...")


def get_wallet_menu_keyboard() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(
        make_reply_button(BTN_WALLET_TOPUP, style="success"),
        make_reply_button(BTN_WALLET_REFERRAL, style="primary"),
    )
    builder.row(make_reply_button(BTN_HOME))
    return _wrap(builder)


def get_topup_presets_keyboard() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(make_reply_button("۱۰۰,۰۰۰ تومان"), make_reply_button("۲۵۰,۰۰۰ تومان"))
    builder.row(make_reply_button("۵۰۰,۰۰۰ تومان"), make_reply_button("۱,۰۰۰,۰۰۰ تومان"))
    builder.row(make_reply_button(BTN_TOPUP_CUSTOM, style="primary"))
    builder.row(make_reply_button(BTN_CANCEL, style="danger"))
    return _wrap(builder)


def get_cancel_keyboard() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(make_reply_button(BTN_CANCEL, style="danger"))
    return _wrap(builder)


# ---------- کیبوردهای پنل مدیریت ----------

def get_admin_menu_keyboard(waiting_orders: int = 0, waiting_topups: int = 0) -> ReplyKeyboardMarkup:
    orders_label = (
        f"{BTN_ADM_ORDERS} ({to_persian_digits(waiting_orders)})"
        if waiting_orders > 0
        else BTN_ADM_ORDERS
    )
    topups_label = (
        f"{BTN_ADM_TOPUPS} ({to_persian_digits(waiting_topups)})"
        if waiting_topups > 0
        else BTN_ADM_TOPUPS
    )
    builder = ReplyKeyboardBuilder()
    builder.row(
        make_reply_button(orders_label, style="primary"),
        make_reply_button(topups_label, style="primary"),
    )
    builder.row(make_reply_button(BTN_ADM_STATS), make_reply_button(BTN_ADM_CURRENCY))
    builder.row(make_reply_button(BTN_ADM_CATALOG), make_reply_button(BTN_ADM_STOCK))
    builder.row(make_reply_button(BTN_ADM_DISCOUNTS), make_reply_button(BTN_ADM_BROADCAST))
    builder.row(make_reply_button(BTN_ADM_BUTTONS), make_reply_button(BTN_ADM_FORCE_JOIN))
    builder.row(make_reply_button(BTN_ADM_REFERRAL), make_reply_button(BTN_ADM_BACKUP))
    builder.row(make_reply_button(BTN_ADM_TO_SHOP, style="success"))
    return _wrap(builder, "یک بخش مدیریت را انتخاب کنید...")


def get_admin_back_home_keyboard() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(make_reply_button(BTN_ADM_HOME, style="primary"))
    return _wrap(builder)


def get_admin_receipt_alert_keyboard(order_id: int) -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(make_reply_button(f"🔍 بررسی سفارش #{to_persian_digits(order_id)}", style="primary"))
    builder.row(make_reply_button(BTN_ADM_HOME))
    return _wrap(builder)


def get_admin_topup_alert_keyboard(request_id: int) -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(make_reply_button(f"🔍 بررسی شارژ #{to_persian_digits(request_id)}", style="primary"))
    builder.row(make_reply_button(BTN_ADM_HOME))
    return _wrap(builder)


def get_admin_pending_orders_keyboard(orders: list[tuple[Order, str, str]]) -> tuple[ReplyKeyboardMarkup, dict[str, int]]:
    builder = ReplyKeyboardBuilder()
    mapping: dict[str, int] = {}
    for order, product_name, user_name in orders:
        label = f"#{to_persian_digits(order.id)} | {product_name} — {user_name}"
        mapping[label] = order.id
        builder.row(make_reply_button(label))
    builder.row(make_reply_button(BTN_ADM_HOME, style="primary"))
    return _wrap(builder), mapping


def get_admin_pending_topups_keyboard(requests: list[tuple[TopUpRequest, str]]) -> tuple[ReplyKeyboardMarkup, dict[str, int]]:
    builder = ReplyKeyboardBuilder()
    mapping: dict[str, int] = {}
    for req, user_name in requests:
        label = f"شارژ #{to_persian_digits(req.id)} | {user_name} — {format_toman(req.amount_toman)}"
        mapping[label] = req.id
        builder.row(make_reply_button(label))
    builder.row(make_reply_button(BTN_ADM_HOME, style="primary"))
    return _wrap(builder), mapping


def get_admin_order_action_keyboard() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(
        make_reply_button(BTN_ADM_APPROVE, style="success"),
        make_reply_button(BTN_ADM_REJECT, style="danger"),
    )
    builder.row(make_reply_button(BTN_ADM_ORDERS), make_reply_button(BTN_ADM_HOME))
    return _wrap(builder)


def get_admin_api_retry_keyboard() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(
        make_reply_button(BTN_ADM_RETRY_API, style="primary"),
        make_reply_button(BTN_ADM_MANUAL_COMPLETE, style="success"),
    )
    builder.row(make_reply_button(BTN_ADM_REJECT, style="danger"), make_reply_button(BTN_ADM_HOME))
    return _wrap(builder)


def get_admin_stock_empty_keyboard() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(make_reply_button(BTN_ADM_FILL_STOCK, style="primary"))
    builder.row(
        make_reply_button(BTN_ADM_MANUAL_COMPLETE, style="success"),
        make_reply_button(BTN_ADM_REJECT, style="danger"),
    )
    builder.row(make_reply_button(BTN_ADM_HOME))
    return _wrap(builder)


def get_admin_approve_note_keyboard() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(make_reply_button(BTN_ADM_APPROVE_SKIP, style="success"))
    builder.row(make_reply_button(BTN_CANCEL, style="danger"))
    return _wrap(builder)


def get_admin_catalog_menu_keyboard() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(make_reply_button(BTN_CAT_LIST), make_reply_button(BTN_PROD_LIST))
    builder.row(make_reply_button(BTN_CAT_ADD, style="success"), make_reply_button(BTN_PROD_ADD, style="success"))
    builder.row(make_reply_button(BTN_ADM_HOME, style="primary"))
    return _wrap(builder)


def get_admin_categories_keyboard(categories: list[Category]) -> tuple[ReplyKeyboardMarkup, dict[str, int]]:
    builder = ReplyKeyboardBuilder()
    mapping: dict[str, int] = {}
    for cat in categories:
        icon = "🟢" if cat.is_active else "🔴"
        label = f"{icon} {cat.name}"
        if label in mapping:
            label = f"{icon} {cat.name} (#{to_persian_digits(cat.id)})"
        mapping[label] = cat.id
        builder.row(make_reply_button(label))
    builder.row(make_reply_button(BTN_CAT_ADD, style="success"))
    builder.row(make_reply_button(BTN_BACK), make_reply_button(BTN_ADM_HOME))
    return _wrap(builder), mapping


def get_admin_category_detail_keyboard(category: Category) -> ReplyKeyboardMarkup:
    toggle_text = BTN_TOGGLE_OFF if category.is_active else BTN_TOGGLE_ON
    builder = ReplyKeyboardBuilder()
    builder.row(make_reply_button(toggle_text), make_reply_button(BTN_DELETE, style="danger"))
    builder.row(make_reply_button(BTN_BACK), make_reply_button(BTN_ADM_HOME))
    return _wrap(builder)


def get_admin_products_keyboard(products: list[Product]) -> tuple[ReplyKeyboardMarkup, dict[str, int]]:
    builder = ReplyKeyboardBuilder()
    mapping: dict[str, int] = {}
    for prod in products:
        icon = "🟢" if prod.is_active else "🔴"
        label = f"{icon} {prod.name} — {format_toman(prod.price_toman)}"
        if label in mapping:
            label = f"{icon} {prod.name} (#{to_persian_digits(prod.id)})"
        mapping[label] = prod.id
        builder.row(make_reply_button(label))
    builder.row(make_reply_button(BTN_PROD_ADD, style="success"))
    builder.row(make_reply_button(BTN_BACK), make_reply_button(BTN_ADM_HOME))
    return _wrap(builder), mapping


def get_admin_product_detail_keyboard(product: Product) -> ReplyKeyboardMarkup:
    toggle_text = BTN_TOGGLE_OFF if product.is_active else BTN_TOGGLE_ON
    builder = ReplyKeyboardBuilder()
    builder.row(make_reply_button(BTN_EDIT_NAME), make_reply_button(BTN_EDIT_DESC))
    builder.row(make_reply_button(BTN_EDIT_PRICE), make_reply_button(BTN_EDIT_MODE))
    builder.row(make_reply_button(toggle_text), make_reply_button(BTN_DELETE, style="danger"))
    if product.delivery_mode == DeliveryMode.AUTO_STOCK:
        builder.row(make_reply_button(BTN_ADM_FILL_STOCK, style="primary"))
    builder.row(make_reply_button(BTN_BACK), make_reply_button(BTN_ADM_HOME))
    return _wrap(builder)


def get_admin_currency_keyboard() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(make_reply_button(BTN_CURR_USD), make_reply_button(BTN_CURR_TON))
    builder.row(make_reply_button(BTN_CURR_MARGIN), make_reply_button(BTN_CURR_RECALC, style="primary"))
    builder.row(make_reply_button(BTN_ADM_HOME))
    return _wrap(builder)


def get_admin_discounts_keyboard(codes: list[DiscountCode]) -> tuple[ReplyKeyboardMarkup, dict[str, str]]:
    builder = ReplyKeyboardBuilder()
    mapping: dict[str, str] = {}
    for d in codes:
        icon = "🟢" if d.is_active else "🔴"
        cap = "نامحدود" if d.max_uses == 0 else to_persian_digits(d.max_uses)
        label = f"{icon} {d.code} ({to_persian_digits(d.discount_percent)}٪) — {to_persian_digits(d.used_count)}/{cap}"
        mapping[label] = d.code
        builder.row(make_reply_button(label))
    builder.row(make_reply_button(BTN_DISC_ADD, style="success"))
    builder.row(make_reply_button(BTN_ADM_HOME))
    return _wrap(builder), mapping


def get_admin_stock_keyboard(products: list[Product], stock_map: dict[int, int]) -> tuple[ReplyKeyboardMarkup, dict[str, int]]:
    builder = ReplyKeyboardBuilder()
    mapping: dict[str, int] = {}
    for p in products:
        qty = to_persian_digits(stock_map.get(p.id, 0))
        label = f"📦 {p.name} — موجودی: {qty}"
        if label in mapping:
            label = f"📦 {p.name} (#{to_persian_digits(p.id)}) — {qty}"
        mapping[label] = p.id
        builder.row(make_reply_button(label))
    builder.row(make_reply_button(BTN_ADM_HOME))
    return _wrap(builder), mapping


def get_admin_buttons_list_keyboard() -> tuple[ReplyKeyboardMarkup, dict[str, str]]:
    builder = ReplyKeyboardBuilder()
    mapping: dict[str, str] = {}
    for meta in BUTTON_CATALOG:
        cfg = get_button_config(meta.key)
        emoji_tag = " ⭐️" if cfg["emoji_id"] else ""
        label = f"{cfg['text']}{emoji_tag}"
        if label in mapping:
            label = f"{meta.title}{emoji_tag}"
        mapping[label] = meta.key
        builder.row(make_reply_button(label))
    builder.row(make_reply_button(BTN_ADM_HOME))
    return _wrap(builder), mapping


def get_admin_button_detail_keyboard() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    builder.row(make_reply_button(BTN_EDBTN_TEXT), make_reply_button(BTN_EDBTN_STYLE))
    builder.row(make_reply_button(BTN_EDBTN_EMOJI, style="primary"), make_reply_button(BTN_EDBTN_CLEAR_EMOJI))
    builder.row(make_reply_button(BTN_EDBTN_RESET, style="danger"))
    builder.row(make_reply_button(BTN_BACK), make_reply_button(BTN_ADM_HOME))
    return _wrap(builder)


def get_admin_button_style_keyboard() -> tuple[ReplyKeyboardMarkup, dict[str, str]]:
    builder = ReplyKeyboardBuilder()
    mapping: dict[str, str] = {}
    for style_code, label in SUPPORTED_STYLES:
        mapping[label] = style_code
        builder.row(make_reply_button(label, style=style_code))
    builder.row(make_reply_button(BTN_BACK))
    return _wrap(builder), mapping


def get_admin_force_join_keyboard(enabled: bool) -> ReplyKeyboardMarkup:
    toggle_label = BTN_FJ_OFF if enabled else BTN_FJ_ON
    builder = ReplyKeyboardBuilder()
    builder.row(make_reply_button(toggle_label))
    builder.row(make_reply_button(BTN_FJ_CHANNEL), make_reply_button(BTN_FJ_LINK))
    builder.row(make_reply_button(BTN_ADM_HOME))
    return _wrap(builder)


def get_admin_referral_keyboard(enabled: bool) -> ReplyKeyboardMarkup:
    toggle_label = BTN_REF_OFF if enabled else BTN_REF_ON
    builder = ReplyKeyboardBuilder()
    builder.row(make_reply_button(toggle_label))
    builder.row(make_reply_button(BTN_REF_REWARD, style="primary"))
    builder.row(make_reply_button(BTN_ADM_HOME))
    return _wrap(builder)


def get_admin_pick_category_keyboard(categories: list[Category]) -> tuple[ReplyKeyboardMarkup, dict[str, int]]:
    builder = ReplyKeyboardBuilder()
    mapping: dict[str, int] = {}
    for c in categories:
        label = f"📁 {c.name}"
        if label in mapping:
            label = f"📁 {c.name} (#{to_persian_digits(c.id)})"
        mapping[label] = c.id
        builder.row(make_reply_button(label))
    builder.row(make_reply_button(BTN_CANCEL, style="danger"))
    return _wrap(builder), mapping


def get_admin_pick_pricing_keyboard() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    for label in PRICING_CHOICE_MAP:
        builder.row(make_reply_button(label))
    builder.row(make_reply_button(BTN_CANCEL, style="danger"))
    return _wrap(builder)


def get_admin_pick_product_type_keyboard() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    for label in PRODUCT_TYPE_CHOICE_MAP:
        builder.row(make_reply_button(label))
    builder.row(make_reply_button(BTN_CANCEL, style="danger"))
    return _wrap(builder)


def get_admin_pick_required_input_keyboard() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    for label in REQ_INPUT_CHOICE_MAP:
        builder.row(make_reply_button(label))
    builder.row(make_reply_button(BTN_CANCEL, style="danger"))
    return _wrap(builder)


def get_admin_pick_delivery_mode_keyboard() -> ReplyKeyboardMarkup:
    builder = ReplyKeyboardBuilder()
    for label in DELIVERY_MODE_CHOICE_MAP:
        builder.row(make_reply_button(label))
    builder.row(make_reply_button(BTN_CANCEL, style="danger"))
    return _wrap(builder)
