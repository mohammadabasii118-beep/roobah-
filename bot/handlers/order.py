"""هندلرهای فرآیند خرید، اعمال کد تخفیف، پرداخت کارت‌به‌کارت و ارسال فیش."""

from __future__ import annotations

import logging

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from config import Config
from database.db import Database
from database.models import DeliveryMode, Order, OrderStatus, Product, User
from keyboards.inline import (
    ApplyDiscountCB,
    BuyCB,
    CancelDiscountCB,
    CancelOrderCB,
    get_admin_order_action_keyboard,
    get_back_to_categories_keyboard,
    get_cancel_order_keyboard,
    get_checkout_keyboard,
    get_discount_input_keyboard,
)
from keyboards.reply import BTN_ORDERS, BTN_SHOP, BTN_SUPPORT, BTN_WALLET
from states import OrderStates
from utils.formatting import DELIVERY_MODE_LABELS, escape_html, format_toman, to_persian_digits
from utils.validators import validate_email, validate_telegram_username

logger = logging.getLogger("roobah_market.orders")
router = Router(name="order_router")

_MAIN_MENU_BUTTONS = {BTN_SHOP, BTN_ORDERS, BTN_WALLET, BTN_SUPPORT}


def build_admin_order_caption(order: Order, product: Product, user: User) -> str:
    """ساخت کپشن کامل سفارش برای ارسال همراه فیش به مدیران."""
    order_num = to_persian_digits(order.id)
    price_text = format_toman(order.amount_toman)
    buyer_username = f"@{escape_html(user.username)}" if user.username else "ندارد"
    delivery_label = DELIVERY_MODE_LABELS.get(product.delivery_mode.value, "دستی")

    discount_line = ""
    if order.discount_code and order.discount_amount_toman > 0:
        discount_line = (
            f"🎟 کد تخفیف: <code>{escape_html(order.discount_code)}</code> "
            f"(-{format_toman(order.discount_amount_toman)})\n"
        )

    caption = (
        f"🧾 <b>سفارش جدید #{order_num}</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        f"👤 خریدار: <b>{escape_html(user.full_name)}</b> ({buyer_username})\n"
        f"🆔 شناسه عددی: <code>{user.user_id}</code>\n"
        f"🛍 محصول: <b>{escape_html(product.name)}</b>\n"
        f"🚚 تحویل: {delivery_label}\n"
        f"📝 اطلاعات مقصد: <code>{escape_html(order.target_info)}</code>\n"
        f"{discount_line}"
        f"💰 مبلغ نهایی: <b>{price_text}</b>\n"
        f"📅 زمان ثبت: <code>{escape_html(order.created_at)}</code>\n"
        "📌 وضعیت: 🕵️ در انتظار تأیید ادمین"
    )
    return caption[:1020]


def build_checkout_summary_text(order: Order, product: Product, config: Config) -> str:
    """ساخت متن خلاصه سفارش و مشخصات کارت‌به‌کارت (با یا بدون تخفیف)."""
    order_num = to_persian_digits(order.id)
    final_price = format_toman(order.amount_toman)

    discount_block = ""
    if order.discount_code and order.discount_amount_toman > 0:
        original_price = format_toman(order.amount_toman + order.discount_amount_toman)
        discount_amount = format_toman(order.discount_amount_toman)
        discount_block = (
            f"💵 قیمت اولیه: {original_price}\n"
            f"🎟 تخفیف (<code>{escape_html(order.discount_code)}</code>): -{discount_amount}\n"
        )

    return (
        f"🧾 <b>خلاصه سفارش #{order_num}</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        f"🛍 محصول: <b>{escape_html(product.name)}</b>\n"
        f"📝 اطلاعات مقصد: <code>{escape_html(order.target_info)}</code>\n"
        f"{discount_block}"
        f"💰 مبلغ قابل پرداخت: <b>{final_price}</b>\n"
        "📌 وضعیت: در انتظار پرداخت\n\n"
        "💳 <b>اطلاعات پرداخت کارت‌به‌کارت:</b>\n"
        f"شماره کارت: <code>{escape_html(config.card_number)}</code>\n"
        f"به نام: <b>{escape_html(config.card_holder_name)}</b>\n\n"
        "لطفاً دقیقاً مبلغ بالا را به شماره کارت واریز کنید و سپس <b>تصویر (عکس) فیش واریزی</b> را همین‌جا ارسال نمایید.\n"
        "<i>(برای کپی شماره کارت، یک‌بار روی آن بزنید.)</i>"
    )


