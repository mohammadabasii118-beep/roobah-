"""هندلرهای فرآیند خرید، کد تخفیف، پرداخت کارت‌به‌کارت و پرداخت آنی با کیف پول — فقط کیبورد پایین صفحه."""

from __future__ import annotations

import logging

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from config import Config
from database.db import Database
from database.models import DeliveryMode, Order, OrderStatus, Product, User
from filters.menu import MainMenuButtonFilter
from keyboards.reply import (
    BTN_BACK_TO_CHECKOUT,
    get_admin_receipt_alert_keyboard,
    get_cancel_order_keyboard,
    get_checkout_keyboard,
    get_discount_input_keyboard,
    get_main_menu_button_texts,
    get_main_menu_keyboard,
)
from services.fragment_api import FragmentDeliveryService
from states import OrderStates, ShopStates
from utils.buttons import get_button_text
from utils.formatting import DELIVERY_MODE_LABELS, escape_html, format_toman, to_persian_digits
from utils.validators import validate_email, validate_telegram_username

logger = logging.getLogger("roobah_market.orders")
router = Router(name="order_router")


def build_admin_order_caption(order: Order, product: Product, user: User) -> str:
    order_num = to_persian_digits(order.id)
    price_text = format_toman(order.amount_toman)
    buyer_username = f"@{escape_html(user.username)}" if user.username else "ندارد"
    delivery_label = DELIVERY_MODE_LABELS.get(product.delivery_mode.value, "دستی")
    pay_method = "💳 پرداخت از کیف پول" if order.receipt_file_id == "WALLET_PAID" else "🧾 فیش کارت‌به‌کارت"

    discount_line = ""
    if order.discount_code and order.discount_amount_toman > 0:
        discount_line = (
            f"🎟 کد تخفیف: <code>{escape_html(order.discount_code)}</code> "
            f"(-{format_toman(order.discount_amount_toman)})\n"
        )

    caption = (
        f"🧾 <b>سفارش جدید #{order_num}</b> ({pay_method})\n"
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
        "مبلغ را واریز کرده و <b>عکس فیش واریزی</b> را ارسال کنید، یا اگر موجودی کیف پول کافی دارید از دکمه پرداخت فوری پایین صفحه استفاده نمایید.\n"
        "<i>(برای کپی شماره کارت، یک‌بار روی آن بزنید.)</i>"
    )


async def _send_checkout_screen(
    message: Message,
    state: FSMContext,
    order: Order,
    product: Product,
    config: Config,
    balance: int,
    prefix: str = "",
) -> None:
    markup, wallet_pay_label = get_checkout_keyboard(
        has_discount=bool(order.discount_code),
        can_pay_from_wallet=balance >= order.amount_toman,
        wallet_balance=balance,
    )
    await state.set_state(OrderStates.waiting_receipt)
    await state.update_data(order_id=order.id, wallet_pay_label=wallet_pay_label)
    summary = build_checkout_summary_text(order, product, config)
    text = f"{prefix}\n\n{summary}" if prefix else summary
    await message.answer(text, reply_markup=markup)


async def _create_order_and_send_checkout(
    message: Message,
    state: FSMContext,
    db: Database,
    config: Config,
    user_id: int,
    product: Product,
    target_info: str,
) -> None:
    order = await db.create_order(
        user_id=user_id,
        product_id=product.id,
        target_info=target_info,
        amount_toman=product.price_toman,
        status=OrderStatus.PENDING_PAYMENT,
    )
    user = await db.get_user(user_id)
    balance = user.balance if user else 0
    await _send_checkout_screen(message, state, order, product, config, balance)


