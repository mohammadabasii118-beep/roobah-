"""کیبوردهای شیشه‌ای (Inline Keyboards) فازهای ۱ تا ۴ با CallbackData تایپ‌شده."""

from __future__ import annotations

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from database.models import Category, DeliveryMode, DiscountCode, Order, Product
from utils.formatting import format_toman, to_persian_digits


# ---------- CallbackData سمت کاربر ----------

class CategoryCB(CallbackData, prefix="cat"):
    category_id: int


class ProductCB(CallbackData, prefix="prod"):
    product_id: int


class BuyCB(CallbackData, prefix="buy"):
    product_id: int


class OutOfStockCB(CallbackData, prefix="oos"):
    product_id: int


class ApplyDiscountCB(CallbackData, prefix="disc_a"):
    order_id: int


class CancelDiscountCB(CallbackData, prefix="disc_c"):
    order_id: int


class CancelOrderCB(CallbackData, prefix="ord_c"):
    order_id: int


class NavCB(CallbackData, prefix="nav"):
    target: str  # "categories" | "close"


# ---------- CallbackData سمت مدیر ----------

class AdminCB(CallbackData, prefix="adm"):
    action: str  # "home" | "stats" | "orders" | "catalog" | "currency" | "discounts" | "broadcast" | "stock" | "close"


class AdminOrderCB(CallbackData, prefix="adm_o"):
    action: str  # "view" | "approve" | "reject" | "approve_skip" | "retry_api" | "manual_complete" | "cancel"
    order_id: int


class AdminCatCB(CallbackData, prefix="adm_cat"):
    action: str  # "list" | "add" | "view" | "toggle" | "delete"
    category_id: int = 0


class AdminProdCB(CallbackData, prefix="adm_prd"):
    action: str  # "list" | "add" | "view" | "toggle" | "delete" | "edit_name" | "edit_desc" | "edit_price" | "edit_mode"
    product_id: int = 0
    extra: str = ""


class AdminPickCB(CallbackData, prefix="adm_pk"):
    kind: str   # "cat" | "pricing" | "ptype" | "req" | "dmode"
    value: str


class AdminCurrCB(CallbackData, prefix="adm_cur"):
    key: str  # "usd_rate_toman" | "ton_rate_toman" | "profit_margin_percent" | "recalc"


class AdminDiscCB(CallbackData, prefix="adm_dsc"):
    action: str  # "add" | "toggle"
    code: str = ""


class AdminStockCB(CallbackData, prefix="adm_stk"):
    action: str  # "list" | "add"
    product_id: int = 0


# ---------- کیبوردهای سمت کاربر ----------

def get_categories_keyboard(categories: list[Category]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for category in categories:
        builder.button(
            text=f"📁 {category.name}",
            callback_data=CategoryCB(category_id=category.id),
        )
    builder.button(text="✖️ بستن منو", callback_data=NavCB(target="close"))
    builder.adjust(1)
    return builder.as_markup()


def get_products_keyboard(
    products: list[Product],
    stock_counts: dict[int, int] | None = None,
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    stock_map = stock_counts or {}
    for product in products:
        price_label = format_toman(product.price_toman)
        if product.delivery_mode == DeliveryMode.AUTO_STOCK:
            qty = stock_map.get(product.id, 0)
            stock_tag = f" (موجود: {to_persian_digits(qty)})" if qty > 0 else " (ناموجود)"
        else:
            stock_tag = ""
        builder.button(
            text=f"{product.name} — {price_label}{stock_tag}",
            callback_data=ProductCB(product_id=product.id),
        )
    builder.button(
        text="⬅️ بازگشت به دسته‌بندی‌ها",
        callback_data=NavCB(target="categories"),
    )
    builder.adjust(1)
    return builder.as_markup()


def get_product_detail_keyboard(product: Product, available_stock: int | None = None) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    is_out_of_stock = (
        product.delivery_mode == DeliveryMode.AUTO_STOCK
        and available_stock is not None
        and available_stock <= 0
    )
    if is_out_of_stock:
        builder.row(
            InlineKeyboardButton(
                text="🚫 ناموجود",
                callback_data=OutOfStockCB(product_id=product.id).pack(),
            )
        )
    else:
        builder.row(
            InlineKeyboardButton(
                text="🛍 خرید محصول",
                callback_data=BuyCB(product_id=product.id).pack(),
            )
        )
    builder.row(
        InlineKeyboardButton(
            text="⬅️ بازگشت",
            callback_data=CategoryCB(category_id=product.category_id).pack(),
        ),
        InlineKeyboardButton(
            text="🏠 دسته‌بندی‌ها",
            callback_data=NavCB(target="categories").pack(),
        ),
    )
    return builder.as_markup()


def get_back_to_categories_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text="🛒 مشاهده دسته‌بندی‌های فروشگاه",
        callback_data=NavCB(target="categories"),
    )
    builder.adjust(1)
    return builder.as_markup()


def get_cancel_order_keyboard(order_id: int = 0) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(
        text="❌ لغو سفارش",
        callback_data=CancelOrderCB(order_id=order_id),
    )
    builder.adjust(1)
    return builder.as_markup()


def get_checkout_keyboard(order_id: int, has_discount: bool = False) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    discount_label = "🎟 تغییر کد تخفیف" if has_discount else "🎟 اعمال کد تخفیف"
    builder.row(
        InlineKeyboardButton(
            text=discount_label,
            callback_data=ApplyDiscountCB(order_id=order_id).pack(),
        )
    )
    builder.row(
        InlineKeyboardButton(
            text="❌ لغو سفارش",
            callback_data=CancelOrderCB(order_id=order_id).pack(),
        )
    )
    return builder.as_markup()


def get_discount_input_keyboard(order_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="↩️ بازگشت به پرداخت",
            callback_data=CancelDiscountCB(order_id=order_id).pack(),
        )
    )
    return builder.as_markup()


