"""مدیریت نرخ ارز (USD/TON)، درصد سود، کدهای تخفیف و ارسال پیام همگانی — فقط کیبورد پایین صفحه."""

from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramForbiddenError, TelegramRetryAfter
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from database.db import Database
from filters.admin import IsAdminFilter
from keyboards.reply import (
    BTN_ADM_BROADCAST,
    BTN_ADM_CURRENCY,
    BTN_ADM_DISCOUNTS,
    BTN_CANCEL,
    BTN_CURR_MARGIN,
    BTN_CURR_RECALC,
    BTN_CURR_TON,
    BTN_CURR_USD,
    BTN_DISC_ADD,
    get_admin_back_home_keyboard,
    get_admin_currency_keyboard,
    get_admin_discounts_keyboard,
    get_cancel_keyboard,
)
from states import AdminBroadcastStates, AdminCurrencyStates, AdminDiscountStates, AdminMenuStates
from utils.formatting import escape_html, format_toman, to_persian_digits

logger = logging.getLogger("roobah_market.admin_settings")
router = Router(name="admin_settings_router")

_CURRENCY_LABELS = {
    "usd_rate_toman": "نرخ دلار (تومان)",
    "ton_rate_toman": "نرخ تون‌کوین TON (تومان)",
    "profit_margin_percent": "درصد سود فروشگاه",
}
_CURRENCY_BTN_MAP = {
    BTN_CURR_USD: "usd_rate_toman",
    BTN_CURR_TON: "ton_rate_toman",
    BTN_CURR_MARGIN: "profit_margin_percent",
}


async def _build_currency_text(db: Database) -> str:
    rates = await db.get_currency_settings()
    margin_str = f"{rates['profit_margin_percent']:g}"
    return (
        "💱 <b>تنظیم نرخ ارز و محاسبه خودکار قیمت‌ها</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        f"💵 نرخ دلار (USD): <b>{format_toman(int(rates['usd_rate_toman']))}</b>\n"
        f"💎 نرخ تون‌کوین (TON): <b>{format_toman(int(rates['ton_rate_toman']))}</b>\n"
        f"📈 درصد سود فروشگاه: <b>{to_persian_digits(margin_str)}٪</b>\n\n"
        "با تغییر هر نرخ، قیمت تومانی تمام محصولات دلاری و تونی به‌صورت خودکار "
        "محاسبه و به نزدیک‌ترین <b>۱,۰۰۰ تومان</b> گرد می‌شود."
    )


async def _show_discounts_menu(message: Message, state: FSMContext, db: Database, prefix: str = "") -> None:
    codes = await db.get_all_discount_codes()
    markup, disc_map = get_admin_discounts_keyboard(codes)
    await state.set_state(AdminMenuStates.discounts_list)
    await state.update_data(adm_disc_map=disc_map)
    text = (
        "🎟 <b>مدیریت کدهای تخفیف</b>\nبرای فعال یا غیرفعال کردن هر کد، آن را از پایین انتخاب کنید:"
        if codes
        else "🎟 <b>مدیریت کدهای تخفیف</b>\n\nهنوز هیچ کد تخفیفی ساخته نشده است."
    )
    await message.answer(f"{prefix}\n\n{text}" if prefix else text, reply_markup=markup)


# ---------- نرخ ارز و سود ----------

@router.message(AdminMenuStates.home, F.text == BTN_ADM_CURRENCY, IsAdminFilter())
async def handle_currency_menu(message: Message, state: FSMContext, db: Database) -> None:
    await state.set_state(AdminMenuStates.currency_menu)
    await message.answer(await _build_currency_text(db), reply_markup=get_admin_currency_keyboard())


@router.message(AdminMenuStates.currency_menu, F.text == BTN_CURR_RECALC, IsAdminFilter())
async def handle_currency_recalc(message: Message, db: Database) -> None:
    count = await db.recalculate_all_linked_prices()
    await message.answer(
        f"✅ قیمت <b>{to_persian_digits(count)} محصول</b> ارزی بروزرسانی شد.\n\n" + await _build_currency_text(db),
        reply_markup=get_admin_currency_keyboard(),
    )


@router.message(AdminMenuStates.currency_menu, F.text.in_(set(_CURRENCY_BTN_MAP)), IsAdminFilter())
async def handle_currency_pick(message: Message, state: FSMContext) -> None:
    if not message.text:
        return
    key = _CURRENCY_BTN_MAP[message.text.strip()]
    await state.set_state(AdminCurrencyStates.waiting_value)
    await state.update_data(currency_key=key)
    await message.answer(
        f"💱 مقدار جدید برای <b>{_CURRENCY_LABELS[key]}</b> را به صورت عدد ارسال کنید:",
        reply_markup=get_cancel_keyboard(),
    )


