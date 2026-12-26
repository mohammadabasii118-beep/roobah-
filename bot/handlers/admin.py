"""هندلرهای اصلی پنل مدیریت (/admin) و موتور تحویل خودکار — فقط کیبورد پایین صفحه."""

from __future__ import annotations

import logging
import re

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import Command, StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from config import Config
from database.db import Database
from database.models import DeliveryMode, Order, OrderStatus, Product, ProductType, User
from filters.admin import IsAdminFilter
from handlers.order import build_admin_order_caption
from keyboards.reply import (
    BTN_ADM_APPROVE,
    BTN_ADM_APPROVE_SKIP,
    BTN_ADM_FILL_STOCK,
    BTN_ADM_HOME,
    BTN_ADM_MANUAL_COMPLETE,
    BTN_ADM_ORDERS,
    BTN_ADM_REJECT,
    BTN_ADM_RETRY_API,
    BTN_ADM_STATS,
    BTN_ADM_TO_SHOP,
    BTN_CANCEL,
    get_admin_api_retry_keyboard,
    get_admin_approve_note_keyboard,
    get_admin_back_home_keyboard,
    get_admin_menu_keyboard,
    get_admin_order_action_keyboard,
    get_admin_pending_orders_keyboard,
    get_admin_stock_empty_keyboard,
    get_cancel_keyboard,
    get_main_menu_keyboard,
)
from services.fragment_api import FragmentDeliveryService
from states import AdminMenuStates, AdminOrderStates, AdminStockStates
from utils.formatting import ORDER_STATUS_LABELS, escape_html, format_toman, to_persian_digits

logger = logging.getLogger("roobah_market.admin")
router = Router(name="admin_router")

_PERSIAN_TO_EN = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")
_ORDER_JUMP_RE = re.compile(r"^🔍 بررسی سفارش #([\d۰-۹]+)$")


async def _show_admin_home(message: Message, state: FSMContext, db: Database, config: Config) -> None:
    await state.clear()
    await state.set_state(AdminMenuStates.home)
    stats = await db.get_stats()
    mode_tag = "تست امن (DRY_RUN)" if config.dry_run else "زنده (LIVE)"
    text = (
        f"🛡 <b>پنل مدیریت {escape_html(config.shop_name)}</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        f"• کاربران ثبت‌شده: <b>{to_persian_digits(stats['users'])}</b> نفر\n"
        f"• سفارش‌های در انتظار تأیید: <b>{to_persian_digits(stats['waiting_approval'])}</b> مورد\n"
        f"• درخواست‌های شارژ در انتظار: <b>{to_persian_digits(stats.get('pending_topups', 0))}</b> مورد\n"
        f"• موجودی انبار خودکار: <b>{to_persian_digits(stats['available_stock'])}</b> آیتم\n"
        f"• حالت سرویس Fragment: <b>{mode_tag}</b>\n\n"
        "یکی از بخش‌های مدیریت را از پایین صفحه انتخاب کنید 👇"
    )
    await message.answer(
        text,
        reply_markup=get_admin_menu_keyboard(
            waiting_orders=stats["waiting_approval"],
            waiting_topups=stats.get("pending_topups", 0),
        ),
    )


def _infer_fragment_quantity(product: Product) -> int | None:
    if product.delivery_value and product.delivery_value > 0:
        return int(product.delivery_value)
    match = re.search(r"\d+", product.name.translate(_PERSIAN_TO_EN))
    return int(match.group(0)) if match else None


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
    """اجرای تحویل خودکار از طریق FragmentDeliveryService با کنترل تکرارناپذیری."""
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
        return False, "سفارش هم‌زمان توسط مدیر دیگری تکمیل شد؛ لطفاً وضعیت آن را بررسی کنید."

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
    order_id: int,
    delivery_note: str | None,
) -> tuple[bool, str]:
    updated = await db.complete_order(order_id=order_id, admin_note=delivery_note)
    await state.set_state(AdminMenuStates.home)
    if not updated:
        return False, "این سفارش قبلاً توسط مدیر دیگری بررسی و پردازش شده است."

    details = await db.get_order_with_details(order_id)
    order_num = to_persian_digits(order_id)
    if details is not None:
        order, product, _ = details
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

    return True, f"✅ سفارش #{order_num} با موفقیت تکمیل شد و به مشتری اطلاع داده شد."