async def _create_order_and_send_checkout(
    message: Message,
    state: FSMContext,
    db: Database,
    config: Config,
    user_id: int,
    product: Product,
    target_info: str,
) -> None:
    """ثبت سفارش اولیه در دیتابیس و نمایش خلاصه پرداخت کارت‌به‌کارت."""
    order = await db.create_order(
        user_id=user_id,
        product_id=product.id,
        target_info=target_info,
        amount_toman=product.price_toman,
        status=OrderStatus.PENDING_PAYMENT,
    )

    await state.set_state(OrderStates.waiting_receipt)
    await state.update_data(order_id=order.id)

    text = build_checkout_summary_text(order, product, config)
    await message.answer(text, reply_markup=get_checkout_keyboard(order.id, has_discount=False))


@router.callback_query(BuyCB.filter())
async def cb_start_buy(
    callback: CallbackQuery,
    callback_data: BuyCB,
    state: FSMContext,
    db: Database,
    config: Config,
) -> None:
    """شروع فرآیند خرید با بررسی موجودی انبار و نوع ورودی مورد نیاز."""
    if not isinstance(callback.message, Message) or callback.from_user is None:
        await callback.answer()
        return

    await state.clear()

    product = await db.get_product(callback_data.product_id)
    if product is None or not product.is_active:
        await callback.answer("این محصول در حال حاضر موجود نیست.", show_alert=True)
        return

    # بررسی دوباره موجودی انبار قبل از ایجاد سفارش
    if product.delivery_mode == DeliveryMode.AUTO_STOCK:
        qty = await db.get_available_stock_count(product.id)
        if qty <= 0:
            await callback.answer(
                "متأسفانه موجودی انبار این محصول به پایان رسیده است.",
                show_alert=True,
            )
            return

    await db.upsert_user(
        user_id=callback.from_user.id,
        username=callback.from_user.username,
        full_name=callback.from_user.full_name or "دوست عزیز",
    )

    await callback.answer()

    req_input = (product.requires_input or "none").strip().lower()
    safe_product = escape_html(product.name)

    if req_input == "username":
        await state.set_state(OrderStates.waiting_target_info)
        await state.update_data(product_id=product.id, requires_input="username")
        await callback.message.answer(
            f"🛍 خرید <b>{safe_product}</b>\n\n"
            "لطفاً <b>آیدی تلگرام مقصد</b> را با علامت @ ارسال کنید.\n"
            "مثال: <code>@ali_rezayi</code>",
            reply_markup=get_cancel_order_keyboard(order_id=0),
        )
        return

    if req_input == "email":
        await state.set_state(OrderStates.waiting_target_info)
        await state.update_data(product_id=product.id, requires_input="email")
        await callback.message.answer(
            f"🛍 خرید <b>{safe_product}</b>\n\n"
            "لطفاً <b>آدرس ایمیل شخصی</b> خود را برای فعالسازی اشتراک ارسال کنید.\n"
            "مثال: <code>example@gmail.com</code>",
            reply_markup=get_cancel_order_keyboard(order_id=0),
        )
        return

    await _create_order_and_send_checkout(
        message=callback.message,
        state=state,
        db=db,
        config=config,
        user_id=callback.from_user.id,
        product=product,
        target_info="تحویل اکانت آماده (بدون نیاز به ورودی)",
    )


@router.callback_query(ApplyDiscountCB.filter(), StateFilter("*"))
async def cb_ask_discount_code(
    callback: CallbackQuery,
    callback_data: ApplyDiscountCB,
    state: FSMContext,
    db: Database,
) -> None:
    """درخواست وارد کردن کد تخفیف از مشتری در مرحله پرداخت."""
    if callback.from_user is None or not isinstance(callback.message, Message):
        await callback.answer()
        return

    order = await db.get_order(callback_data.order_id)
    if order is None or order.user_id != callback.from_user.id or order.status != OrderStatus.PENDING_PAYMENT:
        await callback.answer("این سفارش دیگر امکان اعمال کد تخفیف ندارد.", show_alert=True)
        return

    await state.set_state(OrderStates.waiting_discount_code)
    await state.update_data(order_id=order.id)
    await callback.answer()
    await callback.message.answer(
        f"🎟 <b>اعمال کد تخفیف روی سفارش #{to_persian_digits(order.id)}</b>\n\n"
        "لطفاً کد تخفیف خود را ارسال کنید (به حروف بزرگ و کوچک حساس نیست):",
        reply_markup=get_discount_input_keyboard(order.id),
    )


@router.callback_query(CancelDiscountCB.filter(), StateFilter("*"))
async def cb_cancel_discount_input(
    callback: CallbackQuery,
    callback_data: CancelDiscountCB,
    state: FSMContext,
) -> None:
    """بازگشت از مرحله ورود کد تخفیف به مرحله انتظار برای عکس فیش."""
    await state.set_state(OrderStates.waiting_receipt)
    await state.update_data(order_id=callback_data.order_id)
    await callback.answer("برگشتید به مرحله ارسال فیش.")
    if isinstance(callback.message, Message):
        try:
            await callback.message.delete()
        except TelegramBadRequest:
            await callback.message.edit_text("لطفاً تصویر فیش واریزی خود را ارسال کنید.")


