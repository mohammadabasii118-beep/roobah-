"""کیبوردهای شیشه‌ای (Inline Keyboards) فازهای ۱ تا ۵ با پشتیبانی از ویرایش دکمه، ایموجی پرمیوم و رنگ."""

from __future__ import annotations

from aiogram.filters.callback_data import CallbackData
from aiogram.types import InlineKeyboardMarkup
from aiogram.utils.keyboard import InlineKeyboardBuilder

from database.models import Category, DeliveryMode, DiscountCode, Order, Product
from utils.buttons import BUTTON_CATALOG, SUPPORTED_STYLES, build_inline_button, get_button_config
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


class PayWalletCB(CallbackData, prefix="pay_w"):
    order_id: int


class CancelOrderCB(CallbackData, prefix="ord_c"):
    order_id: int


class WalletCB(CallbackData, prefix="wal"):
    action: str  # "topup" | "referral" | "cancel"


class TopUpPresetCB(CallbackData, prefix="tup_p"):
    amount: int  # 0 = custom


class NavCB(CallbackData, prefix="nav"):
    target: str  # "categories" | "close"


# ---------- CallbackData سمت مدیر ----------

class AdminCB(CallbackData, prefix="adm"):
    action: str  # "home" | "stats" | "orders" | "catalog" | "currency" | "discounts" | "broadcast" | "stock" | "buttons" | "force_join" | "referral" | "backup_now" | "close"


class AdminOrderCB(CallbackData, prefix="adm_o"):
    action: str  # "view" | "approve" | "reject" | "approve_skip" | "retry_api" | "manual_complete" | "cancel"
    order_id: int


class AdminTopUpCB(CallbackData, prefix="adm_t"):
    action: str  # "approve" | "reject" | "cancel"
    request_id: int


class AdminCatCB(CallbackData, prefix="adm_cat"):
    action: str
    category_id: int = 0


class AdminProdCB(CallbackData, prefix="adm_prd"):
    action: str
    product_id: int = 0
    extra: str = ""


class AdminPickCB(CallbackData, prefix="adm_pk"):
    kind: str
    value: str


class AdminCurrCB(CallbackData, prefix="adm_cur"):
    key: str


class AdminDiscCB(CallbackData, prefix="adm_dsc"):
    action: str
    code: str = ""


class AdminStockCB(CallbackData, prefix="adm_stk"):
    action: str
    product_id: int = 0


class AdminBtnCB(CallbackData, prefix="adm_btn"):
    action: str  # "list" | "view" | "edit_text" | "edit_emoji" | "clear_emoji" | "style_menu" | "set_style" | "reset"
    key: str = ""
    extra: str = ""


class AdminFJCB(CallbackData, prefix="adm_fj"):
    action: str  # "toggle" | "set_channel" | "set_link"


class AdminRefCB(CallbackData, prefix="adm_ref"):
    action: str  # "toggle" | "set_reward"


# ---------- کیبوردهای سمت کاربر ----------

def get_categories_keyboard(categories: list[Category]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for category in categories:
        builder.row(
            build_inline_button(
                text=f"📁 {category.name}",
                callback_data=CategoryCB(category_id=category.id).pack(),
            )
        )
    builder.row(build_inline_button(text="✖️ بستن منو", callback_data=NavCB(target="close").pack()))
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
        builder.row(
            build_inline_button(
                text=f"{product.name} — {price_label}{stock_tag}",
                callback_data=ProductCB(product_id=product.id).pack(),
            )
        )
    builder.row(build_inline_button(text="⬅️ بازگشت به دسته‌بندی‌ها", callback_data=NavCB(target="categories").pack()))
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
            build_inline_button(
                text="🚫 ناموجود",
                callback_data=OutOfStockCB(product_id=product.id).pack(),
                button_key="btn_out_of_stock",
            )
        )
    else:
        builder.row(
            build_inline_button(
                text="🛍 خرید محصول",
                callback_data=BuyCB(product_id=product.id).pack(),
                button_key="btn_buy",
            )
        )
    builder.row(
        build_inline_button(text="⬅️ بازگشت", callback_data=CategoryCB(category_id=product.category_id).pack()),
        build_inline_button(text="🏠 دسته‌بندی‌ها", callback_data=NavCB(target="categories").pack()),
    )
    return builder.as_markup()


