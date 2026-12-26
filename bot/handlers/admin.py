"""هندلرهای اصلی پنل مدیریت (/admin) و موتور تحویل خودکار هنگام تأیید سفارش."""

from __future__ import annotations

import logging
import re

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message

from config import Config
from database.db import Database
from database.models import DeliveryMode, Order, OrderStatus, Product, ProductType, User
from filters.admin import IsAdminFilter
from handlers.order import build_admin_order_caption
from keyboards.inline import (
    AdminCB,
    AdminOrderCB,
    get_admin_api_retry_keyboard,
    get_admin_approve_note_keyboard,
    get_admin_back_home_keyboard,
    get_admin_menu_keyboard,
    get_admin_order_action_keyboard,
    get_admin_pending_orders_keyboard,
    get_admin_reject_cancel_keyboard,
    get_admin_stock_empty_keyboard,
)
from services.fragment_api import FragmentDeliveryService
from states import AdminOrderStates
from utils.formatting import ORDER_STATUS_LABELS, escape_html, format_toman, to_persian_digits

logger = logging.getLogger("roobah_market.admin")
router = Router(name="admin_router")


async def _build_admin_home(db: Database, config: Config) -> tuple[str, int]:
    """متن صفحه اصلی پنل مدیریت."""
    stats = await db.get_stats()
    mode_tag = "تست امن (DRY_RUN)" if config.dry_run else "زنده (LIVE)"
    text = (
        f"🛡 <b>پنل مدیریت {escape_html(config.shop_name)}</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        f"• کاربران ثبت‌شده: <b>{to_persian_digits(stats['users'])}</b> نفر\n"
        f"• سفارش‌های در انتظار تأیید: <b>{to_persian_digits(stats['waiting_approval'])}</b> مورد\n"
        f"• موجودی انبار خودکار: <b>{to_persian_digits(stats['available_stock'])}</b> آیتم\n"
        f"• حالت سرویس Fragment: <b>{mode_tag}</b>\n\n"
        "یکی از بخش‌های مدیریت را انتخاب کنید 👇"
    )
    return text, stats["waiting_approval"]


async def _build_stats_text(db: Database, config: Config) -> str:
    """گزارش کامل آماری فروشگاه."""
    stats = await db.get_stats()
    return (
        f"📊 <b>آمار کامل {escape_html(config.shop_name)}</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        f"👥 کل کاربران: <b>{to_persian_digits(stats['users'])}</b> نفر\n"
        f"📁 دسته‌بندی‌های فعال: <b>{to_persian_digits(stats['categories'])}</b> مورد\n"
        f"🛍 محصولات فعال: <b>{to_persian_digits(stats['products'])}</b> مورد\n"
        f"📥 موجودی آماده انبار: <b>{to_persian_digits(stats['available_stock'])}</b> آیتم\n"
        f"📦 کل سفارش‌ها: <b>{to_persian_digits(stats['orders'])}</b> مورد\n"
        f"🕵️ سفارش‌های در انتظار تأیید: <b>{to_persian_digits(stats['waiting_approval'])}</b> مورد\n"
        f"💰 کل درآمد (سفارش‌های تکمیل‌شده): <b>{format_toman(stats['revenue_toman'])}</b>"
    )


async def _update_admin_order_message(
    bot: Bot,
    chat_id: int | None,
    message_id: int | None,
    has_photo: bool,
    new_text: str,
    reply_markup: InlineKeyboardMarkup | None = None,
) -> None:
    """ویرایش امن پیام فیش در چت ادمین (حذف یا تغییر دکمه‌ها)."""
    if not chat_id or not message_id:
        return
    try:
        if has_photo:
            await bot.edit_message_caption(
                chat_id=chat_id,
                message_id=message_id,
                caption=new_text[:1020],
                reply_markup=reply_markup,
            )
        else:
            await bot.edit_message_text(
                chat_id=chat_id,
                message_id=message_id,
                text=new_text,
                reply_markup=reply_markup,
            )
    except TelegramAPIError as exc:
        logger.warning("ویرایش پیام سفارش در چت ادمین ناموفق بود: %s", exc)


def _infer_fragment_quantity(product: Product) -> int | None:
    """دریافت مقدار دقیق استارز یا ماه پرمیوم (اول از ستون delivery_value، سپس استخراج ایمن از نام)."""
    if product.delivery_value and product.delivery_value > 0:
        return int(product.delivery_value)

    persian_to_en = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")
    match = re.search(r"\d+", product.name.translate(persian_to_en))
    if match:
        return int(match.group(0))
    return None