async def _open_order_detail(message: Message, state: FSMContext, db: Database, order_id: int) -> None:
    details = await db.get_order_with_details(order_id)
    if details is None:
        await message.answer("این سفارش پیدا نشد.", reply_markup=get_admin_back_home_keyboard())
        return
    order, product, buyer = details
    caption = build_admin_order_caption(order, product, buyer)
    if order.status == OrderStatus.WAITING_APPROVAL:
        await state.set_state(AdminMenuStates.order_detail)
        await state.update_data(admin_order_id=order.id, admin_order_product_id=product.id)
        markup = get_admin_order_action_keyboard()
    else:
        status_label = ORDER_STATUS_LABELS.get(order.status.value, order.status.value)
        caption = caption.replace("🕵️ در انتظار تأیید ادمین", status_label)
        markup = get_admin_back_home_keyboard()

    if order.receipt_file_id and order.receipt_file_id != "WALLET_PAID":
        await message.answer_photo(photo=order.receipt_file_id, caption=caption, reply_markup=markup)
    else:
        await message.answer(caption, reply_markup=markup)


async def _show_pending_orders_list(message: Message, state: FSMContext, db: Database) -> None:
    pending = await db.get_orders_by_status(OrderStatus.WAITING_APPROVAL, limit=20)
    if not pending:
        await state.set_state(AdminMenuStates.home)
        await message.answer(
            "📥 <b>سفارش‌های در انتظار تأیید</b>\n\nدر حال حاضر هیچ سفارش در انتظار بررسی وجود ندارد. ✨",
            reply_markup=get_admin_back_home_keyboard(),
        )
        return
    markup, order_map = get_admin_pending_orders_keyboard(pending)
    await state.set_state(AdminMenuStates.orders_list)
    await state.update_data(admin_order_map=order_map)
    await message.answer(
        f"📥 <b>سفارش‌های در انتظار تأیید ({to_persian_digits(len(pending))} مورد):</b>\n\n"
        "یکی را از دکمه‌های پایین انتخاب کنید تا فیش و گزینه‌های تأیید/رد نمایش داده شوند 👇",
        reply_markup=markup,
    )


# ---------- ورود و بازگشت به پنل مدیریت ----------

@router.message(Command("admin"), IsAdminFilter(), StateFilter("*"))
@router.message(F.text == BTN_ADM_HOME, IsAdminFilter(), StateFilter("*"))
async def cmd_admin(message: Message, state: FSMContext, db: Database, config: Config) -> None:
    await _show_admin_home(message, state, db, config)