def get_back_to_categories_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [build_inline_button(text="🛒 مشاهده دسته‌بندی‌های فروشگاه", callback_data=NavCB(target="categories").pack(), style="primary")]
        ]
    )


def get_cancel_order_keyboard(order_id: int = 0) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [build_inline_button(text="❌ لغو سفارش", callback_data=CancelOrderCB(order_id=order_id).pack(), button_key="btn_cancel_order")]
        ]
    )


def get_checkout_keyboard(
    order_id: int,
    has_discount: bool = False,
    can_pay_from_wallet: bool = False,
    wallet_balance: int = 0,
) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    if can_pay_from_wallet:
        builder.row(
            build_inline_button(
                text=f"💳 پرداخت فوری از کیف پول ({format_toman(wallet_balance)})",
                callback_data=PayWalletCB(order_id=order_id).pack(),
                style="success",
            )
        )
    discount_cfg = get_button_config("btn_apply_discount")
    discount_text = "🎟 تغییر کد تخفیف" if has_discount else discount_cfg["text"]
    builder.row(
        build_inline_button(
            text=discount_text,
            callback_data=ApplyDiscountCB(order_id=order_id).pack(),
            style=discount_cfg["style"],
            emoji_id=discount_cfg["emoji_id"],
        )
    )
    builder.row(
        build_inline_button(
            text="❌ لغو سفارش",
            callback_data=CancelOrderCB(order_id=order_id).pack(),
            button_key="btn_cancel_order",
        )
    )
    return builder.as_markup()


def get_discount_input_keyboard(order_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [build_inline_button(text="↩️ بازگشت به پرداخت", callback_data=CancelDiscountCB(order_id=order_id).pack())]
        ]
    )


def get_wallet_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [build_inline_button(text="➕ شارژ کیف پول", callback_data=WalletCB(action="topup").pack(), style="success")],
            [build_inline_button(text="🎁 دعوت از دوستان (کسب اعتبار)", callback_data=WalletCB(action="referral").pack(), style="primary")],
        ]
    )


def get_topup_presets_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    builder.row(
        build_inline_button(text="۱۰۰,۰۰۰ تومان", callback_data=TopUpPresetCB(amount=100_000).pack()),
        build_inline_button(text="۲۵۰,۰۰۰ تومان", callback_data=TopUpPresetCB(amount=250_000).pack()),
    )
    builder.row(
        build_inline_button(text="۵۰۰,۰۰۰ تومان", callback_data=TopUpPresetCB(amount=500_000).pack()),
        build_inline_button(text="۱,۰۰۰,۰۰۰ تومان", callback_data=TopUpPresetCB(amount=1_000_000).pack()),
    )
    builder.row(
        build_inline_button(text="✏️ مبلغ دلخواه", callback_data=TopUpPresetCB(amount=0).pack(), style="primary")
    )
    builder.row(
        build_inline_button(text="❌ انصراف", callback_data=WalletCB(action="cancel").pack(), style="danger")
    )
    return builder.as_markup()


def get_topup_cancel_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [build_inline_button(text="❌ انصراف از شارژ", callback_data=WalletCB(action="cancel").pack(), style="danger")]
        ]
    )


# ---------- کیبوردهای پنل مدیریت ----------