@router.message(OrderStates.waiting_discount_code, F.text)
async def handle_discount_code_input(
    message: Message,
    state: FSMContext,
    db: Database,
    config: Config,
) -> None:
    """بررسی و اعمال کد تخفیف و بازگرداندن کاربر به خلاصه جدید پرداخت."""
    if message.from_user is None or message.text is None:
        return

    data = await state.get_data()
    order_id = int(data.get("order_id", 0) or 0)
    if order_id <= 0:
        await state.clear()
        await message.answer("سفارش فعالی پیدا نشد.")
        return

    code_text = message.text.strip()
    if code_text in _MAIN_MENU_BUTTONS:
        await message.answer(
            "لطفاً کد تخفیف را بنویسید یا دکمه «↩️ بازگشت به پرداخت» را بزنید.",
            reply_markup=get_discount_input_keyboard(order_id),
        )
        return

    ok, msg, updated_order = await db.apply_discount_to_order(
        order_id=order_id,
        user_id=message.from_user.id,
        code=code_text,
    )
    if not ok or updated_order is None:
        await message.answer(
            f"⚠️ {escape_html(msg)}\n"
            "می‌توانید کد دیگری وارد کنید یا روی «↩️ بازگشت به پرداخت» بزنید:",
            reply_markup=get_discount_input_keyboard(order_id),
        )
        return

    product = await db.get_product(updated_order.product_id)
    await state.set_state(OrderStates.waiting_receipt)
    await state.update_data(order_id=updated_order.id)

    if product is None:
        await state.clear()
        await message.answer("خطا در بازیابی اطلاعات محصول.")
        return

    summary = build_checkout_summary_text(updated_order, product, config)
    await message.answer(
        f"✅ {escape_html(msg)}\n\n{summary}",
        reply_markup=get_checkout_keyboard(updated_order.id, has_discount=True),
    )


