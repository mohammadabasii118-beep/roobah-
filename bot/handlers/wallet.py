"""هندلرهای شارژ کیف پول (کارت‌به‌کارت + تأیید ادمین) و لینک دعوت دوستان."""

from __future__ import annotations

import logging

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError, TelegramBadRequest
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from config import Config
from database.db import Database
from filters.admin import IsAdminFilter
from keyboards.inline import (
    AdminTopUpCB,
    TopUpPresetCB,
    WalletCB,
    get_admin_topup_action_keyboard,
    get_admin_topup_cancel_keyboard,
    get_topup_cancel_keyboard,
    get_topup_presets_keyboard,
)
from states import AdminTopUpStates, WalletStates
from utils.formatting import escape_html, format_toman, to_persian_digits

logger = logging.getLogger("roobah_market.wallet")
router = Router(name="wallet_router")

_MIN_TOPUP_TOMAN = 10_000


async def _send_topup_checkout(message: Message, state: FSMContext, config: Config, amount: int) -> None:
    await state.set_state(WalletStates.waiting_topup_receipt)
    await state.update_data(topup_amount=amount)
    await message.answer(
        f"💳 <b>شارژ کیف پول — {format_toman(amount)}</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        f"شماره کارت: <code>{escape_html(config.card_number)}</code>\n"
        f"به نام: <b>{escape_html(config.card_holder_name)}</b>\n\n"
        "لطفاً دقیقاً مبلغ بالا را واریز کرده و سپس <b>تصویر (عکس) فیش واریزی</b> را همین‌جا ارسال کنید.",
        reply_markup=get_topup_cancel_keyboard(),
    )


@router.callback_query(WalletCB.filter(F.action == "cancel"), StateFilter("*"))
async def cb_wallet_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.answer("لغو شد.")
    if isinstance(callback.message, Message):
        try:
            await callback.message.edit_text("❌ درخواست شارژ کیف پول لغو شد.")
        except TelegramBadRequest:
            pass


@router.callback_query(WalletCB.filter(F.action == "topup"))
async def cb_wallet_topup_start(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.answer(
            "➕ <b>افزایش موجودی کیف پول</b>\n\nمبلغ مورد نظر برای شارژ را انتخاب کنید:",
            reply_markup=get_topup_presets_keyboard(),
        )


@router.callback_query(WalletCB.filter(F.action == "referral"))
async def cb_wallet_referral(callback: CallbackQuery, db: Database, config: Config, bot: Bot) -> None:
    if callback.from_user is None or not isinstance(callback.message, Message):
        await callback.answer()
        return

    ref_cfg = await db.get_referral_settings()
    if not ref_cfg["enabled"]:
        await callback.answer("سیستم دعوت دوستان فعلاً غیرفعال است.", show_alert=True)
        return

    me = await bot.get_me()
    ref_link = f"https://t.me/{me.username}?start=ref_{callback.from_user.id}"
    count = await db.get_referral_count(callback.from_user.id)
    reward_text = format_toman(ref_cfg["reward_toman"])

    await callback.answer()
    await callback.message.answer(
        f"🎁 <b>دعوت از دوستان — {escape_html(config.shop_name)}</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        f"با ارسال لینک اختصاصی زیر برای دوستانت، به ازای هر عضو جدید <b>{reward_text}</b> اعتبار رایگان به کیف پولت اضافه میشه!\n\n"
        f"🔗 لینک اختصاصی شما:\n<code>{ref_link}</code>\n\n"
        f"👥 تعداد دعوت‌های موفق شما: <b>{to_persian_digits(count)} نفر</b>"
    )


@router.callback_query(TopUpPresetCB.filter())
async def cb_topup_preset(
    callback: CallbackQuery,
    callback_data: TopUpPresetCB,
    state: FSMContext,
    config: Config,
) -> None:
    await callback.answer()
    if not isinstance(callback.message, Message):
        return

    if callback_data.amount == 0:
        await state.set_state(WalletStates.waiting_topup_amount)
        await callback.message.answer(
            f"✏️ مبلغ دلخواه شارژ را به <b>تومان</b> ارسال کنید (حداقل {format_toman(_MIN_TOPUP_TOMAN)}):",
            reply_markup=get_topup_cancel_keyboard(),
        )
        return

    await _send_topup_checkout(callback.message, state, config, callback_data.amount)


@router.message(WalletStates.waiting_topup_amount, F.text)
async def handle_topup_custom_amount(message: Message, state: FSMContext, config: Config) -> None:
    if not message.text:
        return
    cleaned = message.text.strip().replace(",", "").translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))
    if not cleaned.isdigit() or int(cleaned) < _MIN_TOPUP_TOMAN:
        await message.answer(
            f"⚠️ لطفاً عددی برابر یا بیشتر از {format_toman(_MIN_TOPUP_TOMAN)} ارسال کنید.",
            reply_markup=get_topup_cancel_keyboard(),
        )
        return
    await _send_topup_checkout(message, state, config, int(cleaned))


