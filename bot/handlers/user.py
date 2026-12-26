"""هندلرهای سمت کاربر با کیبورد پایین صفحه (بدون دکمه شیشه‌ای)."""

from __future__ import annotations

import logging

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import CommandObject, CommandStart, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from config import Config
from database.db import Database
from database.models import DeliveryMode, OrderStatus
from filters.menu import MainMenuButtonFilter
from keyboards.reply import (
    BTN_BACK_TO_CATS,
    BTN_BACK_TO_PRODS,
    BTN_FORCE_JOIN_CHECK,
    BTN_HOME,
    get_categories_keyboard,
    get_force_join_keyboard,
    get_main_menu_keyboard,
    get_product_detail_keyboard,
    get_products_keyboard,
    get_wallet_menu_keyboard,
)
from middlewares.force_join import is_user_channel_member
from states import ShopStates, WalletStates
from utils.formatting import (
    DELIVERY_MODE_LABELS,
    ORDER_STATUS_LABELS,
    PRODUCT_TYPE_LABELS,
    REQUIRED_INPUT_LABELS,
    escape_html,
    format_toman,
    to_persian_digits,
)

logger = logging.getLogger("roobah_market.user")
router = Router(name="user_router")


async def _show_categories(message: Message, state: FSMContext, db: Database, config: Config) -> None:
    categories = await db.get_active_categories()
    if not categories:
        await state.clear()
        await message.answer(
            "در حال حاضر دسته‌بندی فعالی در فروشگاه ثبت نشده است. لطفاً کمی بعد دوباره سر بزنید.",
            reply_markup=get_main_menu_keyboard(),
        )
        return

    markup, cat_map = get_categories_keyboard(categories)
    await state.set_state(ShopStates.browsing_categories)
    await state.update_data(cat_map=cat_map)
    text = (
        f"🛒 <b>فروشگاه {escape_html(config.shop_name)}</b>\n\n"
        "یکی از دسته‌بندی‌های پایین صفحه را انتخاب کن تا محصولاتش را ببینی 👇"
    )
    await message.answer(text, reply_markup=markup)


async def _show_category_products(message: Message, state: FSMContext, db: Database, category_id: int) -> None:
    category = await db.get_category(category_id)
    if category is None or not category.is_active:
        await message.answer("این دسته‌بندی دیگر فعال نیست.")
        return

    products = await db.get_products_by_category(category.id)
    if not products:
        await message.answer(
            f"📁 <b>{escape_html(category.name)}</b>\n\nدر حال حاضر محصولی در این دسته‌بندی موجود نیست."
        )
        return

    stock_counts = await db.get_stock_counts_map()
    markup, prod_map = get_products_keyboard(products, stock_counts=stock_counts)
    await state.set_state(ShopStates.browsing_products)
    await state.update_data(current_category_id=category.id, prod_map=prod_map)
    text = (
        f"📁 دسته‌بندی: <b>{escape_html(category.name)}</b>\n\n"
        "از دکمه‌های پایین یک محصول را انتخاب کن تا توضیحات کامل، قیمت و شرایط خرید را ببینی 👇"
    )
    await message.answer(text, reply_markup=markup)


@router.message(CommandStart(), StateFilter("*"))
async def cmd_start(
    message: Message,
    command: CommandObject,
    state: FSMContext,
    db: Database,
    config: Config,
    bot: Bot,
) -> None:
    await state.clear()
    tg_user = message.from_user
    if tg_user is None:
        return

    referrer_id: int | None = None
    if command.args and command.args.startswith("ref_"):
        raw_ref = command.args[4:].strip()
        if raw_ref.isdigit():
            referrer_id = int(raw_ref)

    full_name = tg_user.full_name or "دوست عزیز"
    _, is_new, awarded = await db.register_user_with_referral(
        user_id=tg_user.id,
        username=tg_user.username,
        full_name=full_name,
        referrer_id=referrer_id,
    )

    if is_new and awarded > 0 and referrer_id:
        try:
            await bot.send_message(
                chat_id=referrer_id,
                text=(
                    f"🎉 <b>تبریک!</b>\n"
                    f"یک کاربر جدید با لینک دعوت شما عضو <b>{escape_html(config.shop_name)}</b> شد "
                    f"و مبلغ <b>{format_toman(awarded)}</b> هدیه به کیف پولتان اضافه گردید! 🎁"
                ),
            )
        except TelegramAPIError as exc:
            logger.warning("اطلاع‌رسانی هدیه دعوت به کاربر %s ناموفق بود: %s", referrer_id, exc)

    welcome_text = (
        f"سلام <b>{escape_html(full_name)}</b> عزیز! 👋\n"
        f"به فروشگاه <b>{escape_html(config.shop_name)}</b> خیلی خوش اومدی.\n\n"
        "اینجا می‌تونی اشتراک‌های دیجیتال مثل <b>تلگرام پرمیوم</b>، <b>استارز</b>، "
        "<b>ChatGPT Plus</b> و <b>اسپاتیفای</b> رو راحت، سریع و مطمئن تهیه کنی.\n\n"
        "از منوی پایین صفحه یکی از گزینه‌ها رو انتخاب کن 👇"
    )
    await message.answer(welcome_text, reply_markup=get_main_menu_keyboard())