async def _execute_fragment_delivery(
    bot: Bot,
    db: Database,
    fragment_service: FragmentDeliveryService,
    admin_full_name: str,
    order: Order,
    product: Product,
    buyer: User,
    admin_chat_id: int | None,
    admin_message_id: int | None,
    has_photo: bool,
) -> tuple[bool, str]:
    """اجرای تحویل خودکار از طریق FragmentDeliveryService با کنترل تکرارناپذیری (Idempotency)."""
    order_num = to_persian_digits(order.id)
    if order.status != OrderStatus.WAITING_APPROVAL or order.delivery_ref:
        return False, f"سفارش #{order_num} قبلاً پردازش یا تحویل داده شده است."

    qty = _infer_fragment_quantity(product)
    if not qty:
        err = "تعداد استارز یا مدت پرمیوم (delivery_value) برای این محصول مشخص نیست."
        logger.error("Fragment order #%s invalid quantity: %s", order.id, err)
        return False, err

    if product.product_type == ProductType.TELEGRAM_STARS:
        result = await fragment_service.send_stars(username=order.target_info, amount=qty)
        item_label = f"{to_persian_digits(qty)} استارز تلگرام"
    elif product.product_type == ProductType.TELEGRAM_PREMIUM:
        result = await fragment_service.send_premium(username=order.target_info, months=qty)
        item_label = f"تلگرام پرمیوم {to_persian_digits(qty)} ماهه"
    else:
        return False, "این نوع محصول با سرویس Fragment سازگار نیست؛ لطفاً تحویل دستی را انتخاب کنید."

    if not result.success:
        err_msg = result.error_message or "خطای نامشخص در ارتباط با سرویس."
        logger.error("Fragment delivery failed for order #%s: %s", order.id, err_msg)
        return False, err_msg

    tx_hash = result.tx_hash or "NO_REF"
    dry_note = " (حالت تست DRY_RUN)" if result.dry_run else ""
    note_text = f"تحویل خودکار {item_label}{dry_note} | کد پیگیری: {tx_hash}"

    updated = await db.complete_order(
        order_id=order.id,
        admin_note=note_text,
        delivery_ref=tx_hash,
    )
    if not updated:
        logger.warning("Order #%s already completed while Fragment API finished (tx=%s).", order.id, tx_hash)
        return False, "سفارش هم‌زمان توسط مدیر دیگری تکمیل شد؛ لطفاً وضعیت آن را بررسی کنید."

    safe_admin = escape_html(admin_full_name)
    base_caption = build_admin_order_caption(order, product, buyer)
    admin_caption = (
        base_caption.replace("🕵️ در انتظار تأیید ادمین", f"✅ تحویل خودکار انجام شد ({safe_admin})")
        + f"\n🔖 مرجع تراکنش: <code>{escape_html(tx_hash)}</code>{dry_note}"
    )
    await _update_admin_order_message(bot, admin_chat_id, admin_message_id, has_photo, admin_caption, reply_markup=None)

    customer_text = (
        f"🎉 <b>سفارش #{order_num} با موفقیت تحویل داده شد!</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        f"🛍 محصول: <b>{escape_html(product.name)}</b>\n"
        f"📝 مقصد: <code>{escape_html(order.target_info)}</code>\n"
        f"🔖 کد پیگیری تراکنش: <code>{escape_html(tx_hash)}</code>\n"
        "📌 وضعیت: ✅ تکمیل شده\n\n"
        "ممنون از خرید شما از فروشگاه روباه مارکت! 🙏"
    )
    try:
        await bot.send_message(chat_id=order.user_id, text=customer_text)
    except TelegramAPIError as exc:
        logger.warning("ارسال پیام موفقیت Fragment سفارش #%s به کاربر %s ناموفق بود: %s", order.id, order.user_id, exc)

    return True, f"✅ سفارش #{order_num} به‌صورت خودکار انجام شد{dry_note}.\nکد پیگیری: {tx_hash}"


execute_fragment_delivery = _execute_fragment_delivery