@router.message(WalletStates.waiting_topup_receipt, F.photo)
async def handle_topup_receipt_photo(
    message: Message,
    state: FSMContext,
    db: Database,
    config: Config,
    bot: Bot,
) -> None:
    if message.from_user is None or not message.photo:
        return

    data = await state.get_data()
    amount = int(data.get("topup_amount", 0) or 0)
    await state.clear()

    if amount <= 0:
        await message.answer("اطلاعات درخواست شارژ پیدا نشد. لطفاً دوباره از منوی کیف پول اقدام کنید.")
        return

    file_id = message.photo[-1].file_id
    req = await db.create_topup_request(
        user_id=message.from_user.id,
        amount_toman=amount,
        receipt_file_id=file_id,
    )

    req_num = to_persian_digits(req.id)
    await message.answer(
        f"✅ <b>فیش شارژ کیف پول #{req_num} دریافت شد!</b>\n"
        f"مبلغ: <b>{format_toman(amount)}</b>\n\n"
        "پس از بررسی مدیر، موجودی شما به‌صورت آنی افزایش پیدا می‌کند. 🙏"
    )

    username_label = f"@{escape_html(message.from_user.username)}" if message.from_user.username else "ندارد"
    caption = (
        f"💳 <b>درخواست شارژ کیف پول #{req_num}</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        f"👤 کاربر: <b>{escape_html(message.from_user.full_name or 'کاربر')}</b> ({username_label})\n"
        f"🆔 شناسه: <code>{message.from_user.id}</code>\n"
        f"💰 مبلغ درخواستی: <b>{format_toman(amount)}</b>\n"
        "📌 وضعیت: 🕵️ در انتظار تأیید ادمین"
    )

    for admin_id in config.admin_ids:
        try:
            await bot.send_photo(
                chat_id=admin_id,
                photo=file_id,
                caption=caption,
                reply_markup=get_admin_topup_action_keyboard(req.id),
            )
        except TelegramAPIError as exc:
            logger.warning("ارسال فیش شارژ #%s به ادمین %s ناموفق بود: %s", req.id, admin_id, exc)


@router.message(WalletStates.waiting_topup_receipt)
async def handle_topup_receipt_invalid(message: Message) -> None:
    await message.answer(
        "⚠️ لطفاً فقط <b>تصویر (عکس) فیش واریزی</b> را ارسال کنید یا روی «❌ انصراف» بزنید.",
        reply_markup=get_topup_cancel_keyboard(),
    )


# ---------- تأیید و رد شارژ کیف پول توسط ادمین ----------