@router.message(ShopStates.viewing_product, MainMenuButtonFilter("btn_buy"))
async def handle_start_buy(
    message: Message,
    state: FSMContext,
    db: Database,
    config: Config,
) -> None:
    if message.from_user is None:
        return
    data = await state.get_data()
    product_id = int(data.get("current_product_id", 0) or 0)
    product = await db.get_product(product_id) if product_id > 0 else None
    if product is None or not product.is_active:
        await state.clear()
        await message.answer("این محصول در حال حاضر موجود نیست.", reply_markup=get_main_menu_keyboard())
        return

    if product.delivery_mode == DeliveryMode.AUTO_STOCK:
        if await db.get_available_stock_count(product.id) <= 0:
            await message.answer("متأسفانه موجودی انبار این محصول به پایان رسیده است.")
            return

    await db.upsert_user(
        user_id=message.from_user.id,
        username=message.from_user.username,
        full_name=message.from_user.full_name or "دوست عزیز",
    )

    req_input = (product.requires_input or "none").strip().lower()
    safe_product = escape_html(product.name)

    if req_input == "username":
        await state.set_state(OrderStates.waiting_target_info)
        await state.update_data(product_id=product.id, requires_input="username", order_id=0)
        await message.answer(
            f"🛍 خرید <b>{safe_product}</b>\n\n"
            "لطفاً <b>آیدی تلگرام مقصد</b> را با علامت @ ارسال کنید.\n"
            "مثال: <code>@ali_rezayi</code>",
            reply_markup=get_cancel_order_keyboard(),
        )
        return

    if req_input == "email":
        await state.set_state(OrderStates.waiting_target_info)
        await state.update_data(product_id=product.id, requires_input="email", order_id=0)
        await message.answer(
            f"🛍 خرید <b>{safe_product}</b>\n\n"
            "لطفاً <b>آدرس ایمیل شخصی</b> خود را برای فعالسازی اشتراک ارسال کنید.\n"
            "مثال: <code>example@gmail.com</code>",
            reply_markup=get_cancel_order_keyboard(),
        )
        return

    await _create_order_and_send_checkout(
        message=message,
        state=state,
        db=db,
        config=config,
        user_id=message.from_user.id,
        product=product,
        target_info="تحویل اکانت آماده (بدون نیاز به ورودی)",
    )


@router.message(OrderStates.waiting_target_info, MainMenuButtonFilter("btn_cancel_order"))
@router.message(OrderStates.waiting_receipt, MainMenuButtonFilter("btn_cancel_order"))
@router.message(OrderStates.waiting_discount_code, MainMenuButtonFilter("btn_cancel_order"))
async def handle_cancel_order(message: Message, state: FSMContext, db: Database) -> None:
    if message.from_user is None:
        return
    data = await state.get_data()
    order_id = int(data.get("order_id", 0) or 0)
    if order_id > 0:
        await db.delete_pending_order(order_id=order_id, user_id=message.from_user.id)
    await state.clear()
    await message.answer(
        "❌ سفارش شما لغو شد.\nهر زمان مایل بودید می‌توانید دوباره از فروشگاه خرید کنید.",
        reply_markup=get_main_menu_keyboard(),
    )


@router.message(OrderStates.waiting_target_info, F.text)
async def handle_target_info_input(
    message: Message,
    state: FSMContext,
    db: Database,
    config: Config,
) -> None:
    if message.from_user is None or message.text is None:
        return

    raw_text = message.text.strip()
    data = await state.get_data()
    product_id = data.get("product_id")
    req_input = data.get("requires_input")

    if raw_text in get_main_menu_button_texts():
        await message.answer(
            "شما در حال تکمیل سفارش هستید. لطفاً اطلاعات خواسته‌شده را ارسال کنید یا دکمه لغو سفارش را بزنید.",
            reply_markup=get_cancel_order_keyboard(),
        )
        return

    if not product_id:
        await state.clear()
        await message.answer("اطلاعات سفارش منقضی شده است.", reply_markup=get_main_menu_keyboard())
        return

    product = await db.get_product(int(product_id))
    if product is None or not product.is_active:
        await state.clear()
        await message.answer("متأسفانه این محصول دیگر فعال نیست.", reply_markup=get_main_menu_keyboard())
        return

    if req_input == "username":
        normalized = validate_telegram_username(raw_text)
        if normalized is None:
            await message.answer(
                "⚠️ فرمت آیدی تلگرام صحیح نیست!\nمثال صحیح: <code>@ali_rezayi</code>",
                reply_markup=get_cancel_order_keyboard(),
            )
            return
    else:
        normalized = validate_email(raw_text)
        if normalized is None:
            await message.answer(
                "⚠️ فرمت ایمیل واردشده صحیح نیست!\nمثال صحیح: <code>example@gmail.com</code>",
                reply_markup=get_cancel_order_keyboard(),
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
        "⚠️ لطفاً اطلاعات خواسته‌شده را به صورت <b>متن</b> ارسال کنید یا سفارش را لغو کنید.",
        reply_markup=get_cancel_order_keyboard(),
    )