# ---------- کیبوردهای پنل مدیریت ----------

def get_admin_menu_keyboard(waiting_count: int = 0) -> InlineKeyboardMarkup:
    orders_label = (
        f"📥 سفارش‌های در انتظار ({to_persian_digits(waiting_count)})"
        if waiting_count > 0
        else "📥 سفارش‌های در انتظار"
    )
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text=orders_label, callback_data=AdminCB(action="orders").pack())
    )
    builder.row(
        InlineKeyboardButton(text="📊 آمار ربات", callback_data=AdminCB(action="stats").pack()),
        InlineKeyboardButton(text="💱 تنظیم نرخ ارز", callback_data=AdminCB(action="currency").pack()),
    )
    builder.row(
        InlineKeyboardButton(text="📦 محصولات و دسته‌ها", callback_data=AdminCB(action="catalog").pack()),
        InlineKeyboardButton(text="📥 مدیریت انبار", callback_data=AdminCB(action="stock").pack()),
    )
    builder.row(
        InlineKeyboardButton(text="🎟 کدهای تخفیف", callback_data=AdminCB(action="discounts").pack()),
        InlineKeyboardButton(text="📢 پیام همگانی", callback_data=AdminCB(action="broadcast").pack()),
    )
    builder.row(
        InlineKeyboardButton(text="✖️ بستن پنل", callback_data=AdminCB(action="close").pack())
    )
    return builder.as_markup()


def get_admin_back_home_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="⬅️ بازگشت به پنل مدیریت", callback_data=AdminCB(action="home"))
    builder.adjust(1)
    return builder.as_markup()


def get_admin_order_action_keyboard(order_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="✅ تایید و تکمیل سفارش",
            callback_data=AdminOrderCB(action="approve", order_id=order_id).pack(),
        ),
        InlineKeyboardButton(
            text="❌ رد سفارش",
            callback_data=AdminOrderCB(action="reject", order_id=order_id).pack(),
        ),
    )
    return builder.as_markup()


def get_admin_api_retry_keyboard(order_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="🔄 تلاش مجدد",
            callback_data=AdminOrderCB(action="retry_api", order_id=order_id).pack(),
        ),
        InlineKeyboardButton(
            text="✍️ تکمیل دستی",
            callback_data=AdminOrderCB(action="manual_complete", order_id=order_id).pack(),
        ),
    )
    builder.row(
        InlineKeyboardButton(
            text="❌ رد سفارش",
            callback_data=AdminOrderCB(action="reject", order_id=order_id).pack(),
        )
    )
    return builder.as_markup()


def get_admin_stock_empty_keyboard(order_id: int, product_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="📥 شارژ انبار این محصول",
            callback_data=AdminStockCB(action="add", product_id=product_id).pack(),
        )
    )
    builder.row(
        InlineKeyboardButton(
            text="✍️ تکمیل دستی",
            callback_data=AdminOrderCB(action="manual_complete", order_id=order_id).pack(),
        ),
        InlineKeyboardButton(
            text="❌ رد سفارش",
            callback_data=AdminOrderCB(action="reject", order_id=order_id).pack(),
        ),
    )
    return builder.as_markup()


def get_admin_approve_note_keyboard(order_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="✅ تکمیل بدون پیام",
            callback_data=AdminOrderCB(action="approve_skip", order_id=order_id).pack(),
        )
    )
    builder.row(
        InlineKeyboardButton(
            text="↩️ انصراف",
            callback_data=AdminOrderCB(action="cancel", order_id=order_id).pack(),
        )
    )
    return builder.as_markup()