@router.message(F.text == BTN_FORCE_JOIN_CHECK, StateFilter("*"))
async def handle_recheck_force_join(
    message: Message,
    state: FSMContext,
    db: Database,
    config: Config,
    bot: Bot,
) -> None:
    if message.from_user is None:
        return
    fj = await db.get_force_join_settings()
    if not fj["enabled"] or await is_user_channel_member(bot, fj["channel"], message.from_user.id):
        await state.clear()
        await message.answer(
            f"✅ عضویت شما تأیید شد! به <b>{escape_html(config.shop_name)}</b> خوش آمدید.\n"
            "حالا می‌تونی از منوی پایین فروشگاه استفاده کنی 👇",
            reply_markup=get_main_menu_keyboard(),
        )
        return

    channel_display = fj["link"] or fj["channel"]
    await message.answer(
        "هنوز عضویت شما در کانال تأیید نشده است.\n"
        f"لطفاً ابتدا در کانال {escape_html(channel_display)} عضو شوید و دوباره دکمه پایین را بزنید 👇",
        reply_markup=get_force_join_keyboard(),
    )


@router.message(F.text == BTN_HOME, StateFilter(None, ShopStates, WalletStates.menu))
async def handle_back_home(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("به منوی اصلی برگشتید 👇", reply_markup=get_main_menu_keyboard())


@router.message(MainMenuButtonFilter("btn_shop"), StateFilter(None, ShopStates, WalletStates.menu))
async def show_shop_categories(message: Message, state: FSMContext, db: Database, config: Config) -> None:
    await _show_categories(message, state, db, config)


@router.message(F.text == BTN_BACK_TO_CATS, StateFilter(ShopStates))
async def handle_back_to_categories(message: Message, state: FSMContext, db: Database, config: Config) -> None:
    await _show_categories(message, state, db, config)


@router.message(F.text == BTN_BACK_TO_PRODS, StateFilter(ShopStates.viewing_product))
async def handle_back_to_products(message: Message, state: FSMContext, db: Database, config: Config) -> None:
    data = await state.get_data()
    cat_id = int(data.get("current_category_id", 0) or 0)
    if cat_id <= 0:
        await _show_categories(message, state, db, config)
        return
    await _show_category_products(message, state, db, cat_id)


@router.message(ShopStates.browsing_categories, F.text)
async def handle_pick_category(message: Message, state: FSMContext, db: Database, config: Config) -> None:
    if not message.text:
        return
    data = await state.get_data()
    cat_map: dict[str, int] = data.get("cat_map") or {}
    cat_id = cat_map.get(message.text.strip())
    if not cat_id:
        await _show_categories(message, state, db, config)
        return
    await _show_category_products(message, state, db, int(cat_id))


@router.message(ShopStates.browsing_products, F.text)
async def handle_pick_product(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text:
        return
    data = await state.get_data()
    prod_map: dict[str, int] = data.get("prod_map") or {}
    prod_id = prod_map.get(message.text.strip())
    if not prod_id:
        await message.answer("لطفاً یکی از محصولات را از دکمه‌های پایین انتخاب کنید.")
        return

    product = await db.get_product(int(prod_id))
    if product is None or not product.is_active:
        await message.answer("این محصول دیگر در دسترس نیست.")
        return

    available_stock: int | None = None
    if product.delivery_mode == DeliveryMode.AUTO_STOCK:
        available_stock = await db.get_available_stock_count(product.id)

    type_label = PRODUCT_TYPE_LABELS.get(product.product_type.value, "محصول دیجیتال")
    delivery_label = DELIVERY_MODE_LABELS.get(product.delivery_mode.value, "دستی")
    input_label = REQUIRED_INPUT_LABELS.get(product.requires_input, product.requires_input)
    price_text = format_toman(product.price_toman)

    stock_line = ""
    if available_stock is not None:
        stock_line = (
            f"📦 موجودی انبار: <b>{to_persian_digits(available_stock)} عدد</b>\n"
            if available_stock > 0
            else "📦 موجودی انبار: <b>ناموجود</b>\n"
        )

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
    await state.set_state(ShopStates.viewing_product)
    await state.update_data(current_product_id=product.id, current_category_id=product.category_id)
    await message.answer(
        text,
        reply_markup=get_product_detail_keyboard(product, available_stock=available_stock),
    )


@router.message(ShopStates.viewing_product, MainMenuButtonFilter("btn_out_of_stock"))
async def handle_out_of_stock_tap(message: Message) -> None:
    await message.answer(
        "🚫 متأسفانه موجودی این محصول فعلاً تمام شده است. لطفاً کمی بعد دوباره سر بزنید یا به پشتیبانی پیام دهید."
    )


@router.message(MainMenuButtonFilter("btn_orders"), StateFilter(None, ShopStates, WalletStates.menu))
async def show_user_orders(message: Message, state: FSMContext, db: Database) -> None:
    await state.clear()
    tg_user = message.from_user
    if tg_user is None:
        return

    orders = await db.get_user_orders(tg_user.id, limit=10)
    if not orders:
        await message.answer(
            "📦 <b>سفارش‌های من</b>\n\n"
            "هنوز هیچ سفارشی ثبت نکردی!\n"
            "برای دیدن محصولات و اولین خرید، از دکمه «فروشگاه» در پایین استفاده کن 👇",
            reply_markup=get_main_menu_keyboard(),
        )
        return

    lines = ["📦 <b>۱۰ سفارش آخر شما:</b>"]
    for order, product_name in orders:
        status_label = ORDER_STATUS_LABELS.get(order.status.value, order.status.value)
        pay_tag = " (کیف پول)" if order.receipt_file_id == "WALLET_PAID" else ""
        block = (
            f"🔸 سفارش <b>#{to_persian_digits(order.id)}</b> — {escape_html(product_name)}{pay_tag}\n"
            f"   💰 مبلغ: {format_toman(order.amount_toman)}"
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

    await message.answer("\n\n".join(lines), reply_markup=get_main_menu_keyboard())


@router.message(MainMenuButtonFilter("btn_wallet"), StateFilter(None, ShopStates, WalletStates.menu))
async def show_wallet_profile(message: Message, state: FSMContext, db: Database) -> None:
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
    ref_count = await db.get_referral_count(tg_user.id)
    username_display = f"@{escape_html(user.username)}" if user.username else "ثبت نشده"

    await state.set_state(WalletStates.menu)
    text = (
        "💳 <b>کیف پول / حساب کاربری</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        f"👤 نام: <b>{escape_html(user.full_name)}</b>\n"
        f"🆔 شناسه عددی: <code>{user.user_id}</code>\n"
        f"🔗 آیدی تلگرام: {username_display}\n"
        f"💰 موجودی کیف پول: <b>{format_toman(user.balance)}</b>\n"
        f"📦 تعداد سفارش‌ها: {to_persian_digits(len(orders))} مورد\n"
        f"🎁 دوستان دعوت‌شده: {to_persian_digits(ref_count)} نفر\n"
        f"📅 تاریخ عضویت: <code>{escape_html(user.joined_at)}</code>"
    )
    await message.answer(text, reply_markup=get_wallet_menu_keyboard())


@router.message(MainMenuButtonFilter("btn_support"), StateFilter(None, ShopStates, WalletStates.menu))
async def show_support_info(message: Message, state: FSMContext, config: Config) -> None:
    await state.clear()
    text = (
        f"🎧 <b>پشتیبانی {escape_html(config.shop_name)}</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        "اگه سوالی درباره محصولات، نحوه فعالسازی یا سفارشت داری، خیلی راحت به ما پیام بده:\n\n"
        f"📩 آیدی پشتیبانی: {escape_html(config.support_username)}\n"
        "⏰ ساعات پاسخگویی: همه‌روزه از ساعت ۹ صبح تا ۱۱ شب"
    )
    await message.answer(text, reply_markup=get_main_menu_keyboard())
