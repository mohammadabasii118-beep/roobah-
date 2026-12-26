"""هندلرهای شارژ کیف پول (کارت‌به‌کارت + تأیید ادمین) و لینک دعوت دوستان — فقط کیبورد پایین صفحه."""

from __future__ import annotations

import logging
import re

from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from config import Config
from database.db import Database
from filters.admin import IsAdminFilter
from keyboards.reply import (
    BTN_ADM_APPROVE,
    BTN_ADM_HOME,
    BTN_ADM_REJECT,
    BTN_ADM_TOPUPS,
    BTN_CANCEL,
    BTN_TOPUP_CUSTOM,
    BTN_WALLET_REFERRAL,
    BTN_WALLET_TOPUP,
    TOPUP_PRESET_MAP,
    get_admin_back_home_keyboard,
    get_admin_order_action_keyboard,
    get_admin_pending_topups_keyboard,
    get_admin_topup_alert_keyboard,
    get_cancel_keyboard,
    get_main_menu_keyboard,
    get_topup_presets_keyboard,
    get_wallet_menu_keyboard,
)
from states import AdminMenuStates, AdminTopUpStates, WalletStates
from utils.formatting import escape_html, format_toman, to_persian_digits

logger = logging.getLogger("roobah_market.wallet")
router = Router(name="wallet_router")

_MIN_TOPUP_TOMAN = 10_000
_PERSIAN_TO_EN = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")
_TOPUP_JUMP_RE = re.compile(r"^🔍 بررسی شارژ #([\d۰-۹]+)$")


async def _send_topup_checkout(message: Message, state: FSMContext, config: Config, amount: int) -> None:
    await state.set_state(WalletStates.waiting_topup_receipt)
    await state.update_data(topup_amount=amount)
    await message.answer(
        f"💳 <b>شارژ کیف پول — {format_toman(amount)}</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        f"شماره کارت: <code>{escape_html(config.card_number)}</code>\n"
        f"به نام: <b>{escape_html(config.card_holder_name)}</b>\n\n"
        "لطفاً دقیقاً مبلغ بالا را واریز کرده و سپس <b>تصویر (عکس) فیش واریزی</b> را همین‌جا ارسال کنید.",
        reply_markup=get_cancel_keyboard(),
    )


async def _open_topup_detail(message: Message, state: FSMContext, db: Database, request_id: int) -> None:
    req = await db.get_topup_request(request_id)
    if req is None:
        await message.answer("این درخواست شارژ پیدا نشد.", reply_markup=get_admin_back_home_keyboard())
        return
    user = await db.get_user(req.user_id)
    username_label = f"@{escape_html(user.username)}" if (user and user.username) else "ندارد"
    user_name = escape_html(user.full_name) if user else str(req.user_id)
    req_num = to_persian_digits(req.id)

    caption = (
        f"💳 <b>درخواست شارژ کیف پول #{req_num}</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        f"👤 کاربر: <b>{user_name}</b> ({username_label})\n"
        f"🆔 شناسه: <code>{req.user_id}</code>\n"
        f"💰 مبلغ درخواستی: <b>{format_toman(req.amount_toman)}</b>\n"
        f"📌 وضعیت: {'🕵️ در انتظار تأیید' if req.status.value == 'pending' else req.status.value}"
    )

    if req.status.value == "pending":
        await state.set_state(AdminMenuStates.topup_detail)
        await state.update_data(admin_topup_id=req.id)
        markup = get_admin_order_action_keyboard()
    else:
        markup = get_admin_back_home_keyboard()

    if req.receipt_file_id:
        await message.answer_photo(photo=req.receipt_file_id, caption=caption, reply_markup=markup)
    else:
        await message.answer(caption, reply_markup=markup)


# ---------- بخش کاربر: کیف پول و دعوت دوستان ----------

@router.message(
    F.text == BTN_CANCEL,
    StateFilter(WalletStates.choosing_topup_amount, WalletStates.waiting_topup_amount, WalletStates.waiting_topup_receipt),
)
async def handle_wallet_cancel(message: Message, state: FSMContext) -> None:
    await state.clear()
    await message.answer("❌ درخواست شارژ کیف پول لغو شد.", reply_markup=get_main_menu_keyboard())


@router.message(WalletStates.menu, F.text == BTN_WALLET_TOPUP)
async def handle_wallet_topup_start(message: Message, state: FSMContext) -> None:
    await state.set_state(WalletStates.choosing_topup_amount)
    await message.answer(
        "➕ <b>افزایش موجودی کیف پول</b>\n\nمبلغ مورد نظر برای شارژ را از دکمه‌های پایین انتخاب کنید 👇",
        reply_markup=get_topup_presets_keyboard(),
    )