@router.callback_query(AdminTopUpCB.filter(F.action == "cancel"), IsAdminFilter())
async def cb_admin_topup_cancel(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.answer("عملیات لغو شد.")
    if isinstance(callback.message, Message):
        try:
            await callback.message.edit_text("↩️ عملیات بررسی شارژ لغو شد.")
        except TelegramBadRequest:
            pass


@router.callback_query(AdminTopUpCB.filter(F.action == "approve"), IsAdminFilter())
async def cb_admin_topup_approve(
    callback: CallbackQuery,
    callback_data: AdminTopUpCB,
    db: Database,
    bot: Bot,
) -> None:
    admin_name = callback.from_user.full_name if callback.from_user else "مدیر"
    ok, req, new_balance = await db.approve_topup_request(callback_data.request_id, admin_name)
    if not ok or req is None:
        await callback.answer("این درخواست قبلاً بررسی شده است.", show_alert=True)
        if isinstance(callback.message, Message):
            try:
                await callback.message.edit_reply_markup(reply_markup=None)
            except TelegramBadRequest:
                pass
        return

    await callback.answer("✅ کیف پول کاربر شارژ شد!")
    req_num = to_persian_digits(req.id)
    if isinstance(callback.message, Message):
        new_cap = (
            f"✅ <b>شارژ کیف پول #{req_num} تأیید شد</b>\n"
            f"توسط: {escape_html(admin_name)}\n"
            f"مبلغ: <b>{format_toman(req.amount_toman)}</b>\n"
            f"موجودی جدید کاربر: <b>{format_toman(new_balance)}</b>"
        )
        try:
            if callback.message.photo:
                await callback.message.edit_caption(caption=new_cap, reply_markup=None)
            else:
                await callback.message.edit_text(text=new_cap, reply_markup=None)
        except TelegramAPIError:
            pass

    try:
        await bot.send_message(
            chat_id=req.user_id,
            text=(
                f"🎉 <b>شارژ کیف پول #{req_num} تأیید شد!</b>\n"
                f"مبلغ <b>{format_toman(req.amount_toman)}</b> به حساب شما اضافه گردید.\n"
                f"💰 موجودی فعلی: <b>{format_toman(new_balance)}</b>"
            ),
        )
    except TelegramAPIError as exc:
        logger.warning("ارسال پیام تأیید شارژ به کاربر %s ناموفق بود: %s", req.user_id, exc)


@router.callback_query(AdminTopUpCB.filter(F.action == "reject"), IsAdminFilter())
async def cb_admin_topup_reject_start(
    callback: CallbackQuery,
    callback_data: AdminTopUpCB,
    state: FSMContext,
    db: Database,
) -> None:
    req = await db.get_topup_request(callback_data.request_id)
    if req is None or req.status.value != "pending":
        await callback.answer("این درخواست قبلاً بررسی شده است.", show_alert=True)
        return

    await state.set_state(AdminTopUpStates.waiting_reject_reason)
    await state.update_data(
        topup_req_id=req.id,
        topup_chat_id=callback.message.chat.id if isinstance(callback.message, Message) else None,
        topup_msg_id=callback.message.message_id if isinstance(callback.message, Message) else None,
        topup_has_photo=bool(isinstance(callback.message, Message) and callback.message.photo),
    )
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.reply(
            f"❌ دلیل رد درخواست شارژ #{to_persian_digits(req.id)} را بنویسید:",
            reply_markup=get_admin_topup_cancel_keyboard(req.id),
        )


@router.message(AdminTopUpStates.waiting_reject_reason, IsAdminFilter(), F.text)
async def handle_admin_topup_reject_reason(
    message: Message,
    state: FSMContext,
    db: Database,
    bot: Bot,
) -> None:
    if not message.text:
        return
    reason = message.text.strip()
    data = await state.get_data()
    req_id = int(data.get("topup_req_id", 0) or 0)
    ok, req = await db.reject_topup_request(req_id, reason)
    await state.clear()

    if not ok or req is None:
        await message.answer("این درخواست قبلاً بررسی شده است.")
        return

    req_num = to_persian_digits(req.id)
    chat_id = data.get("topup_chat_id")
    msg_id = data.get("topup_msg_id")
    has_photo = bool(data.get("topup_has_photo", True))
    if chat_id and msg_id:
        new_cap = f"❌ <b>درخواست شارژ #{req_num} رد شد</b>\nدلیل: {escape_html(reason)}"
        try:
            if has_photo:
                await bot.edit_message_caption(chat_id=chat_id, message_id=msg_id, caption=new_cap, reply_markup=None)
            else:
                await bot.edit_message_text(chat_id=chat_id, message_id=msg_id, text=new_cap, reply_markup=None)
        except TelegramAPIError:
            pass

    try:
        await bot.send_message(
            chat_id=req.user_id,
            text=f"❌ <b>درخواست شارژ کیف پول #{req_num} رد شد</b>\nدلیل: {escape_html(reason)}",
        )
    except TelegramAPIError:
        pass

    await message.answer(f"❌ درخواست شارژ #{req_num} رد شد و به کاربر اطلاع داده شد.")
