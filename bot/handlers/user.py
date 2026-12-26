"""هندلرهای سمت کاربر: شروع (/start)، فروشگاه با بررسی موجودی انبار، سفارش‌ها، کیف پول و پشتیبانی."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from config import Config
from database.db import Database
from database.models import DeliveryMode, OrderStatus
from keyboards.inline import (
    CategoryCB,
    NavCB,
    OutOfStockCB,
    ProductCB,
    get_back_to_categories_keyboard,
    get_categories_keyboard,
    get_product_detail_keyboard,
    get_products_keyboard,
)
from keyboards.reply import (
    BTN_ORDERS,
    BTN_SHOP,
    BTN_SUPPORT,
    BTN_WALLET,
    get_main_menu_keyboard,
)
from utils.formatting import (
    DELIVERY_MODE_LABELS,
    ORDER_STATUS_LABELS,
    PRODUCT_TYPE_LABELS,
    REQUIRED_INPUT_LABELS,
    escape_html,
    format_toman,
    to_persian_digits,
)

router = Router(name="user_router")


async def _safe_edit_text(
    message: Message,
    text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> None:
    """ویرایش امن پیام برای جلوگیری از خطا هنگام کلیک تکراری."""
    try:
        await message.edit_text(text=text, reply_markup=reply_markup)
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc).lower():
            raise


@router.message(CommandStart(), StateFilter("*"))
async def cmd_start(message: Message, state: FSMContext, db: Database, config: Config) -> None:
    """پاکسازی وضعیت قبلی، ثبت کاربر و نمایش منوی اصلی فروشگاه."""
    await state.clear()

    tg_user = message.from_user
    if tg_user is None:
        return

    full_name = tg_user.full_name or "دوست عزیز"
    await db.upsert_user(
        user_id=tg_user.id,
        username=tg_user.username,
        full_name=full_name,
    )

    safe_name = escape_html(full_name)
    safe_shop = escape_html(config.shop_name)

    welcome_text = (
        f"سلام <b>{safe_name}</b> عزیز! 👋\n"
        f"به فروشگاه <b>{safe_shop}</b> خیلی خوش اومدی.\n\n"
        "اینجا می‌تونی اشتراک‌های دیجیتال مثل <b>تلگرام پرمیوم</b>، <b>استارز</b>، "
        "<b>ChatGPT Plus</b> و <b>اسپاتیفای</b> رو راحت، سریع و مطمئن تهیه کنی.\n\n"
        "از منوی پایین صفحه یکی از گزینه‌ها رو انتخاب کن 👇"
    )
    await message.answer(welcome_text, reply_markup=get_main_menu_keyboard())


@router.message(F.text == BTN_SHOP)
async def show_shop_categories(message: Message, db: Database, config: Config) -> None:
    """نمایش دسته‌بندی‌های فعال فروشگاه."""
    categories = await db.get_active_categories()
    if not categories:
        await message.answer(
            "در حال حاضر دسته‌بندی فعالی در فروشگاه ثبت نشده است. لطفاً کمی بعد دوباره سر بزنید."
        )
        return

    safe_shop = escape_html(config.shop_name)
    text = (
        f"🛒 <b>فروشگاه {safe_shop}</b>\n\n"
        "یکی از دسته‌بندی‌های زیر رو انتخاب کن تا محصولاتش رو ببینی:"
    )
    await message.answer(text, reply_markup=get_categories_keyboard(categories))


@router.callback_query(NavCB.filter(F.target == "categories"))
async def cb_back_to_categories(callback: CallbackQuery, db: Database, config: Config) -> None:
    """بازگشت به فهرست دسته‌بندی‌ها."""
    await callback.answer()
    if not isinstance(callback.message, Message):
        return

    categories = await db.get_active_categories()
    if not categories:
        await _safe_edit_text(
            callback.message,
            "در حال حاضر دسته‌بندی فعالی در فروشگاه موجود نیست.",
        )
        return

    safe_shop = escape_html(config.shop_name)
    text = (
        f"🛒 <b>فروشگاه {safe_shop}</b>\n\n"
        "یکی از دسته‌بندی‌های زیر رو انتخاب کن تا محصولاتش رو ببینی:"
    )
    await _safe_edit_text(
        callback.message,
        text,
        reply_markup=get_categories_keyboard(categories),
    )


@router.callback_query(NavCB.filter(F.target == "close"))
async def cb_close_inline_menu(callback: CallbackQuery) -> None:
    """بستن پیام منوی شیشه‌ای."""
    await callback.answer("منو بسته شد.")
    if isinstance(callback.message, Message):
        try:
            await callback.message.delete()
        except TelegramBadRequest:
            await _safe_edit_text(callback.message, "منوی فروشگاه بسته شد.")


@router.callback_query(CategoryCB.filter())
async def cb_show_category_products(
    callback: CallbackQuery,
    callback_data: CategoryCB,
    db: Database,
) -> None:
    """نمایش محصولات فعال یک دسته‌بندی همراه با وضعیت موجودی انبار."""
    if not isinstance(callback.message, Message):
        await callback.answer()
        return

    category = await db.get_category(callback_data.category_id)
    if category is None or not category.is_active:
        await callback.answer("این دسته‌بندی دیگر فعال نیست.", show_alert=True)
        return

    products = await db.get_products_by_category(category.id)
    stock_counts = await db.get_stock_counts_map()
    await callback.answer()

    safe_cat_name = escape_html(category.name)
    if not products:
        await _safe_edit_text(
            callback.message,
            f"📁 <b>{safe_cat_name}</b>\n\nدر حال حاضر محصولی در این دسته‌بندی موجود نیست.",
            reply_markup=get_back_to_categories_keyboard(),
        )
        return

    text = (
        f"📁 دسته‌بندی: <b>{safe_cat_name}</b>\n\n"
        "روی هر محصول بزن تا توضیحات کامل، قیمت و شرایط خریدش رو ببینی:"
    )
    await _safe_edit_text(
        callback.message,
        text,
        reply_markup=get_products_keyboard(products, stock_counts=stock_counts),
    )


@router.callback_query(ProductCB.filter())
async def cb_show_product_detail(
    callback: CallbackQuery,
    callback_data: ProductCB,
    db: Database,
) -> None:
    """نمایش جزئیات کامل محصول همراه با موجودی انبار (برای auto_stock)."""
    if not isinstance(callback.message, Message):
        await callback.answer()
        return

    product = await db.get_product(callback_data.product_id)
    if product is None or not product.is_active:
        await callback.answer("این محصول دیگر در دسترس نیست.", show_alert=True)
        return

    available_stock: int | None = None
    if product.delivery_mode == DeliveryMode.AUTO_STOCK:
        available_stock = await db.get_available_stock_count(product.id)

    await callback.answer()

    type_label = PRODUCT_TYPE_LABELS.get(product.product_type.value, "محصول دیجیتال")
    delivery_label = DELIVERY_MODE_LABELS.get(product.delivery_mode.value, "دستی")
    input_label = REQUIRED_INPUT_LABELS.get(product.requires_input, product.requires_input)
    price_text = format_toman(product.price_toman)

    stock_line = ""
    if available_stock is not None:
        if available_stock > 0:
            stock_line = f"📦 موجودی انبار: <b>{to_persian_digits(available_stock)} عدد</b>\n"
        else:
            stock_line = "📦 موجودی انبار: <b>ناموجود</b>\n"

    text = (
        f"🛍 <b>{escape_html(product.name)}</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        f"📂 نوع محصول: {type_label}\n"
        f"🚚 نحوه تحویل: {delivery_label}\n"
        f"{stock_line}"
        f"💰 قیمت: <b>{price_text}</b>\n"
        f"📝 اطلاعات مورد نیاز: {escape_html(input_label)}\n\n"
        f"📋 <b>توضیحات:</b>\n{escape_html(product.description)}"
    )
    await _safe_edit_text(
        callback.message,
        text,
        reply_markup=get_product_detail_keyboard(product, available_stock=available_stock),
    )


@router.callback_query(OutOfStockCB.filter())
async def cb_product_out_of_stock(callback: CallbackQuery) -> None:
    """اعلام ناموجودی محصول انبار خودکار."""
    await callback.answer(
        "متأسفانه موجودی این محصول فعلاً تمام شده است. لطفاً کمی بعد دوباره سر بزنید یا به پشتیبانی پیام دهید.",
        show_alert=True,
    )


@router.message(F.text == BTN_ORDERS)
async def show_user_orders(message: Message, db: Database) -> None:
    """نمایش ۱۰ سفارش آخر کاربر با وضعیت فارسی، تخفیف و کد تحویل."""
    tg_user = message.from_user
    if tg_user is None:
        return

    orders = await db.get_user_orders(tg_user.id, limit=10)
    if not orders:
        await message.answer(
            "📦 <b>سفارش‌های من</b>\n\n"
            "هنوز هیچ سفارشی ثبت نکردی!\n"
            "برای دیدن محصولات و اولین خرید، دکمه زیر رو بزن:",
            reply_markup=get_back_to_categories_keyboard(),
        )
        return

    lines = ["📦 <b>۱۰ سفارش آخر شما:</b>"]
    for order, product_name in orders:
        status_label = ORDER_STATUS_LABELS.get(order.status.value, order.status.value)
        order_num = to_persian_digits(order.id)
        price_text = format_toman(order.amount_toman)

        block = (
            f"🔸 سفارش <b>#{order_num}</b> — {escape_html(product_name)}\n"
            f"   💰 مبلغ پرداختی: {price_text}"
        )
        if order.discount_code and order.discount_amount_toman > 0:
            block += f" (تخفیف <code>{escape_html(order.discount_code)}</code>: {format_toman(order.discount_amount_toman)})"
        block += (
            f"\n   📝 مقصد: <code>{escape_html(order.target_info)}</code>\n"
            f"   📌 وضعیت: {status_label}\n"
            f"   📅 تاریخ: <code>{escape_html(order.created_at)}</code>"
        )
        if order.delivery_ref:
            block += f"\n   🔖 کد پیگیری تحویل: <code>{escape_html(order.delivery_ref)}</code>"
        if order.admin_note:
            note_title = "دلیل رد" if order.status == OrderStatus.REJECTED else "پیام تحویل"
            block += f"\n   💬 {note_title}: {escape_html(order.admin_note)}"

        lines.append(block)

    await message.answer("\n\n".join(lines), reply_markup=get_back_to_categories_keyboard())


@router.message(F.text == BTN_WALLET)
async def show_wallet_profile(message: Message, db: Database) -> None:
    """نمایش اطلاعات حساب کاربری و موجودی کیف پول به تومان."""
    tg_user = message.from_user
    if tg_user is None:
        return

    user = await db.get_user(tg_user.id)
    if user is None:
        user = await db.upsert_user(
            user_id=tg_user.id,
            username=tg_user.username,
            full_name=tg_user.full_name or "دوست عزیز",
        )

    orders = await db.get_user_orders(tg_user.id, limit=100)
    username_display = f"@{escape_html(user.username)}" if user.username else "ثبت نشده"
    balance_text = format_toman(user.balance)
    order_count = to_persian_digits(len(orders))

    text = (
        "💳 <b>کیف پول / حساب کاربری</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        f"👤 نام: <b>{escape_html(user.full_name)}</b>\n"
        f"🆔 شناسه عددی: <code>{user.user_id}</code>\n"
        f"🔗 آیدی تلگرام: {username_display}\n"
        f"💰 موجودی کیف پول: <b>{balance_text}</b>\n"
        f"📦 تعداد سفارش‌ها: {order_count} مورد\n"
        f"📅 تاریخ عضویت: <code>{escape_html(user.joined_at)}</code>"
    )
    await message.answer(text)


@router.message(F.text == BTN_SUPPORT)
async def show_support_info(message: Message, config: Config) -> None:
    """نمایش اطلاعات تماس پشتیبانی فروشگاه."""
    text = (
        f"🎧 <b>پشتیبانی {escape_html(config.shop_name)}</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        "اگه سوالی درباره محصولات، نحوه فعالسازی یا سفارشت داری، خیلی راحت به ما پیام بده:\n\n"
        f"📩 آیدی پشتیبانی: {escape_html(config.support_username)}\n"
        "⏰ ساعات پاسخگویی: همه‌روزه از ساعت ۹ صبح تا ۱۱ شب"
    )
    await message.answer(text)