@router.message(WalletStates.menu, F.text == BTN_WALLET_REFERRAL)
async def handle_wallet_referral(message: Message, db: Database, config: Config, bot: Bot) -> None:
    if message.from_user is None:
        return
    ref_cfg = await db.get_referral_settings()
    if not ref_cfg["enabled"]:
        await message.answer("سیستم دعوت دوستان فعلاً غیرفعال است.", reply_markup=get_wallet_menu_keyboard())
        return

    me = await bot.get_me()
    ref_link = f"https://t.me/{me.username}?start=ref_{message.from_user.id}"
    count = await db.get_referral_count(message.from_user.id)
    reward_text = format_toman(ref_cfg["reward_toman"])

    await message.answer(
        f"🎁 <b>دعوت از دوستان — {escape_html(config.shop_name)}</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        f"با ارسال لینک اختصاصی زیر برای دوستانت، به ازای هر عضو جدید <b>{reward_text}</b> اعتبار رایگان به کیف پولت اضافه میشه!\n\n"
        f"🔗 لینک اختصاصی شما:\n<code>{ref_link}</code>\n\n"
        f"👥 تعداد دعوت‌های موفق شما: <b>{to_persian_digits(count)} نفر</b>",
        reply_markup=get_wallet_menu_keyboard(),
    )


@router.message(WalletStates.choosing_topup_amount, F.text)
async def handle_topup_preset_choice(message: Message, state: FSMContext, config: Config) -> None:
    if not message.text:
        return
    choice = message.text.strip()
    if choice == BTN_TOPUP_CUSTOM:
        await state.set_state(WalletStates.waiting_topup_amount)
        await message.answer(
            f"✏️ مبلغ دلخواه شارژ را به <b>تومان</b> ارسال کنید (حداقل {format_toman(_MIN_TOPUP_TOMAN)}):",
            reply_markup=get_cancel_keyboard(),
        )
        return

    amount = TOPUP_PRESET_MAP.get(choice)
    if amount is None:
        await message.answer("لطفاً یکی از مبالغ پایین را انتخاب کنید.", reply_markup=get_topup_presets_keyboard())
        return

    await _send_topup_checkout(message, state, config, amount)


@router.message(WalletStates.waiting_topup_amount, F.text)
async def handle_topup_custom_amount(message: Message, state: FSMContext, config: Config) -> None:
    if not message.text:
        return
    cleaned = message.text.strip().replace(",", "").translate(_PERSIAN_TO_EN)
    if not cleaned.isdigit() or int(cleaned) < _MIN_TOPUP_TOMAN:
        await message.answer(
            f"⚠️ لطفاً عددی برابر یا بیشتر از {format_toman(_MIN_TOPUP_TOMAN)} ارسال کنید.",
            reply_markup=get_cancel_keyboard(),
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
        await message.answer(
            "اطلاعات درخواست شارژ پیدا نشد. لطفاً دوباره از منوی کیف پول اقدام کنید.",
            reply_markup=get_main_menu_keyboard(),
        )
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
        "پس از بررسی مدیر، موجودی شما به‌صورت آنی افزایش پیدا می‌کند. 🙏",
        reply_markup=get_main_menu_keyboard(),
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
                reply_markup=get_admin_topup_alert_keyboard(req.id),
            )
        except TelegramAPIError as exc:
            logger.warning("ارسال فیش شارژ #%s به ادمین %s ناموفق بود: %s", req.id, admin_id, exc)


@router.message(WalletStates.waiting_topup_receipt)
async def handle_topup_receipt_invalid(message: Message) -> None:
    await message.answer(
        "⚠️ لطفاً فقط <b>تصویر (عکس) فیش واریزی</b> را ارسال کنید یا روی «❌ انصراف» بزنید.",
        reply_markup=get_cancel_keyboard(),
    )


# ---------- بخش ادمین: بررسی، تأیید و رد شارژ کیف پول ----------