def get_admin_menu_keyboard(waiting_count: int = 0) -> InlineKeyboardMarkup:
    orders_label = (
        f"📥 سفارش‌های در انتظار ({to_persian_digits(waiting_count)})"
        if waiting_count > 0
        else "📥 سفارش‌های در انتظار"
    )
    builder = InlineKeyboardBuilder()
    builder.row(
        build_inline_button(text=orders_label, callback_data=AdminCB(action="orders").pack(), style="primary")
    )
    builder.row(
        build_inline_button(text="📊 آمار ربات", callback_data=AdminCB(action="stats").pack()),
        build_inline_button(text="💱 تنظیم نرخ ارز", callback_data=AdminCB(action="currency").pack()),
    )
    builder.row(
        build_inline_button(text="📦 محصولات و دسته‌ها", callback_data=AdminCB(action="catalog").pack()),
        build_inline_button(text="📥 مدیریت انبار", callback_data=AdminCB(action="stock").pack()),
    )
    builder.row(
        build_inline_button(text="🎟 کدهای تخفیف", callback_data=AdminCB(action="discounts").pack()),
        build_inline_button(text="📢 پیام همگانی", callback_data=AdminCB(action="broadcast").pack()),
    )
    builder.row(
        build_inline_button(text="🎨 ویرایش دکمه‌ها و ایموجی", callback_data=AdminCB(action="buttons").pack()),
        build_inline_button(text="📢 جوین اجباری کانال", callback_data=AdminCB(action="force_join").pack()),
    )
    builder.row(
        build_inline_button(text="🎁 تنظیمات دعوت دوستان", callback_data=AdminCB(action="referral").pack()),
        build_inline_button(text="💾 بکاپ فوری دیتابیس", callback_data=AdminCB(action="backup_now").pack()),
    )
    builder.row(
        build_inline_button(text="✖️ بستن پنل", callback_data=AdminCB(action="close").pack(), style="danger")
    )
    return builder.as_markup()


def get_admin_back_home_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [build_inline_button(text="⬅️ بازگشت به پنل مدیریت", callback_data=AdminCB(action="home").pack())]
        ]
    )


def get_admin_order_action_keyboard(order_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                build_inline_button(
                    text="✅ تایید و تکمیل سفارش",
                    callback_data=AdminOrderCB(action="approve", order_id=order_id).pack(),
                    style="success",
                ),
                build_inline_button(
                    text="❌ رد سفارش",
                    callback_data=AdminOrderCB(action="reject", order_id=order_id).pack(),
                    style="danger",
                ),
            ]
        ]
    )


def get_admin_topup_action_keyboard(request_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                build_inline_button(
                    text="✅ تایید و شارژ کیف پول",
                    callback_data=AdminTopUpCB(action="approve", request_id=request_id).pack(),
                    style="success",
                ),
                build_inline_button(
                    text="❌ رد درخواست",
                    callback_data=AdminTopUpCB(action="reject", request_id=request_id).pack(),
                    style="danger",
                ),
            ]
        ]
    )


def get_admin_topup_cancel_keyboard(request_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [build_inline_button(text="↩️ انصراف", callback_data=AdminTopUpCB(action="cancel", request_id=request_id).pack())]
        ]
    )


def get_admin_api_retry_keyboard(order_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                build_inline_button(text="🔄 تلاش مجدد", callback_data=AdminOrderCB(action="retry_api", order_id=order_id).pack(), style="primary"),
                build_inline_button(text="✍️ تکمیل دستی", callback_data=AdminOrderCB(action="manual_complete", order_id=order_id).pack(), style="success"),
            ],
            [build_inline_button(text="❌ رد سفارش", callback_data=AdminOrderCB(action="reject", order_id=order_id).pack(), style="danger")],
        ]
    )


def get_admin_stock_empty_keyboard(order_id: int, product_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [build_inline_button(text="📥 شارژ انبار این محصول", callback_data=AdminStockCB(action="add", product_id=product_id).pack(), style="primary")],
            [
                build_inline_button(text="✍️ تکمیل دستی", callback_data=AdminOrderCB(action="manual_complete", order_id=order_id).pack(), style="success"),
                build_inline_button(text="❌ رد سفارش", callback_data=AdminOrderCB(action="reject", order_id=order_id).pack(), style="danger"),
            ],
        ]
    )


def get_admin_approve_note_keyboard(order_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [build_inline_button(text="✅ تکمیل بدون پیام", callback_data=AdminOrderCB(action="approve_skip", order_id=order_id).pack(), style="success")],
            [build_inline_button(text="↩️ انصراف", callback_data=AdminOrderCB(action="cancel", order_id=order_id).pack())],
        ]
    )


def get_admin_reject_cancel_keyboard(order_id: int) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [build_inline_button(text="↩️ انصراف", callback_data=AdminOrderCB(action="cancel", order_id=order_id).pack())]
        ]
    )