@router.message(AdminCurrencyStates.waiting_value, F.text == BTN_CANCEL, IsAdminFilter())
async def handle_currency_cancel(message: Message, state: FSMContext, db: Database) -> None:
    await state.set_state(AdminMenuStates.currency_menu)
    await message.answer(await _build_currency_text(db), reply_markup=get_admin_currency_keyboard())


@router.message(AdminCurrencyStates.waiting_value, F.text, IsAdminFilter())
async def handle_currency_new_value(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text:
        return
    data = await state.get_data()
    key = str(data.get("currency_key", ""))
    raw = message.text.strip().replace(",", "")
    try:
        value = float(raw)
        if key == "profit_margin_percent":
            if value < 0 or value > 500:
                raise ValueError
        elif value <= 0:
            raise ValueError
    except ValueError:
        await message.answer("⚠️ لطفاً یک عدد معتبر ارسال کنید.")
        return

    updated_products = await db.update_currency_setting_and_recalculate(key, value)
    await state.set_state(AdminMenuStates.currency_menu)
    await message.answer(
        f"✅ <b>{_CURRENCY_LABELS.get(key, key)}</b> با موفقیت ذخیره شد.\n"
        f"🔄 قیمت <b>{to_persian_digits(updated_products)} محصول</b> مرتبط به‌صورت خودکار بروزرسانی شد!\n\n"
        + await _build_currency_text(db),
        reply_markup=get_admin_currency_keyboard(),
    )


# ---------- مدیریت کدهای تخفیف ----------

@router.message(AdminMenuStates.home, F.text == BTN_ADM_DISCOUNTS, IsAdminFilter())
async def handle_discounts_menu(message: Message, state: FSMContext, db: Database) -> None:
    await _show_discounts_menu(message, state, db)


@router.message(AdminMenuStates.discounts_list, F.text == BTN_DISC_ADD, IsAdminFilter())
async def handle_discount_add_start(message: Message, state: FSMContext) -> None:
    await state.set_state(AdminDiscountStates.waiting_code)
    await message.answer(
        "➕ <b>ایجاد کد تخفیف جدید (گام ۱ از ۳)</b>\n"
        "نام کد تخفیف را به انگلیسی ارسال کنید (مثلاً <code>ROOBAH20</code>):",
        reply_markup=get_cancel_keyboard(),
    )


@router.message(AdminMenuStates.discounts_list, F.text, IsAdminFilter())
async def handle_discount_toggle(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text:
        return
    data = await state.get_data()
    disc_map: dict[str, str] = data.get("adm_disc_map") or {}
    code = disc_map.get(message.text.strip())
    if not code:
        await message.answer("لطفاً یکی از دکمه‌های پایین را انتخاب کنید.")
        return
    discount = await db.toggle_discount_active(code)
    if discount is None:
        return
    status = "فعال" if discount.is_active else "غیرفعال"
    await _show_discounts_menu(message, state, db, prefix=f"✅ کد <code>{escape_html(discount.code)}</code> {status} شد.")


@router.message(
    StateFilter(AdminDiscountStates.waiting_code, AdminDiscountStates.waiting_percent, AdminDiscountStates.waiting_max_uses),
    F.text == BTN_CANCEL,
    IsAdminFilter(),
)
async def handle_discount_cancel(message: Message, state: FSMContext, db: Database) -> None:
    await _show_discounts_menu(message, state, db)


@router.message(AdminDiscountStates.waiting_code, F.text, IsAdminFilter())
async def handle_discount_new_code(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text:
        return
    clean_code = message.text.strip().upper().replace(" ", "")
    if len(clean_code) < 2 or len(clean_code) > 24:
        await message.answer("⚠️ طول کد تخفیف باید بین ۲ تا ۲۴ کاراکتر باشد.")
        return
    if await db.get_discount_code(clean_code) is not None:
        await message.answer("⚠️ این کد تخفیف قبلاً ثبت شده است. لطفاً کد دیگری انتخاب کنید.")
        return
    await state.update_data(disc_code=clean_code)
    await state.set_state(AdminDiscountStates.waiting_percent)
    await message.answer("➕ <b>گام ۲ از ۳:</b> درصد تخفیف را وارد کنید (عددی بین ۱ تا ۹۹):", reply_markup=get_cancel_keyboard())


@router.message(AdminDiscountStates.waiting_percent, F.text, IsAdminFilter())
async def handle_discount_percent(message: Message, state: FSMContext) -> None:
    if not message.text or not message.text.strip().isdigit():
        await message.answer("⚠️ لطفاً یک عدد صحیح بین ۱ تا ۹۹ ارسال کنید.")
        return
    percent = int(message.text.strip())
    if percent < 1 or percent > 99:
        await message.answer("⚠️ درصد تخفیف باید بین ۱ تا ۹۹ باشد.")
        return
    await state.update_data(disc_percent=percent)
    await state.set_state(AdminDiscountStates.waiting_max_uses)
    await message.answer(
        "➕ <b>گام ۳ از ۳:</b> حداکثر تعداد دفعات مجاز استفاده را وارد کنید\n(عدد <code>0</code> یعنی بدون محدودیت):",
        reply_markup=get_cancel_keyboard(),
    )


@router.message(AdminDiscountStates.waiting_max_uses, F.text, IsAdminFilter())
async def handle_discount_max_uses(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text or not message.text.strip().isdigit():
        await message.answer("⚠️ لطفاً یک عدد صحیح (۰ یا بزرگ‌تر) وارد کنید.")
        return
    max_uses = int(message.text.strip())
    data = await state.get_data()
    code = str(data["disc_code"])
    percent = int(data["disc_percent"])
    await db.create_discount_code(code=code, discount_percent=percent, max_uses=max_uses)
    cap_label = "نامحدود" if max_uses == 0 else f"{to_persian_digits(max_uses)} بار"
    await _show_discounts_menu(
        message,
        state,
        db,
        prefix=f"✅ کد تخفیف <code>{escape_html(code)}</code> ({to_persian_digits(percent)}٪ — ظرفیت: {cap_label}) ایجاد شد.",
    )


# ---------- ارسال پیام همگانی (Broadcast) ----------

@router.message(AdminMenuStates.home, F.text == BTN_ADM_BROADCAST, IsAdminFilter())
async def handle_broadcast_start(message: Message, state: FSMContext, db: Database) -> None:
    user_ids = await db.get_all_user_ids()
    await state.set_state(AdminBroadcastStates.waiting_message)
    await message.answer(
        f"📢 <b>ارسال پیام همگانی</b>\n"
        f"تعداد کاربران هدف: <b>{to_persian_digits(len(user_ids))}</b> نفر\n\n"
        "پیام متنی، عکس یا ویدیوی خود را همین‌جا ارسال کنید تا برای تمام کاربران فرستاده شود:",
        reply_markup=get_cancel_keyboard(),
    )


@router.message(AdminBroadcastStates.waiting_message, F.text == BTN_CANCEL, IsAdminFilter())
async def handle_broadcast_cancel(message: Message, state: FSMContext) -> None:
    await state.set_state(AdminMenuStates.home)
    await message.answer("↩️ ارسال پیام همگانی لغو شد.", reply_markup=get_admin_back_home_keyboard())


@router.message(AdminBroadcastStates.waiting_message, IsAdminFilter())
async def handle_broadcast_send(message: Message, state: FSMContext, db: Database, bot: Bot) -> None:
    await state.set_state(AdminMenuStates.home)
    user_ids = await db.get_all_user_ids()
    if not user_ids:
        await message.answer("هنوز هیچ کاربری در ربات ثبت‌نام نکرده است.", reply_markup=get_admin_back_home_keyboard())
        return

    status_msg = await message.answer(f"⏳ در حال ارسال پیام همگانی به {to_persian_digits(len(user_ids))} کاربر...")
    sent = 0
    failed = 0
    for uid in user_ids:
        try:
            await bot.copy_message(chat_id=uid, from_chat_id=message.chat.id, message_id=message.message_id)
            sent += 1
        except TelegramRetryAfter as exc:
            await asyncio.sleep(exc.retry_after)
            try:
                await bot.copy_message(chat_id=uid, from_chat_id=message.chat.id, message_id=message.message_id)
                sent += 1
            except TelegramAPIError:
                failed += 1
        except (TelegramForbiddenError, TelegramAPIError):
            failed += 1
        await asyncio.sleep(0.05)

    logger.info("Broadcast finished: sent=%s, failed=%s", sent, failed)
    await status_msg.edit_text(
        "📢 <b>گزارش ارسال پیام همگانی:</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        f"✅ ارسال موفق: <b>{to_persian_digits(sent)}</b> کاربر\n"
        f"❌ ناموفق / مسدودکرده: <b>{to_persian_digits(failed)}</b> کاربر"
    )
    await message.answer("بازگشت به پنل مدیریت 👇", reply_markup=get_admin_back_home_keyboard())