@router.message(F.text == BTN_ADM_TO_SHOP, IsAdminFilter(), StateFilter("*"))
async def handle_admin_back_to_shop(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("به منوی اصلی فروشگاه برگشتید 👇", reply_markup=get_main_menu_keyboard())


@router.message(AdminMenuStates.home, F.text == BTN_ADM_STATS, IsAdminFilter())
async def handle_admin_stats(message: Message, db: Database, config: Config) -> None:
    stats = await db.get_stats()
    text = (
        f"📊 <b>آمار کامل {escape_html(config.shop_name)}</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        f"👥 کل کاربران: <b>{to_persian_digits(stats['users'])}</b> نفر\n"
        f"📁 دسته‌بندی‌های فعال: <b>{to_persian_digits(stats['categories'])}</b> مورد\n"
        f"🛍 محصولات فعال: <b>{to_persian_digits(stats['products'])}</b> مورد\n"
        f"📥 موجودی آماده انبار: <b>{to_persian_digits(stats['available_stock'])}</b> آیتم\n"
        f"📦 کل سفارش‌ها: <b>{to_persian_digits(stats['orders'])}</b> مورد\n"
        f"🕵️ سفارش‌های در انتظار تأیید: <b>{to_persian_digits(stats['waiting_approval'])}</b> مورد\n"
        f"💳 درخواست‌های شارژ در انتظار: <b>{to_persian_digits(stats.get('pending_topups', 0))}</b> مورد\n"
        f"💰 کل درآمد (سفارش‌های تکمیل‌شده): <b>{format_toman(stats['revenue_toman'])}</b>"
    )
    await message.answer(text, reply_markup=get_admin_back_home_keyboard())


@router.message(F.text.regexp(_ORDER_JUMP_RE), IsAdminFilter(), StateFilter("*"))
async def handle_admin_order_jump(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text:
        return
    match = _ORDER_JUMP_RE.match(message.text.strip())
    if not match:
        return
    order_id = int(match.group(1).translate(_PERSIAN_TO_EN))
    await _open_order_detail(message, state, db, order_id)


@router.message(F.text.startswith(BTN_ADM_ORDERS), IsAdminFilter(), StateFilter(AdminMenuStates.home, AdminMenuStates.order_detail))
async def handle_admin_orders_list(message: Message, state: FSMContext, db: Database) -> None:
    await _show_pending_orders_list(message, state, db)


@router.message(AdminMenuStates.orders_list, F.text, IsAdminFilter())
async def handle_admin_pick_order(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text:
        return
    data = await state.get_data()
    order_map: dict[str, int] = data.get("admin_order_map") or {}
    order_id = order_map.get(message.text.strip())
    if not order_id:
        await message.answer("لطفاً یکی از سفارش‌های پایین را انتخاب کنید.")
        return
    await _open_order_detail(message, state, db, int(order_id))


# ---------- عملیات تأیید، تحویل خودکار، تلاش مجدد و رد سفارش ----------

@router.message(AdminMenuStates.order_detail, F.text == BTN_ADM_APPROVE, IsAdminFilter())
async def handle_order_approve(
    message: Message,
    state: FSMContext,
    db: Database,
    bot: Bot,
    fragment_service: FragmentDeliveryService,
) -> None:
    data = await state.get_data()
    order_id = int(data.get("admin_order_id", 0) or 0)
    details = await db.get_order_with_details(order_id)
    if details is None:
        await state.set_state(AdminMenuStates.home)
        await message.answer("این سفارش یافت نشد.", reply_markup=get_admin_back_home_keyboard())
        return
    order, product, buyer = details
    order_num = to_persian_digits(order_id)
    if order.status != OrderStatus.WAITING_APPROVAL:
        await state.set_state(AdminMenuStates.home)
        await message.answer("این سفارش قبلاً پردازش شده است.", reply_markup=get_admin_back_home_keyboard())
        return

    # 1) تحویل خودکار از انبار (auto_stock)
    if product.delivery_mode == DeliveryMode.AUTO_STOCK:
        status_code, stock_content = await db.claim_stock_and_complete_order(order_id)
        if status_code == "already_processed":
            await state.set_state(AdminMenuStates.home)
            await message.answer("این سفارش قبلاً پردازش شده است.", reply_markup=get_admin_back_home_keyboard())
            return
        if status_code == "out_of_stock":
            await state.set_state(AdminMenuStates.order_stock_empty)
            await state.update_data(admin_order_id=order.id, admin_order_product_id=product.id)
            await message.answer(
                f"⚠️ <b>موجودی انبار برای سفارش #{order_num} صفر است!</b>\n"
                f"محصول: <b>{escape_html(product.name)}</b>\n\n"
                "می‌توانید انبار را شارژ کنید یا سفارش را به‌صورت دستی تکمیل نمایید:",
                reply_markup=get_admin_stock_empty_keyboard(),
            )
            return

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

        await state.set_state(AdminMenuStates.home)
        await message.answer(
            f"✅ سفارش #{order_num} به‌صورت خودکار از انبار تحویل داده شد.",
            reply_markup=get_admin_back_home_keyboard(),
        )
        return

    # 2) تحویل خودکار Fragment API
    if product.delivery_mode == DeliveryMode.API_FRAGMENT:
        admin_name = message.from_user.full_name if message.from_user else "مدیر فروشگاه"
        ok, msg = await _execute_fragment_delivery(
            bot=bot,
            db=db,
            fragment_service=fragment_service,
            admin_full_name=admin_name,
            order=order,
            product=product,
            buyer=buyer,
            admin_chat_id=None,
            admin_message_id=None,
            has_photo=False,
        )
        if ok:
            await state.set_state(AdminMenuStates.home)
            await message.answer(escape_html(msg), reply_markup=get_admin_back_home_keyboard())
        else:
            await state.set_state(AdminMenuStates.order_api_retry)
            await message.answer(
                f"❌ <b>خطا در ارسال خودکار سفارش #{order_num}</b>\n\n"
                f"جزئیات خطا:\n<code>{escape_html(msg)}</code>\n\n"
                "می‌توانید دوباره تلاش کنید یا سفارش را دستی تکمیل نمایید:",
                reply_markup=get_admin_api_retry_keyboard(),
            )
        return

    # 3) تحویل دستی
    await state.set_state(AdminOrderStates.waiting_delivery_note)
    await message.answer(
        f"✅ <b>تکمیل دستی سفارش #{order_num}</b>\n\n"
        "اگر می‌خواهید پیام یا اطلاعات تحویل برای مشتری ارسال شود، همین‌جا بنویسید.\n"
        "یا دکمه «✅ تکمیل بدون پیام» را بزنید:",
        reply_markup=get_admin_approve_note_keyboard(),
    )


@router.message(AdminMenuStates.order_api_retry, F.text == BTN_ADM_RETRY_API, IsAdminFilter())
async def handle_order_retry_api(
    message: Message,
    state: FSMContext,
    db: Database,
    bot: Bot,
    fragment_service: FragmentDeliveryService,
) -> None:
    data = await state.get_data()
    order_id = int(data.get("admin_order_id", 0) or 0)
    details = await db.get_order_with_details(order_id)
    if details is None:
        await state.set_state(AdminMenuStates.home)
        await message.answer("سفارش پیدا نشد.", reply_markup=get_admin_back_home_keyboard())
        return
    order, product, buyer = details
    admin_name = message.from_user.full_name if message.from_user else "مدیر فروشگاه"
    ok, msg = await _execute_fragment_delivery(
        bot=bot,
        db=db,
        fragment_service=fragment_service,
        admin_full_name=admin_name,
        order=order,
        product=product,
        buyer=buyer,
        admin_chat_id=None,
        admin_message_id=None,
        has_photo=False,
    )
    if ok:
        await state.set_state(AdminMenuStates.home)
        await message.answer(escape_html(msg), reply_markup=get_admin_back_home_keyboard())
    else:
        await message.answer(
            f"❌ تلاش مجدد ناموفق بود:\n<code>{escape_html(msg)}</code>",
            reply_markup=get_admin_api_retry_keyboard(),
        )


@router.message(AdminMenuStates.order_stock_empty, F.text == BTN_ADM_FILL_STOCK, IsAdminFilter())
async def handle_order_fill_stock(message: Message, state: FSMContext, db: Database) -> None:
    data = await state.get_data()
    product_id = int(data.get("admin_order_product_id", 0) or 0)
    product = await db.get_product(product_id) if product_id > 0 else None
    if product is None:
        await message.answer("محصول پیدا نشد.", reply_markup=get_admin_back_home_keyboard())
        return
    await state.set_state(AdminStockStates.waiting_bulk_items)
    await state.update_data(stock_product_id=product.id)
    await message.answer(
        f"📥 <b>شارژ انبار محصول: {escape_html(product.name)}</b>\n\n"
        "اکانت‌ها یا کدها را در یک پیام ارسال کنید (<b>هر خط یک آیتم</b>):",
        reply_markup=get_cancel_keyboard(),
    )


@router.message(
    StateFilter(AdminMenuStates.order_api_retry, AdminMenuStates.order_stock_empty),
    F.text == BTN_ADM_MANUAL_COMPLETE,
    IsAdminFilter(),
)
async def handle_order_manual_complete(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    order_id = int(data.get("admin_order_id", 0) or 0)
    await state.set_state(AdminOrderStates.waiting_delivery_note)
    await message.answer(
        f"✅ <b>تکمیل دستی سفارش #{to_persian_digits(order_id)}</b>\n\n"
        "پیام یا اطلاعات تحویل را ارسال کنید یا «✅ تکمیل بدون پیام» را بزنید:",
        reply_markup=get_admin_approve_note_keyboard(),
    )


@router.message(
    StateFilter(AdminMenuStates.order_detail, AdminMenuStates.order_api_retry, AdminMenuStates.order_stock_empty),
    F.text == BTN_ADM_REJECT,
    IsAdminFilter(),
)
async def handle_order_reject_start(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    order_id = int(data.get("admin_order_id", 0) or 0)
    await state.set_state(AdminOrderStates.waiting_reject_reason)
    await message.answer(
        f"❌ دلیل رد سفارش #{to_persian_digits(order_id)} را به صورت متن بنویسید:",
        reply_markup=get_cancel_keyboard(),
    )


@router.message(AdminOrderStates.waiting_delivery_note, F.text == BTN_ADM_APPROVE_SKIP, IsAdminFilter())
async def handle_admin_delivery_skip(message: Message, state: FSMContext, db: Database, bot: Bot) -> None:
    data = await state.get_data()
    order_id = int(data.get("admin_order_id", 0) or 0)
    _, notice = await _finalize_manual_approval(bot, db, state, order_id, delivery_note=None)
    await message.answer(notice, reply_markup=get_admin_back_home_keyboard())


@router.message(AdminOrderStates.waiting_delivery_note, F.text == BTN_CANCEL, IsAdminFilter())
@router.message(AdminOrderStates.waiting_reject_reason, F.text == BTN_CANCEL, IsAdminFilter())
async def handle_admin_order_cancel(message: Message, state: FSMContext) -> None:
    await state.set_state(AdminMenuStates.home)
    await message.answer("↩️ عملیات بررسی سفارش لغو شد.", reply_markup=get_admin_back_home_keyboard())


@router.message(AdminOrderStates.waiting_delivery_note, F.text, IsAdminFilter())
async def handle_admin_delivery_note(message: Message, state: FSMContext, db: Database, bot: Bot) -> None:
    if not message.text:
        return
    data = await state.get_data()
    order_id = int(data.get("admin_order_id", 0) or 0)
    _, notice = await _finalize_manual_approval(bot, db, state, order_id, delivery_note=message.text.strip())
    await message.answer(notice, reply_markup=get_admin_back_home_keyboard())


@router.message(AdminOrderStates.waiting_reject_reason, F.text, IsAdminFilter())
async def handle_admin_reject_reason(
    message: Message,
    state: FSMContext,
    db: Database,
    config: Config,
    bot: Bot,
) -> None:
    if not message.text:
        return
    reason = message.text.strip()
    data = await state.get_data()
    order_id = int(data.get("admin_order_id", 0) or 0)
    updated = await db.reject_order(order_id=order_id, reason=reason)
    await state.set_state(AdminMenuStates.home)

    if not updated:
        await message.answer("این سفارش قبلاً پردازش شده است.", reply_markup=get_admin_back_home_keyboard())
        return

    order_num = to_persian_digits(order_id)
    details = await db.get_order_with_details(order_id)
    if details is not None:
        order, product, _ = details
        customer_text = (
            f"❌ <b>سفارش #{order_num} رد شد</b>\n"
            "━━━━━━━━━━━━━━━━\n"
            f"🛍 محصول: <b>{escape_html(product.name)}</b>\n"
            f"💬 دلیل رد: {escape_html(reason)}\n\n"
            f"در صورت نیاز به پیگیری، با پشتیبانی ({escape_html(config.support_username)}) در ارتباط باشید."
        )
        try:
            await bot.send_message(chat_id=order.user_id, text=customer_text)
        except TelegramAPIError as exc:
            logger.warning("ارسال پیام رد سفارش #%s به کاربر %s ناموفق بود: %s", order_id, order.user_id, exc)

    await message.answer(
        f"❌ سفارش #{order_num} رد شد و دلیل آن برای مشتری ارسال گردید.",
        reply_markup=get_admin_back_home_keyboard(),
    )