@router.message(OrderStates.waiting_receipt, F.photo)
async def handle_receipt_photo(
    message: Message,
    state: FSMContext,
    db: Database,
    config: Config,
    bot: Bot,
) -> None:
    if message.from_user is None or not message.photo:
        return

    data = await state.get_data()
    order_id = int(data.get("order_id", 0) or 0)
    if order_id <= 0:
        await state.clear()
        await message.answer("سفارش فعالی پیدا نشد.", reply_markup=get_main_menu_keyboard())
        return

    receipt_file_id = message.photo[-1].file_id
    ok, result_msg = await db.attach_receipt(order_id, message.from_user.id, receipt_file_id)
    await state.clear()

    if not ok:
        await message.answer(f"⚠️ {escape_html(result_msg)}", reply_markup=get_main_menu_keyboard())
        return

    order_num = to_persian_digits(order_id)
    await message.answer(
        f"✅ <b>فیش پرداخت سفارش #{order_num} با موفقیت دریافت شد!</b>\n\n"
        "وضعیت سفارش شما اکنون <b>«در انتظار تأیید ادمین»</b> است.\n"
        "به‌محض بررسی و تأیید پرداخت، نتیجه همین‌جا برای شما ارسال می‌شود. 🙏",
        reply_markup=get_main_menu_keyboard(),
    )

    details = await db.get_order_with_details(order_id)
    if details is None:
        return

    order, product, buyer = details
    caption = build_admin_order_caption(order, product, buyer)
    admin_markup = get_admin_receipt_alert_keyboard(order.id)

    for admin_id in config.admin_ids:
        try:
            await bot.send_photo(chat_id=admin_id, photo=receipt_file_id, caption=caption, reply_markup=admin_markup)
        except TelegramAPIError as exc:
            logger.warning("ارسال فیش سفارش #%s به ادمین %s ناموفق بود: %s", order.id, admin_id, exc)