def get_admin_pending_orders_keyboard(orders: list[tuple[Order, str, str]]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for order, product_name, user_name in orders:
        order_num = to_persian_digits(order.id)
        builder.row(
            build_inline_button(
                text=f"#{order_num} | {product_name} — {user_name} ({format_toman(order.amount_toman)})",
                callback_data=AdminOrderCB(action="view", order_id=order.id).pack(),
            )
        )
    builder.row(build_inline_button(text="⬅️ بازگشت به پنل مدیریت", callback_data=AdminCB(action="home").pack()))
    return builder.as_markup()


def get_admin_catalog_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                build_inline_button(text="📁 مدیریت دسته‌بندی‌ها", callback_data=AdminCatCB(action="list").pack()),
                build_inline_button(text="🛍 مدیریت محصولات", callback_data=AdminProdCB(action="list").pack()),
            ],
            [
                build_inline_button(text="➕ افزودن دسته‌بندی", callback_data=AdminCatCB(action="add").pack(), style="success"),
                build_inline_button(text="➕ افزودن محصول جدید", callback_data=AdminProdCB(action="add").pack(), style="success"),
            ],
            [build_inline_button(text="⬅️ بازگشت به پنل مدیریت", callback_data=AdminCB(action="home").pack())],
        ]
    )


def get_admin_categories_keyboard(categories: list[Category]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for cat in categories:
        status_icon = "🟢" if cat.is_active else "🔴"
        builder.row(build_inline_button(text=f"{status_icon} {cat.name}", callback_data=AdminCatCB(action="view", category_id=cat.id).pack()))
    builder.row(build_inline_button(text="➕ افزودن دسته‌بندی جدید", callback_data=AdminCatCB(action="add").pack(), style="success"))
    builder.row(build_inline_button(text="⬅️ بازگشت", callback_data=AdminCB(action="catalog").pack()))
    return builder.as_markup()


def get_admin_category_detail_keyboard(category: Category) -> InlineKeyboardMarkup:
    toggle_text = "🔴 غیرفعال کردن" if category.is_active else "🟢 فعال کردن"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                build_inline_button(text=toggle_text, callback_data=AdminCatCB(action="toggle", category_id=category.id).pack()),
                build_inline_button(text="🗑 حذف دسته", callback_data=AdminCatCB(action="delete", category_id=category.id).pack(), style="danger"),
            ],
            [build_inline_button(text="⬅️ فهرست دسته‌ها", callback_data=AdminCatCB(action="list").pack())],
        ]
    )


def get_admin_products_keyboard(products: list[Product]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for prod in products:
        status_icon = "🟢" if prod.is_active else "🔴"
        builder.row(build_inline_button(text=f"{status_icon} {prod.name} — {format_toman(prod.price_toman)}", callback_data=AdminProdCB(action="view", product_id=prod.id).pack()))
    builder.row(build_inline_button(text="➕ افزودن محصول جدید", callback_data=AdminProdCB(action="add").pack(), style="success"))
    builder.row(build_inline_button(text="⬅️ بازگشت", callback_data=AdminCB(action="catalog").pack()))
    return builder.as_markup()


def get_admin_product_detail_keyboard(product: Product) -> InlineKeyboardMarkup:
    toggle_text = "🔴 غیرفعال کردن" if product.is_active else "🟢 فعال کردن"
    rows = [
        [
            build_inline_button(text="✏️ ویرایش نام", callback_data=AdminProdCB(action="edit_name", product_id=product.id).pack()),
            build_inline_button(text="📝 ویرایش توضیحات", callback_data=AdminProdCB(action="edit_desc", product_id=product.id).pack()),
        ],
        [
            build_inline_button(text="💰 ویرایش قیمت", callback_data=AdminProdCB(action="edit_price", product_id=product.id).pack()),
            build_inline_button(text="🚚 تغییر حالت تحویل", callback_data=AdminProdCB(action="edit_mode", product_id=product.id).pack()),
        ],
        [
            build_inline_button(text=toggle_text, callback_data=AdminProdCB(action="toggle", product_id=product.id).pack()),
            build_inline_button(text="🗑 حذف محصول", callback_data=AdminProdCB(action="delete", product_id=product.id).pack(), style="danger"),
        ],
    ]
    if product.delivery_mode == DeliveryMode.AUTO_STOCK:
        rows.append([build_inline_button(text="📥 افزودن موجودی انبار", callback_data=AdminStockCB(action="add", product_id=product.id).pack(), style="primary")])
    rows.append([build_inline_button(text="⬅️ فهرست محصولات", callback_data=AdminProdCB(action="list").pack())])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def get_admin_currency_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                build_inline_button(text="💵 تغییر نرخ دلار", callback_data=AdminCurrCB(key="usd_rate_toman").pack()),
                build_inline_button(text="💎 تغییر نرخ تون (TON)", callback_data=AdminCurrCB(key="ton_rate_toman").pack()),
            ],
            [
                build_inline_button(text="📈 تغییر درصد سود", callback_data=AdminCurrCB(key="profit_margin_percent").pack()),
                build_inline_button(text="🔄 بازمحاسبه قیمت‌ها", callback_data=AdminCurrCB(key="recalc").pack(), style="primary"),
            ],
            [build_inline_button(text="⬅️ بازگشت به پنل مدیریت", callback_data=AdminCB(action="home").pack())],
        ]
    )