@router.message(OrderStates.waiting_discount_code)
async def handle_discount_invalid_type(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    order_id = int(data.get("order_id", 0) or 0)
    await message.answer(
        "⚠️ لطفاً کد تخفیف را به صورت <b>متن</b> ارسال کنید.",
        reply_markup=get_discount_input_keyboard(order_id),
    )


@router.callback_query(CancelOrderCB.filter(), StateFilter("*"))
async def cb_cancel_order(
    callback: CallbackQuery,
    callback_data: CancelOrderCB,
    state: FSMContext,
    db: Database,
) -> None:
    """لغو سفارش و پاکسازی وضعیت FSM."""
    if callback.from_user is None:
        await callback.answer()
        return

    data = await state.get_data()
    order_id = callback_data.order_id or int(data.get("order_id", 0) or 0)

    deleted = False
    if order_id > 0:
        deleted = await db.delete_pending_order(order_id=order_id, user_id=callback.from_user.id)

    await state.clear()

    if order_id > 0 and not deleted:
        order = await db.get_order(order_id)
        if order and order.status != OrderStatus.PENDING_PAYMENT:
            await callback.answer(
                "این سفارش قبلاً ثبت و برای بررسی ارسال شده است و قابل لغو نیست.",
                show_alert=True,
            )
            return

    await callback.answer("سفارش لغو شد.")
    if isinstance(callback.message, Message):
        try:
            await callback.message.edit_text(
                "❌ سفارش شما لغو شد.\n"
                "هر زمان مایل بودید می‌توانید دوباره از فروشگاه خرید کنید.",
                reply_markup=get_back_to_categories_keyboard(),
            )
        except TelegramBadRequest:
            await callback.message.answer(
                "❌ سفارش شما لغو شد.",
                reply_markup=get_back_to_categories_keyboard(),
            )


@router.message(OrderStates.waiting_target_info, F.text)
async def handle_target_info_input(
    message: Message,
    state: FSMContext,
    db: Database,
    config: Config,
) -> None:
    """دریافت و اعتبارسنجی آیدی تلگرام یا ایمیل مقصد."""
    if message.from_user is None or message.text is None:
        return

    raw_text = message.text.strip()
    data = await state.get_data()
    product_id = data.get("product_id")
    req_input = data.get("requires_input")

    if raw_text in _MAIN_MENU_BUTTONS:
        await message.answer(
            "شما در حال تکمیل سفارش هستید. لطفاً اطلاعات خواسته‌شده را ارسال کنید یا دکمه «❌ لغو سفارش» را بزنید.",
            reply_markup=get_cancel_order_keyboard(order_id=0),
        )
        return

    if not product_id:
        await state.clear()
        await message.answer(
            "اطلاعات سفارش منقضی شده است. لطفاً دوباره محصول را از فروشگاه انتخاب کنید.",
            reply_markup=get_back_to_categories_keyboard(),
        )
        return

    product = await db.get_product(int(product_id))
    if product is None or not product.is_active:
        await state.clear()
        await message.answer(
            "متأسفانه این محصول دیگر فعال نیست. لطفاً محصول دیگری انتخاب کنید.",
            reply_markup=get_back_to_categories_keyboard(),
        )
        return

    if req_input == "username":
        normalized = validate_telegram_username(raw_text)
        if normalized is None:
            await message.answer(
                "⚠️ فرمت آیدی تلگرام صحیح نیست!\n"
                "آیدی باید با حرف انگلیسی شروع شود و بین ۵ تا ۳۲ کاراکتر (حروف، عدد یا زیرخط) باشد.\n"
                "مثال صحیح: <code>@ali_rezayi</code>",
                reply_markup=get_cancel_order_keyboard(order_id=0),
            )
            return
    else:
        normalized = validate_email(raw_text)
        if normalized is None:
            await message.answer(
                "⚠️ فرمت ایمیل واردشده صحیح نیست!\n"
                "لطفاً یک ایمیل معتبر ارسال کنید.\n"
                "مثال صحیح: <code>example@gmail.com</code>",
                reply_markup=get_cancel_order_keyboard(order_id=0),
            )
            return

    await _create_order_and_send_checkout(
        message=message,
        state=state,
        db=db,
        config=config,
        user_id=message.from_user.id,
        product=product,
        target_info=normalized,
    )


@router.message(OrderStates.waiting_target_info)
async def handle_target_info_invalid_type(message: Message) -> None:
    await message.answer(
        "⚠️ لطفاً اطلاعات خواسته‌شده را به صورت <b>متن</b> ارسال کنید یا روی «❌ لغو سفارش» بزنید.",
        reply_markup=get_cancel_order_keyboard(order_id=0),
    )


@router.message(OrderStates.waiting_receipt, F.photo)
async def handle_receipt_photo(
    message: Message,
    state: FSMContext,
    db: Database,
    config: Config,
    bot: Bot,
) -> None:
    """ثبت عکس فیش، مصرف اتمیک کد تخفیف و ارسال خودکار به تمام مدیران."""
    if message.from_user is None or not message.photo:
        return

    data = await state.get_data()
    order_id = int(data.get("order_id", 0) or 0)
    if order_id <= 0:
        await state.clear()
        await message.answer(
            "سفارش فعالی پیدا نشد. لطفاً دوباره از فروشگاه اقدام کنید.",
            reply_markup=get_back_to_categories_keyboard(),
        )
        return

    receipt_file_id = message.photo[-1].file_id
    ok, result_msg = await db.attach_receipt(
        order_id=order_id,
        user_id=message.from_user.id,
        receipt_file_id=receipt_file_id,
    )
    await state.clear()

    if not ok:
        await message.answer(f"⚠️ {escape_html(result_msg)}")
        return

    order_num = to_persian_digits(order_id)
    logger.info("فیش سفارش #%s توسط کاربر %s ثبت شد.", order_id, message.from_user.id)
    await message.answer(
        f"✅ <b>فیش پرداخت سفارش #{order_num} با موفقیت دریافت شد!</b>\n\n"
        "وضعیت سفارش شما اکنون <b>«در انتظار تأیید ادمین»</b> است.\n"
        "به‌محض بررسی و تأیید پرداخت، نتیجه همین‌جا برای شما ارسال می‌شود. سپاس از اعتماد شما! 🙏",
        reply_markup=get_back_to_categories_keyboard(),
    )

    details = await db.get_order_with_details(order_id)
    if details is None:
        logger.error("سفارش #%s پس از ثبت فیش در دیتابیس یافت نشد.", order_id)
        return

    order, product, buyer = details
    caption = build_admin_order_caption(order, product, buyer)
    admin_markup = get_admin_order_action_keyboard(order.id)

    for admin_id in config.admin_ids:
        try:
            await bot.send_photo(
                chat_id=admin_id,
                photo=receipt_file_id,
                caption=caption,
                reply_markup=admin_markup,
            )
        except TelegramAPIError as exc:
            logger.warning("ارسال فیش سفارش #%s به ادمین %s ناموفق بود: %s", order.id, admin_id, exc)


@router.message(OrderStates.waiting_receipt)
async def handle_receipt_invalid_input(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    order_id = int(data.get("order_id", 0) or 0)
    await message.answer(
        "⚠️ لطفاً <b>تصویر (عکس) فیش واریزی</b> را ارسال کنید (نه متن یا فایل).\n"
        "می‌توانید کد تخفیف بزنید یا سفارش را لغو کنید:",
        reply_markup=get_checkout_keyboard(order_id=order_id, has_discount=False),
    )