def get_admin_reject_cancel_keyboard(order_id: int) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(
            text="↩️ انصراف",
            callback_data=AdminOrderCB(action="cancel", order_id=order_id).pack(),
        )
    )
    return builder.as_markup()


def get_admin_pending_orders_keyboard(
    orders: list[tuple[Order, str, str]],
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for order, product_name, user_name in orders:
        order_num = to_persian_digits(order.id)
        price_label = format_toman(order.amount_toman)
        builder.button(
            text=f"#{order_num} | {product_name} — {user_name} ({price_label})",
            callback_data=AdminOrderCB(action="view", order_id=order.id),
        )
    builder.button(text="⬅️ بازگشت به پنل مدیریت", callback_data=AdminCB(action="home"))
    builder.adjust(1)
    return builder.as_markup()


def get_admin_catalog_menu_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="📁 مدیریت دسته‌بندی‌ها", callback_data=AdminCatCB(action="list").pack()),
        InlineKeyboardButton(text="🛍 مدیریت محصولات", callback_data=AdminProdCB(action="list").pack()),
    )
    builder.row(
        InlineKeyboardButton(text="➕ افزودن دسته‌بندی", callback_data=AdminCatCB(action="add").pack()),
        InlineKeyboardButton(text="➕ افزودن محصول جدید", callback_data=AdminProdCB(action="add").pack()),
    )
    builder.row(
        InlineKeyboardButton(text="⬅️ بازگشت به پنل مدیریت", callback_data=AdminCB(action="home").pack())
    )
    return builder.as_markup()


def get_admin_categories_keyboard(categories: list[Category]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for cat in categories:
        status_icon = "🟢" if cat.is_active else "🔴"
        builder.button(
            text=f"{status_icon} {cat.name}",
            callback_data=AdminCatCB(action="view", category_id=cat.id),
        )
    builder.button(text="➕ افزودن دسته‌بندی جدید", callback_data=AdminCatCB(action="add"))
    builder.button(text="⬅️ بازگشت", callback_data=AdminCB(action="catalog"))
    builder.adjust(1)
    return builder.as_markup()


def get_admin_category_detail_keyboard(category: Category) -> InlineKeyboardMarkup:
    toggle_text = "🔴 غیرفعال کردن" if category.is_active else "🟢 فعال کردن"
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text=toggle_text, callback_data=AdminCatCB(action="toggle", category_id=category.id).pack()),
        InlineKeyboardButton(text="🗑 حذف دسته", callback_data=AdminCatCB(action="delete", category_id=category.id).pack()),
    )
    builder.row(
        InlineKeyboardButton(text="⬅️ فهرست دسته‌ها", callback_data=AdminCatCB(action="list").pack())
    )
    return builder.as_markup()


def get_admin_products_keyboard(products: list[Product]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for prod in products:
        status_icon = "🟢" if prod.is_active else "🔴"
        builder.button(
            text=f"{status_icon} {prod.name} — {format_toman(prod.price_toman)}",
            callback_data=AdminProdCB(action="view", product_id=prod.id),
        )
    builder.button(text="➕ افزودن محصول جدید", callback_data=AdminProdCB(action="add"))
    builder.button(text="⬅️ بازگشت", callback_data=AdminCB(action="catalog"))
    builder.adjust(1)
    return builder.as_markup()


def get_admin_product_detail_keyboard(product: Product) -> InlineKeyboardMarkup:
    toggle_text = "🔴 غیرفعال کردن" if product.is_active else "🟢 فعال کردن"
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="✏️ ویرایش نام", callback_data=AdminProdCB(action="edit_name", product_id=product.id).pack()),
        InlineKeyboardButton(text="📝 ویرایش توضیحات", callback_data=AdminProdCB(action="edit_desc", product_id=product.id).pack()),
    )
    builder.row(
        InlineKeyboardButton(text="💰 ویرایش قیمت", callback_data=AdminProdCB(action="edit_price", product_id=product.id).pack()),
        InlineKeyboardButton(text="🚚 تغییر حالت تحویل", callback_data=AdminProdCB(action="edit_mode", product_id=product.id).pack()),
    )
    builder.row(
        InlineKeyboardButton(text=toggle_text, callback_data=AdminProdCB(action="toggle", product_id=product.id).pack()),
        InlineKeyboardButton(text="🗑 حذف محصول", callback_data=AdminProdCB(action="delete", product_id=product.id).pack()),
    )
    if product.delivery_mode == DeliveryMode.AUTO_STOCK:
        builder.row(
            InlineKeyboardButton(text="📥 افزودن موجودی انبار", callback_data=AdminStockCB(action="add", product_id=product.id).pack())
        )
    builder.row(
        InlineKeyboardButton(text="⬅️ فهرست محصولات", callback_data=AdminProdCB(action="list").pack())
    )
    return builder.as_markup()