def get_admin_discounts_keyboard(codes: list[DiscountCode]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for d in codes:
        status_icon = "🟢" if d.is_active else "🔴"
        cap = "نامحدود" if d.max_uses == 0 else to_persian_digits(d.max_uses)
        builder.row(
            build_inline_button(
                text=f"{status_icon} {d.code} ({to_persian_digits(d.discount_percent)}٪) — {to_persian_digits(d.used_count)}/{cap}",
                callback_data=AdminDiscCB(action="toggle", code=d.code).pack(),
            )
        )
    builder.row(build_inline_button(text="➕ ایجاد کد تخفیف جدید", callback_data=AdminDiscCB(action="add").pack(), style="success"))
    builder.row(build_inline_button(text="⬅️ بازگشت به پنل مدیریت", callback_data=AdminCB(action="home").pack()))
    return builder.as_markup()


def get_admin_stock_keyboard(products: list[Product], stock_map: dict[int, int]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for p in products:
        qty = to_persian_digits(stock_map.get(p.id, 0))
        builder.row(
            build_inline_button(
                text=f"📦 {p.name} — موجودی: {qty} عدد",
                callback_data=AdminStockCB(action="add", product_id=p.id).pack(),
            )
        )
    builder.row(build_inline_button(text="⬅️ بازگشت به پنل مدیریت", callback_data=AdminCB(action="home").pack()))
    return builder.as_markup()


def get_admin_buttons_list_keyboard() -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for meta in BUTTON_CATALOG:
        cfg = get_button_config(meta.key)
        emoji_tag = " ⭐️" if cfg["emoji_id"] else ""
        builder.row(
            build_inline_button(
                text=f"{cfg['text']}{emoji_tag}",
                callback_data=AdminBtnCB(action="view", key=meta.key).pack(),
            )
        )
    builder.row(build_inline_button(text="⬅️ بازگشت به پنل مدیریت", callback_data=AdminCB(action="home").pack()))
    return builder.as_markup()


def get_admin_button_detail_keyboard(button_key: str) -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [
                build_inline_button(text="✏️ ویرایش متن", callback_data=AdminBtnCB(action="edit_text", key=button_key).pack()),
                build_inline_button(text="🎨 تغییر رنگ دکمه", callback_data=AdminBtnCB(action="style_menu", key=button_key).pack()),
            ],
            [
                build_inline_button(text="⭐️ ایموجی پرمیوم", callback_data=AdminBtnCB(action="edit_emoji", key=button_key).pack(), style="primary"),
                build_inline_button(text="🧹 حذف ایموجی پرمیوم", callback_data=AdminBtnCB(action="clear_emoji", key=button_key).pack()),
            ],
            [
                build_inline_button(text="🔄 بازگردانی پیش‌فرض", callback_data=AdminBtnCB(action="reset", key=button_key).pack(), style="danger"),
            ],
            [build_inline_button(text="⬅️ فهرست دکمه‌ها", callback_data=AdminBtnCB(action="list").pack())],
        ]
    )


def get_admin_button_style_keyboard(button_key: str) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for style_code, label in SUPPORTED_STYLES:
        builder.row(
            build_inline_button(
                text=label,
                callback_data=AdminBtnCB(action="set_style", key=button_key, extra=style_code).pack(),
                style=style_code,
            )
        )
    builder.row(build_inline_button(text="⬅️ بازگشت", callback_data=AdminBtnCB(action="view", key=button_key).pack()))
    return builder.as_markup()