@router.message(OrderStates.waiting_receipt, F.text)
async def handle_checkout_buttons(
    message: Message,
    state: FSMContext,
    db: Database,
    config: Config,
    bot: Bot,
    fragment_service: FragmentDeliveryService,
) -> None:
    if message.from_user is None or not message.text:
        return

    text = message.text.strip()
    data = await state.get_data()
    order_id = int(data.get("order_id", 0) or 0)
    wallet_pay_label = str(data.get("wallet_pay_label") or "")

    if order_id <= 0:
        await state.clear()
        await message.answer("سفارش فعالی پیدا نشد.", reply_markup=get_main_menu_keyboard())
        return

    # ---------- پرداخت فوری از کیف پول ----------
    if (wallet_pay_label and text == wallet_pay_label) or text.startswith("💳 پرداخت فوری از کیف پول"):
        ok, msg, new_balance = await db.pay_order_from_wallet(order_id, message.from_user.id)
        if not ok:
            await message.answer(f"⚠️ {escape_html(msg)}")
            return

        await state.clear()
        details = await db.get_order_with_details(order_id)
        if details is None:
            await message.answer("✅ پرداخت با کیف پول انجام شد.", reply_markup=get_main_menu_keyboard())
            return

        order, product, buyer = details
        order_num = to_persian_digits(order.id)

        if product.delivery_mode == DeliveryMode.AUTO_STOCK:
            status_code, stock_content = await db.claim_stock_and_complete_order(order.id)
            if status_code == "ok":
                await message.answer(
                    f"🎉 <b>پرداخت از کیف پول موفق بود و سفارش #{order_num} تحویل داده شد!</b>\n"
                    "━━━━━━━━━━━━━━━━\n"
                    f"🛍 محصول: <b>{escape_html(product.name)}</b>\n"
                    f"💰 موجودی باقی‌مانده کیف پول: <b>{format_toman(new_balance)}</b>\n\n"
                    "🔐 <b>اطلاعات اکانت / کد تحویلی شما:</b>\n"
                    f"<code>{escape_html(stock_content or '')}</code>",
                    reply_markup=get_main_menu_keyboard(),
                )
                return

        if product.delivery_mode == DeliveryMode.API_FRAGMENT:
            from handlers.admin import execute_fragment_delivery

            f_ok, f_msg = await execute_fragment_delivery(
                bot=bot,
                db=db,
                fragment_service=fragment_service,
                admin_full_name="سیستم خودکار (کیف پول)",
                order=order,
                product=product,
                buyer=buyer,
                admin_chat_id=None,
                admin_message_id=None,
                has_photo=False,
            )
            if f_ok:
                await message.answer(
                    f"✅ پرداخت از کیف پول انجام شد!\n"
                    f"💰 موجودی باقی‌مانده: <b>{format_toman(new_balance)}</b>\n\n{escape_html(f_msg)}",
                    reply_markup=get_main_menu_keyboard(),
                )
                return

        await message.answer(
            f"✅ <b>پرداخت سفارش #{order_num} از کیف پول با موفقیت انجام شد!</b>\n"
            f"💰 موجودی باقی‌مانده کیف پول: <b>{format_toman(new_balance)}</b>\n\n"
            "سفارش شما برای تکمیل و تحویل به مدیر ارسال شد.",
            reply_markup=get_main_menu_keyboard(),
        )
        caption = build_admin_order_caption(order, product, buyer)
        admin_markup = get_admin_receipt_alert_keyboard(order.id)
        for admin_id in config.admin_ids:
            try:
                await bot.send_message(chat_id=admin_id, text=caption, reply_markup=admin_markup)
            except TelegramAPIError as exc:
                logger.warning("اطلاع‌رسانی سفارش کیف پول #%s به ادمین %s ناموفق بود: %s", order.id, admin_id, exc)
        return

    # ---------- اعمال / تغییر کد تخفیف ----------
    discount_texts = {
        get_button_text("btn_apply_discount"),
        "🎟 اعمال کد تخفیف",
        "🎟 تغییر کد تخفیف",
    }
    if text in discount_texts:
        order = await db.get_order(order_id)
        if order is None or order.user_id != message.from_user.id or order.status != OrderStatus.PENDING_PAYMENT:
            await state.clear()
            await message.answer("این سفارش دیگر امکان اعمال کد تخفیف ندارد.", reply_markup=get_main_menu_keyboard())
            return

        await state.set_state(OrderStates.waiting_discount_code)
        await message.answer(
            f"🎟 <b>اعمال کد تخفیف روی سفارش #{to_persian_digits(order.id)}</b>\n\n"
            "لطفاً کد تخفیف خود را تایپ و ارسال کنید:",
            reply_markup=get_discount_input_keyboard(),
        )
        return

    # ---------- ورودی متنی نامعتبر در صفحه ارسال فیش ----------
    order = await db.get_order(order_id)
    product = await db.get_product(order.product_id) if order else None
    user = await db.get_user(message.from_user.id)
    if order and product:
        await _send_checkout_screen(
            message,
            state,
            order,
            product,
            config,
            user.balance if user else 0,
            prefix="⚠️ لطفاً <b>تصویر (عکس) فیش واریزی</b> را ارسال کنید یا از دکمه‌های پایین استفاده نمایید.",
        )