@router.message(AdminMenuStates.home, F.text.startswith(BTN_ADM_TOPUPS), IsAdminFilter())
async def handle_admin_topups_list(message: Message, state: FSMContext, db: Database) -> None:
    pending = await db.get_pending_topup_requests(limit=20)
    if not pending:
        await message.answer(
            "💳 <b>درخواست‌های شارژ در انتظار تأیید</b>\n\nدر حال حاضر درخواست شارژی در انتظار بررسی نیست. ✨",
            reply_markup=get_admin_back_home_keyboard(),
        )
        return
    markup, topup_map = get_admin_pending_topups_keyboard(pending)
    await state.set_state(AdminMenuStates.topups_list)
    await state.update_data(admin_topup_map=topup_map)
    await message.answer(
        f"💳 <b>درخواست‌های شارژ در انتظار ({to_persian_digits(len(pending))} مورد):</b>\n"
        "یکی را از دکمه‌های پایین انتخاب کنید 👇",
        reply_markup=markup,
    )


@router.message(F.text.regexp(_TOPUP_JUMP_RE), IsAdminFilter(), StateFilter("*"))
async def handle_admin_topup_jump(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text:
        return
    match = _TOPUP_JUMP_RE.match(message.text.strip())
    if not match:
        return
    req_id = int(match.group(1).translate(_PERSIAN_TO_EN))
    await _open_topup_detail(message, state, db, req_id)


@router.message(AdminMenuStates.topups_list, F.text, IsAdminFilter())
async def handle_admin_pick_topup(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text:
        return
    text = message.text.strip()
    if text == BTN_ADM_HOME:
        return
    data = await state.get_data()
    topup_map: dict[str, int] = data.get("admin_topup_map") or {}
    req_id = topup_map.get(text)
    if not req_id:
        await message.answer("لطفاً یکی از درخواست‌های شارژ پایین را انتخاب کنید.")
        return
    await _open_topup_detail(message, state, db, int(req_id))


@router.message(AdminMenuStates.topup_detail, F.text == BTN_ADM_APPROVE, IsAdminFilter())
async def handle_admin_topup_approve(
    message: Message,
    state: FSMContext,
    db: Database,
    bot: Bot,
) -> None:
    data = await state.get_data()
    req_id = int(data.get("admin_topup_id", 0) or 0)
    admin_name = message.from_user.full_name if message.from_user else "مدیر"
    ok, req, new_balance = await db.approve_topup_request(req_id, admin_name)
    await state.set_state(AdminMenuStates.home)
    if not ok or req is None:
        await message.answer("این درخواست قبلاً بررسی شده است.", reply_markup=get_admin_back_home_keyboard())
        return

    req_num = to_persian_digits(req.id)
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

    await message.answer(
        f"✅ <b>شارژ کیف پول #{req_num} تأیید شد!</b>\n"
        f"مبلغ: <b>{format_toman(req.amount_toman)}</b>\n"
        f"موجودی جدید کاربر: <b>{format_toman(new_balance)}</b>",
        reply_markup=get_admin_back_home_keyboard(),
    )


@router.message(AdminMenuStates.topup_detail, F.text == BTN_ADM_REJECT, IsAdminFilter())
async def handle_admin_topup_reject_start(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    req_id = int(data.get("admin_topup_id", 0) or 0)
    await state.set_state(AdminTopUpStates.waiting_reject_reason)
    await state.update_data(topup_req_id=req_id)
    await message.answer(
        f"❌ دلیل رد درخواست شارژ #{to_persian_digits(req_id)} را به صورت متن بنویسید:",
        reply_markup=get_cancel_keyboard(),
    )


@router.message(AdminTopUpStates.waiting_reject_reason, F.text == BTN_CANCEL, IsAdminFilter())
async def handle_admin_topup_reject_cancel(message: Message, state: FSMContext) -> None:
    await state.set_state(AdminMenuStates.home)
    await message.answer("↩️ عملیات بررسی شارژ لغو شد.", reply_markup=get_admin_back_home_keyboard())


@router.message(AdminTopUpStates.waiting_reject_reason, F.text, IsAdminFilter())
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
    await state.set_state(AdminMenuStates.home)

    if not ok or req is None:
        await message.answer("این درخواست قبلاً بررسی شده است.", reply_markup=get_admin_back_home_keyboard())
        return

    req_num = to_persian_digits(req.id)
    try:
        await bot.send_message(
            chat_id=req.user_id,
            text=f"❌ <b>درخواست شارژ کیف پول #{req_num} رد شد</b>\nدلیل: {escape_html(reason)}",
        )
    except TelegramAPIError:
        pass

    await message.answer(
        f"❌ درخواست شارژ #{req_num} رد شد و به کاربر اطلاع داده شد.",
        reply_markup=get_admin_back_home_keyboard(),
    )