def get_admin_force_join_keyboard(enabled: bool) -> InlineKeyboardMarkup:
    toggle_label = "🔴 خاموش کردن جوین اجباری" if enabled else "🟢 روشن کردن جوین اجباری"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [build_inline_button(text=toggle_label, callback_data=AdminFJCB(action="toggle").pack())],
            [
                build_inline_button(text="📢 تنظیم کانال (@...)", callback_data=AdminFJCB(action="set_channel").pack()),
                build_inline_button(text="🔗 تنظیم لینک عضویت", callback_data=AdminFJCB(action="set_link").pack()),
            ],
            [build_inline_button(text="⬅️ بازگشت به پنل مدیریت", callback_data=AdminCB(action="home").pack())],
        ]
    )


def get_admin_referral_keyboard(enabled: bool) -> InlineKeyboardMarkup:
    toggle_label = "🔴 غیرفعال کردن دعوت دوستان" if enabled else "🟢 فعال کردن دعوت دوستان"
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [build_inline_button(text=toggle_label, callback_data=AdminRefCB(action="toggle").pack())],
            [build_inline_button(text="💰 تغییر مبلغ هدیه هر دعوت", callback_data=AdminRefCB(action="set_reward").pack(), style="primary")],
            [build_inline_button(text="⬅️ بازگشت به پنل مدیریت", callback_data=AdminCB(action="home").pack())],
        ]
    )


def get_admin_pick_category_keyboard(categories: list[Category]) -> InlineKeyboardMarkup:
    builder = InlineKeyboardBuilder()
    for c in categories:
        builder.row(build_inline_button(text=f"📁 {c.name}", callback_data=AdminPickCB(kind="cat", value=str(c.id)).pack()))
    builder.row(build_inline_button(text="↩️ انصراف", callback_data=AdminCB(action="catalog").pack()))
    return builder.as_markup()


def get_admin_pick_pricing_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [build_inline_button(text="💰 قیمت ثابت (تومان)", callback_data=AdminPickCB(kind="pricing", value="fixed").pack())],
            [build_inline_button(text="💵 دلاری (محاسبه خودکار USD)", callback_data=AdminPickCB(kind="pricing", value="usd").pack())],
            [build_inline_button(text="💎 تونی (محاسبه خودکار TON)", callback_data=AdminPickCB(kind="pricing", value="ton").pack())],
            [build_inline_button(text="↩️ انصراف", callback_data=AdminCB(action="catalog").pack())],
        ]
    )


def get_admin_pick_product_type_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [build_inline_button(text="⭐️ استارز تلگرام", callback_data=AdminPickCB(kind="ptype", value="telegram_stars").pack())],
            [build_inline_button(text="💎 تلگرام پرمیوم", callback_data=AdminPickCB(kind="ptype", value="telegram_premium").pack())],
            [build_inline_button(text="🔐 اشتراک دیجیتال", callback_data=AdminPickCB(kind="ptype", value="subscription").pack())],
            [build_inline_button(text="👤 اکانت آماده", callback_data=AdminPickCB(kind="ptype", value="account").pack())],
        ]
    )


def get_admin_pick_required_input_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [build_inline_button(text="آیدی تلگرام (@username)", callback_data=AdminPickCB(kind="req", value="username").pack())],
            [build_inline_button(text="آدرس ایمیل شخصی", callback_data=AdminPickCB(kind="req", value="email").pack())],
            [build_inline_button(text="بدون نیاز به ورودی", callback_data=AdminPickCB(kind="req", value="none").pack())],
        ]
    )


def get_admin_pick_delivery_mode_keyboard(prefix_action: str = "dmode") -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        inline_keyboard=[
            [build_inline_button(text="✋ تحویل دستی توسط ادمین", callback_data=AdminPickCB(kind=prefix_action, value="manual").pack())],
            [build_inline_button(text="⚡ تحویل آنی از انبار اکانت/کد", callback_data=AdminPickCB(kind=prefix_action, value="auto_stock").pack())],
            [build_inline_button(text="🤖 تحویل خودکار (Fragment API)", callback_data=AdminPickCB(kind=prefix_action, value="api_fragment").pack())],
        ]
    )