@router.message(OrderStates.waiting_receipt)
async def handle_receipt_invalid_input(message: Message, state: FSMContext, db: Database, config: Config) -> None:
    if message.from_user is None:
        return
    data = await state.get_data()
    order_id = int(data.get("order_id", 0) or 0)
    order = await db.get_order(order_id) if order_id > 0 else None
    product = await db.get_product(order.product_id) if order else None
    user = await db.get_user(message.from_user.id)
    if order and product:
        await _send_checkout_screen(
            message,
            state,
            order,
            product,
            config,
            user.balance if user else 0,
            prefix="⚠️ لطفاً <b>تصویر (عکس) فیش واریزی</b> را ارسال کنید.",
        )
    else:
        await state.clear()
        await message.answer("سفارش فعالی پیدا نشد.", reply_markup=get_main_menu_keyboard())


@router.message(OrderStates.waiting_discount_code, F.text == BTN_BACK_TO_CHECKOUT)
async def handle_back_from_discount(message: Message, state: FSMContext, db: Database, config: Config) -> None:
    if message.from_user is None:
        return
    data = await state.get_data()
    order_id = int(data.get("order_id", 0) or 0)
    order = await db.get_order(order_id) if order_id > 0 else None
    product = await db.get_product(order.product_id) if order else None
    user = await db.get_user(message.from_user.id)
    if not order or not product:
        await state.clear()
        await message.answer("سفارش فعالی پیدا نشد.", reply_markup=get_main_menu_keyboard())
        return
    await _send_checkout_screen(message, state, order, product, config, user.balance if user else 0)


@router.message(OrderStates.waiting_discount_code, F.text)
async def handle_discount_code_input(
    message: Message,
    state: FSMContext,
    db: Database,
    config: Config,
) -> None:
    if message.from_user is None or message.text is None:
        return
    data = await state.get_data()
    order_id = int(data.get("order_id", 0) or 0)
    if order_id <= 0:
        await state.clear()
        await message.answer("سفارش فعالی پیدا نشد.", reply_markup=get_main_menu_keyboard())
        return

    code_text = message.text.strip()
    if code_text in get_main_menu_button_texts():
        await message.answer(
            "لطفاً کد تخفیف را بنویسید یا دکمه «↩️ بازگشت به پرداخت» را بزنید.",
            reply_markup=get_discount_input_keyboard(),
        )
        return

    ok, msg, updated_order = await db.apply_discount_to_order(order_id, message.from_user.id, code_text)
    if not ok or updated_order is None:
        await message.answer(
            f"⚠️ {escape_html(msg)}\nمی‌توانید کد دیگری وارد کنید یا روی «↩️ بازگشت به پرداخت» بزنید:",
            reply_markup=get_discount_input_keyboard(),
        )
        return

    product = await db.get_product(updated_order.product_id)
    user = await db.get_user(message.from_user.id)
    if product is None:
        await state.clear()
        await message.answer("خطا در بازیابی اطلاعات محصول.", reply_markup=get_main_menu_keyboard())
        return

    await _send_checkout_screen(
        message,
        state,
        updated_order,
        product,
        config,
        user.balance if user else 0,
        prefix=f"✅ {escape_html(msg)}",
    )


@router.message(OrderStates.waiting_discount_code)
async def handle_discount_invalid_type(message: Message) -> None:
    await message.answer(
        "⚠️ لطفاً کد تخفیف را به صورت <b>متن</b> ارسال کنید.",
        reply_markup=get_discount_input_keyboard(),
    )