def get_admin_currency_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        InlineKeyboardButton(text="💵 تغییر نرخ دلار", callback_data=AdminCurrCB(key="usd_rate_toman").pack()),
        InlineKeyboardButton(text="💎 تغییر نرخ تون (TON)", callback_data=AdminCurrCB(key="ton_rate_toman").pack()),
    )
    builder.row(
        InlineKeyboardButton(text="📈 تغییر درصد سود", callback_data=AdminCurrCB(key="profit_margin_percent").pack()),
        InlineKeyboardButton(text="🔄 بازمحاسبه قیمت‌ها", callback_data=AdminCurrCB(key="recalc").pack()),
    )
    builder.row(
        InlineKeyboardButton(text="⬅️ بازگشت به پنل مدیریت", callback_data=AdminCB(action="home").pack())
    )
    return builder.as_markup()


def get_admin_discounts_keyboard(codes: list[DiscountCode]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for d in codes:
        status_icon = "🟢" if d.is_active else "🔴"
        cap = "نامحدود" if d.max_uses == 0 else to_persian_digits(d.max_uses)
        used = to_persian_digits(d.used_count)
        builder.button(
            text=f"{status_icon} {d.code} ({to_persian_digits(d.discount_percent)}٪) — {used}/{cap}",
            callback_data=AdminDiscCB(action="toggle", code=d.code),
        )
    builder.button(text="➕ ایجاد کد تخفیف جدید", callback_data=AdminDiscCB(action="add"))
    builder.button(text="⬅️ بازگشت به پنل مدیریت", callback_data=AdminCB(action="home"))
    builder.adjust(1)
    return builder.as_markup()


def get_admin_stock_keyboard(products: list[Product], stock_map: dict[int, int]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for p in products:
        qty = to_persian_digits(stock_map.get(p.id, 0))
        builder.button(
            text=f"📦 {p.name} — موجودی: {qty} عدد",
            callback_data=AdminStockCB(action="add", product_id=p.id),
        )
    builder.button(text="⬅️ بازگشت به پنل مدیریت", callback_data=AdminCB(action="home"))
    builder.adjust(1)
    return builder.as_markup()


def get_admin_pick_category_keyboard(categories: list[Category]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for c in categories:
        builder.button(text=f"📁 {c.name}", callback_data=AdminPickCB(kind="cat", value=str(c.id)))
    builder.button(text="↩️ انصراف", callback_data=AdminCB(action="catalog"))
    builder.adjust(1)
    return builder.as_markup()


def get_admin_pick_pricing_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="💰 قیمت ثابت (تومان)", callback_data=AdminPickCB(kind="pricing", value="fixed"))
    builder.button(text="💵 دلاری (محاسبه خودکار USD)", callback_data=AdminPickCB(kind="pricing", value="usd"))
    builder.button(text="💎 تونی (محاسبه خودکار TON)", callback_data=AdminPickCB(kind="pricing", value="ton"))
    builder.button(text="↩️ انصراف", callback_data=AdminCB(action="catalog"))
    builder.adjust(1)
    return builder.as_markup()


def get_admin_pick_product_type_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="⭐️ استارز تلگرام", callback_data=AdminPickCB(kind="ptype", value="telegram_stars"))
    builder.button(text="💎 تلگرام پرمیوم", callback_data=AdminPickCB(kind="ptype", value="telegram_premium"))
    builder.button(text="🔐 اشتراک دیجیتال", callback_data=AdminPickCB(kind="ptype", value="subscription"))
    builder.button(text="👤 اکانت آماده", callback_data=AdminPickCB(kind="ptype", value="account"))
    builder.adjust(1)
    return builder.as_markup()


def get_admin_pick_required_input_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="آیدی تلگرام (@username)", callback_data=AdminPickCB(kind="req", value="username"))
    builder.button(text="آدرس ایمیل شخصی", callback_data=AdminPickCB(kind="req", value="email"))
    builder.button(text="بدون نیاز به ورودی", callback_data=AdminPickCB(kind="req", value="none"))
    builder.adjust(1)
    return builder.as_markup()


def get_admin_pick_delivery_mode_keyboard(prefix_action: str = "dmode") -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.button(text="✋ تحویل دستی توسط ادمین", callback_data=AdminPickCB(kind=prefix_action, value="manual"))
    builder.button(text="⚡ تحویل آنی از انبار اکانت/کد", callback_data=AdminPickCB(kind=prefix_action, value="auto_stock"))
    builder.button(text="🤖 تحویل خودکار (Fragment API)", callback_data=AdminPickCB(kind=prefix_action, value="api_fragment"))
    builder.adjust(1)
    return builder.as_markup()