async def _finalize_manual_approval(
    bot: Bot,
    db: Database,
    state: FSMContext,
    admin_full_name: str,
    order_id: int,
    admin_chat_id: int | None,
    admin_message_id: int | None,
    has_photo: bool,
    delivery_note: str | None,
) -> tuple[bool, str]:
    """تکمیل اتمیک سفارش دستی، ویرایش پیام ادمین و اطلاع‌رسانی به مشتری."""
    updated = await db.complete_order(order_id=order_id, admin_note=delivery_note)
    await state.clear()

    if not updated:
        return False, "این سفارش قبلاً توسط مدیر دیگری بررسی و پردازش شده است."

    details = await db.get_order_with_details(order_id)
    order_num = to_persian_digits(order_id)
    safe_admin = escape_html(admin_full_name)

    if details is not None:
        order, product, buyer = details
        base_caption = build_admin_order_caption(order, product, buyer)
        admin_caption = base_caption.replace(
            "🕵️ در انتظار تأیید ادمین",
            f"✅ تأیید و تکمیل شده توسط {safe_admin}",
        )
        if delivery_note:
            admin_caption += f"\n💬 پیام تحویل: {escape_html(delivery_note)}"

        await _update_admin_order_message(bot, admin_chat_id, admin_message_id, has_photo, admin_caption)

        customer_text = (
            f"🎉 <b>سفارش #{order_num} تکمیل شد!</b>\n"
            "━━━━━━━━━━━━━━━━\n"
            f"🛍 محصول: <b>{escape_html(product.name)}</b>\n"
            f"💰 مبلغ: <b>{format_toman(order.amount_toman)}</b>\n"
            "📌 وضعیت: ✅ تکمیل شده\n"
        )
        if delivery_note:
            customer_text += f"\n💬 <b>پیام / اطلاعات تحویل:</b>\n{escape_html(delivery_note)}\n"
        customer_text += "\nممنون از خرید شما! 🙏"

        try:
            await bot.send_message(chat_id=order.user_id, text=customer_text)
        except TelegramAPIError as exc:
            logger.warning("ارسال پیام تکمیل سفارش #%s به کاربر %s ناموفق بود: %s", order_id, order.user_id, exc)
    else:
        await _update_admin_order_message(
            bot,
            admin_chat_id,
            admin_message_id,
            has_photo,
            f"✅ سفارش #{order_num} توسط {safe_admin} تأیید و تکمیل شد.",
        )

    return True, f"✅ سفارش #{order_num} با موفقیت تکمیل شد و به مشتری اطلاع داده شد."


@router.message(Command("admin"), IsAdminFilter(), StateFilter("*"))
async def cmd_admin(message: Message, state: FSMContext, db: Database, config: Config) -> None:
    """ورود مدیر به پنل جامع مدیریت."""
    await state.clear()
    text, waiting = await _build_admin_home(db, config)
    await message.answer(text, reply_markup=get_admin_menu_keyboard(waiting))


@router.callback_query(AdminCB.filter(F.action == "home"), IsAdminFilter(), StateFilter("*"))
async def cb_admin_home(
    callback: CallbackQuery,
    state: FSMContext,
    db: Database,
    config: Config,
) -> None:
    await state.clear()
    await callback.answer()
    if not isinstance(callback.message, Message):
        return
    text, waiting = await _build_admin_home(db, config)
    try:
        await callback.message.edit_text(text, reply_markup=get_admin_menu_keyboard(waiting))
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc).lower():
            raise


@router.callback_query(AdminCB.filter(F.action == "stats"), IsAdminFilter())
async def cb_admin_stats(callback: CallbackQuery, db: Database, config: Config) -> None:
    await callback.answer("آمار بروزرسانی شد.")
    if not isinstance(callback.message, Message):
        return
    text = await _build_stats_text(db, config)
    try:
        await callback.message.edit_text(text, reply_markup=get_admin_back_home_keyboard())
    except TelegramBadRequest as exc:
        if "message is not modified" not in str(exc).lower():
            raise


@router.callback_query(AdminCB.filter(F.action == "orders"), IsAdminFilter())
async def cb_admin_pending_orders(callback: CallbackQuery, db: Database) -> None:
    pending = await db.get_orders_by_status(OrderStatus.WAITING_APPROVAL, limit=20)
    await callback.answer()
    if not isinstance(callback.message, Message):
        return
    if not pending:
        await callback.message.edit_text(
            "📥 <b>سفارش‌های در انتظار تأیید</b>\n\n"
            "در حال حاضر هیچ سفارش در انتظار بررسی وجود ندارد. ✨",
            reply_markup=get_admin_back_home_keyboard(),
        )
        return
    await callback.message.edit_text(
        f"📥 <b>سفارش‌های در انتظار تأیید ({to_persian_digits(len(pending))} مورد):</b>\n\n"
        "روی هر سفارش بزنید تا تصویر فیش و دکمه‌های تأیید/رد نمایش داده شوند:",
        reply_markup=get_admin_pending_orders_keyboard(pending),
    )


@router.callback_query(AdminCB.filter(F.action == "close"), IsAdminFilter(), StateFilter("*"))
async def cb_admin_close(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.answer("پنل مدیریت بسته شد.")
    if isinstance(callback.message, Message):
        try:
            await callback.message.delete()
        except TelegramBadRequest:
            await callback.message.edit_text("پنل مدیریت بسته شد.")


@router.callback_query(AdminOrderCB.filter(), IsAdminFilter())
async def cb_admin_order_action(
    callback: CallbackQuery,
    callback_data: AdminOrderCB,
    state: FSMContext,
    db: Database,
    bot: Bot,
    fragment_service: FragmentDeliveryService,
) -> None:
    """مدیریت کامل نمایش، تأیید خودکار/دستی، تلاش مجدد API و رد سفارش."""
    action = callback_data.action
    order_id = callback_data.order_id
    admin_name = callback.from_user.full_name if callback.from_user else "مدیر فروشگاه"

    if action == "cancel":
        await state.clear()
        await callback.answer("عملیات لغو شد.")
        if isinstance(callback.message, Message):
            try:
                await callback.message.edit_text("↩️ عملیات بررسی سفارش لغو شد.")
            except TelegramBadRequest:
                pass
        return

    if action == "view":
        details = await db.get_order_with_details(order_id)
        if details is None:
            await callback.answer("سفارش پیدا نشد.", show_alert=True)
            return
        order, product, buyer = details
        await callback.answer()
        if not isinstance(callback.message, Message):
            return

        caption = build_admin_order_caption(order, product, buyer)
        markup = (
            get_admin_order_action_keyboard(order.id)
            if order.status == OrderStatus.WAITING_APPROVAL
            else None
        )
        if order.status != OrderStatus.WAITING_APPROVAL:
            status_label = ORDER_STATUS_LABELS.get(order.status.value, order.status.value)
            caption = caption.replace("🕵️ در انتظار تأیید ادمین", status_label)

        if order.receipt_file_id:
            await callback.message.answer_photo(
                photo=order.receipt_file_id,
                caption=caption,
                reply_markup=markup,
            )
        else:
            await callback.message.answer(caption, reply_markup=markup)
        return

    if action == "approve_skip":
        data = await state.get_data()
        target_order_id = int(data.get("order_id") or order_id)
        ok, notice = await _finalize_manual_approval(
            bot=bot,
            db=db,
            state=state,
            admin_full_name=admin_name,
            order_id=target_order_id,
            admin_chat_id=data.get("admin_chat_id"),
            admin_message_id=data.get("admin_message_id"),
            has_photo=bool(data.get("has_photo", True)),
            delivery_note=None,
        )
        await callback.answer("تکمیل شد." if ok else notice, show_alert=not ok)
        if isinstance(callback.message, Message):
            try:
                await callback.message.edit_text(notice)
            except TelegramBadRequest:
                pass
        return

    details = await db.get_order_with_details(order_id)
    if details is None:
        await callback.answer("این سفارش در دیتابیس یافت نشد.", show_alert=True)
        return

    order, product, buyer = details
    if order.status != OrderStatus.WAITING_APPROVAL:
        status_label = ORDER_STATUS_LABELS.get(order.status.value, order.status.value)
        await callback.answer(
            f"این سفارش قبلاً پردازش شده است ({status_label}).",
            show_alert=True,
        )
        if isinstance(callback.message, Message):
            try:
                await callback.message.edit_reply_markup(reply_markup=None)
            except TelegramBadRequest:
                pass
        return

    has_photo = bool(isinstance(callback.message, Message) and callback.message.photo)
    admin_chat_id = callback.message.chat.id if isinstance(callback.message, Message) else None
    admin_message_id = callback.message.message_id if isinstance(callback.message, Message) else None
    order_num = to_persian_digits(order_id)

    # ---------- تحویل خودکار انبار (auto_stock) ----------
    if action == "approve" and product.delivery_mode == DeliveryMode.AUTO_STOCK:
        status_code, stock_content = await db.claim_stock_and_complete_order(order_id)
        if status_code == "already_processed":
            await callback.answer("این سفارش قبلاً پردازش و تحویل شده است.", show_alert=True)
            return
        if status_code == "out_of_stock":
            await callback.answer("موجودی انبار کافی نیست!", show_alert=True)
            if isinstance(callback.message, Message):
                await callback.message.reply(
                    f"⚠️ <b>موجودی انبار برای سفارش #{order_num} صفر است!</b>\n"
                    f"محصول: <b>{escape_html(product.name)}</b>\n\n"
                    "سفارش در وضعیت «در انتظار تأیید» باقی ماند. می‌توانید انبار را شارژ کرده و دوباره تأیید کنید، یا به‌صورت دستی تکمیل نمایید:",
                    reply_markup=get_admin_stock_empty_keyboard(order.id, product.id),
                )
            return

        await callback.answer("✅ تحویل آنی از انبار انجام شد!")
        safe_admin = escape_html(admin_name)
        base_caption = build_admin_order_caption(order, product, buyer)
        admin_caption = base_caption.replace(
            "🕵️ در انتظار تأیید ادمین",
            f"✅ تحویل خودکار از انبار ({safe_admin})",
        )
        await _update_admin_order_message(bot, admin_chat_id, admin_message_id, has_photo, admin_caption)

        customer_text = (
            f"🎉 <b>سفارش #{order_num} تأیید و تحویل داده شد!</b>\n"
            "━━━━━━━━━━━━━━━━\n"
            f"🛍 محصول: <b>{escape_html(product.name)}</b>\n\n"
            "🔐 <b>اطلاعات اکانت / کد تحویلی شما:</b>\n"
            f"<code>{escape_html(stock_content or '')}</code>\n\n"
            "<i>(برای کپی کردن، یک‌بار روی متن بالا بزنید.)</i>\n"
            "ممنون از خرید شما از فروشگاه روباه مارکت! 🙏"
        )
        try:
            await bot.send_message(chat_id=order.user_id, text=customer_text)
        except TelegramAPIError as exc:
            logger.warning("ارسال اطلاعات انبار سفارش #%s به کاربر %s ناموفق بود: %s", order_id, order.user_id, exc)
        return

    # ---------- تحویل خودکار از طریق Fragment API ----------
    if (action == "approve" and product.delivery_mode == DeliveryMode.API_FRAGMENT) or action == "retry_api":
        await callback.answer("در حال ارسال سفارش از طریق سرویس Fragment...")
        ok, msg = await _execute_fragment_delivery(
            bot=bot,
            db=db,
            fragment_service=fragment_service,
            admin_full_name=admin_name,
            order=order,
            product=product,
            buyer=buyer,
            admin_chat_id=admin_chat_id,
            admin_message_id=admin_message_id,
            has_photo=has_photo,
        )
        if isinstance(callback.message, Message):
            if ok:
                await callback.message.reply(escape_html(msg))
            else:
                await callback.message.reply(
                    f"❌ <b>خطا در ارسال خودکار سفارش #{order_num}</b>\n\n"
                    f"جزئیات خطا:\n<code>{escape_html(msg)}</code>\n\n"
                    "سفارش همچنان در وضعیت «در انتظار تأیید» باقی ماند. می‌توانید دوباره تلاش کنید یا دستی تکمیل نمایید:",
                    reply_markup=get_admin_api_retry_keyboard(order.id),
                )
        return

    # ---------- تأیید دستی / تکمیل دستی پس از خطا ----------
    await state.update_data(
        order_id=order_id,
        admin_chat_id=admin_chat_id,
        admin_message_id=admin_message_id,
        has_photo=has_photo,
    )
    await callback.answer()

    if action in {"approve", "manual_complete"}:
        await state.set_state(AdminOrderStates.waiting_delivery_note)
        if isinstance(callback.message, Message):
            await callback.message.reply(
                f"✅ <b>تکمیل دستی سفارش #{order_num}</b>\n\n"
                "اگر می‌خواهید پیام یا اطلاعات تحویل برای مشتری ارسال شود، همین‌جا بنویسید.\n"
                "یا دکمه «✅ تکمیل بدون پیام» را بزنید:",
                reply_markup=get_admin_approve_note_keyboard(order_id),
            )
        return

    if action == "reject":
        await state.set_state(AdminOrderStates.waiting_reject_reason)
        if isinstance(callback.message, Message):
            await callback.message.reply(
                f"❌ <b>رد سفارش #{order_num}</b>\n\n"
                "لطفاً دلیل رد سفارش را به صورت متن بنویسید تا برای مشتری ارسال شود:",
                reply_markup=get_admin_reject_cancel_keyboard(order_id),
            )


@router.message(AdminOrderStates.waiting_delivery_note, IsAdminFilter(), F.text)
async def handle_admin_delivery_note(
    message: Message,
    state: FSMContext,
    db: Database,
    bot: Bot,
) -> None:
    if message.text is None:
        return
    data = await state.get_data()
    order_id = int(data.get("order_id", 0) or 0)
    if order_id <= 0:
        await state.clear()
        await message.answer("اطلاعات سفارش پیدا نشد.")
        return

    admin_name = message.from_user.full_name if message.from_user else "مدیر فروشگاه"
    _, notice = await _finalize_manual_approval(
        bot=bot,
        db=db,
        state=state,
        admin_full_name=admin_name,
        order_id=order_id,
        admin_chat_id=data.get("admin_chat_id"),
        admin_message_id=data.get("admin_message_id"),
        has_photo=bool(data.get("has_photo", True)),
        delivery_note=message.text.strip(),
    )
    await message.answer(notice)


@router.message(AdminOrderStates.waiting_delivery_note, IsAdminFilter())
async def handle_admin_delivery_note_invalid(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    order_id = int(data.get("order_id", 0) or 0)
    await message.answer(
        "⚠️ لطفاً پیام تحویل را به صورت <b>متن</b> ارسال کنید یا روی «✅ تکمیل بدون پیام» بزنید.",
        reply_markup=get_admin_approve_note_keyboard(order_id),
    )


@router.message(AdminOrderStates.waiting_reject_reason, IsAdminFilter(), F.text)
async def handle_admin_reject_reason(
    message: Message,
    state: FSMContext,
    db: Database,
    config: Config,
    bot: Bot,
) -> None:
    if message.text is None:
        return
    reason = message.text.strip()
    data = await state.get_data()
    order_id = int(data.get("order_id", 0) or 0)
    admin_chat_id = data.get("admin_chat_id")
    admin_message_id = data.get("admin_message_id")
    has_photo = bool(data.get("has_photo", True))

    if order_id <= 0:
        await state.clear()
        await message.answer("اطلاعات سفارش پیدا نشد.")
        return

    updated = await db.reject_order(order_id=order_id, reason=reason)
    await state.clear()

    if not updated:
        await message.answer("این سفارش قبلاً توسط مدیر دیگری بررسی و پردازش شده است.")
        return

    order_num = to_persian_digits(order_id)
    admin_name = escape_html(message.from_user.full_name if message.from_user else "مدیر فروشگاه")
    safe_reason = escape_html(reason)

    details = await db.get_order_with_details(order_id)
    if details is not None:
        order, product, buyer = details
        base_caption = build_admin_order_caption(order, product, buyer)
        admin_caption = (
            base_caption.replace("🕵️ در انتظار تأیید ادمین", f"❌ رد شده توسط {admin_name}")
            + f"\n💬 دلیل رد: {safe_reason}"
        )
        await _update_admin_order_message(bot, admin_chat_id, admin_message_id, has_photo, admin_caption)

        customer_text = (
            f"❌ <b>سفارش #{order_num} رد شد</b>\n"
            "━━━━━━━━━━━━━━━━\n"
            f"🛍 محصول: <b>{escape_html(product.name)}</b>\n"
            f"💬 دلیل رد: {safe_reason}\n\n"
            f"در صورت نیاز به پیگیری، با پشتیبانی ({escape_html(config.support_username)}) در ارتباط باشید."
        )
        try:
            await bot.send_message(chat_id=order.user_id, text=customer_text)
        except TelegramAPIError as exc:
            logger.warning("ارسال پیام رد سفارش #%s به کاربر %s ناموفق بود: %s", order_id, order.user_id, exc)
    else:
        await _update_admin_order_message(
            bot,
            admin_chat_id,
            admin_message_id,
            has_photo,
            f"❌ سفارش #{order_num} توسط {admin_name} رد شد.\nدلیل: {safe_reason}",
        )

    await message.answer(f"❌ سفارش #{order_num} رد شد و دلیل آن برای مشتری ارسال گردید.")


@router.message(AdminOrderStates.waiting_reject_reason, IsAdminFilter())
async def handle_admin_reject_reason_invalid(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    order_id = int(data.get("order_id", 0) or 0)
    await message.answer(
        "⚠️ لطفاً دلیل رد سفارش را به صورت <b>متن</b> ارسال کنید یا روی «↩️ انصراف» بزنید.",
        reply_markup=get_admin_reject_cancel_keyboard(order_id),
    )
