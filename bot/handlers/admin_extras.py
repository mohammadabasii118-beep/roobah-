"""ابزارهای تکمیلی پنل مدیریت: ویرایش دکمه‌ها و ایموجی پرمیوم، جوین اجباری، دعوت دوستان و بکاپ فوری — فقط کیبورد پایین صفحه."""

from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from config import Config
from database.db import Database
from filters.admin import IsAdminFilter
from keyboards.reply import (
    BTN_ADM_BACKUP,
    BTN_ADM_BUTTONS,
    BTN_ADM_FORCE_JOIN,
    BTN_ADM_REFERRAL,
    BTN_BACK,
    BTN_CANCEL,
    BTN_EDBTN_CLEAR_EMOJI,
    BTN_EDBTN_EMOJI,
    BTN_EDBTN_RESET,
    BTN_EDBTN_STYLE,
    BTN_EDBTN_TEXT,
    BTN_FJ_CHANNEL,
    BTN_FJ_LINK,
    BTN_FJ_OFF,
    BTN_FJ_ON,
    BTN_REF_OFF,
    BTN_REF_ON,
    BTN_REF_REWARD,
    get_admin_back_home_keyboard,
    get_admin_button_detail_keyboard,
    get_admin_button_style_keyboard,
    get_admin_buttons_list_keyboard,
    get_admin_force_join_keyboard,
    get_admin_referral_keyboard,
    get_cancel_keyboard,
)
from services.backup import send_database_backup
from states import AdminButtonStates, AdminForceJoinStates, AdminMenuStates, AdminReferralStates
from utils.buttons import (
    get_button_config,
    get_button_meta,
    get_style_label,
    reset_button_in_memory,
    set_button_config_in_memory,
)
from utils.formatting import escape_html, format_toman, to_persian_digits

router = Router(name="admin_extras_router")
_PERSIAN_TO_EN = str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")


def _build_button_detail_text(button_key: str) -> str:
    meta = get_button_meta(button_key)
    cfg = get_button_config(button_key)
    title = meta.title if meta else button_key
    emoji_line = f"<code>{escape_html(cfg['emoji_id'])}</code>" if cfg["emoji_id"] else "ندارد (پیش‌فرض)"
    return (
        f"🎨 <b>تنظیمات {escape_html(title)}</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        f"✏️ متن فعلی: <b>{escape_html(cfg['text'])}</b>\n"
        f"🎨 رنگ دکمه: {get_style_label(cfg['style'])}\n"
        f"⭐️ آیدی ایموجی پرمیوم: {emoji_line}\n\n"
        "<i>نکته: برای نمایش ایموجی پرمیوم روی دکمه‌ها، مالک ربات باید تلگرام پرمیوم یا یوزرنیم Fragment داشته باشد.</i>"
    )


async def _build_force_join_text(db: Database) -> tuple[str, bool]:
    fj = await db.get_force_join_settings()
    status = "🟢 روشن" if fj["enabled"] else "🔴 خاموش"
    ch = fj["channel"] or "ثبت نشده"
    link = fj["link"] or "خودکار از آیدی کانال"
    text = (
        "📢 <b>تنظیمات جوین اجباری کانال</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        f"وضعیت: <b>{status}</b>\n"
        f"کانال: <code>{escape_html(ch)}</code>\n"
        f"لینک عضویت: <code>{escape_html(link)}</code>\n\n"
        "<i>مهم: قبل از روشن کردن جوین اجباری، ربات را حتماً ادمین کانال کنید تا بتواند عضویت کاربران را بررسی نماید.</i>"
    )
    return text, fj["enabled"]


async def _build_referral_text(db: Database) -> tuple[str, bool]:
    ref = await db.get_referral_settings()
    status = "🟢 فعال" if ref["enabled"] else "🔴 غیرفعال"
    text = (
        "🎁 <b>تنظیمات سیستم دعوت دوستان</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        f"وضعیت: <b>{status}</b>\n"
        f"مبلغ هدیه به ازای هر دعوت موفق: <b>{format_toman(ref['reward_toman'])}</b>\n\n"
        "کاربران می‌توانند از بخش «کیف پول / حساب کاربری» لینک اختصاصی خود را دریافت کنند."
    )
    return text, ref["enabled"]


async def _show_buttons_list(message: Message, state: FSMContext) -> None:
    markup, btn_map = get_admin_buttons_list_keyboard()
    await state.set_state(AdminMenuStates.buttons_list)
    await state.update_data(adm_btn_map=btn_map)
    await message.answer(
        "🎨 <b>ویرایش دکمه‌ها، رنگ و ایموجی پرمیوم</b>\n\n"
        "یکی از دکمه‌های پایین را انتخاب کنید تا متن، رنگ یا ایموجی پرمیوم آن را بدون نیاز به ریستارت عوض کنید 👇",
        reply_markup=markup,
    )


# ---------- ویرایش دکمه‌ها، رنگ و ایموجی پرمیوم ----------

@router.message(AdminMenuStates.home, F.text == BTN_ADM_BUTTONS, IsAdminFilter())
async def handle_buttons_list(message: Message, state: FSMContext) -> None:
    await _show_buttons_list(message, state)


@router.message(AdminMenuStates.buttons_list, F.text, IsAdminFilter())
async def handle_button_pick(message: Message, state: FSMContext) -> None:
    if not message.text:
        return
    data = await state.get_data()
    btn_map: dict[str, str] = data.get("adm_btn_map") or {}
    key = btn_map.get(message.text.strip())
    if not key:
        await message.answer("لطفاً یکی از دکمه‌های پایین را انتخاب کنید.")
        return
    await state.set_state(AdminMenuStates.button_detail)
    await state.update_data(adm_btn_key=key)
    await message.answer(_build_button_detail_text(key), reply_markup=get_admin_button_detail_keyboard())


@router.message(AdminMenuStates.button_detail, F.text == BTN_BACK, IsAdminFilter())
async def handle_button_detail_back(message: Message, state: FSMContext) -> None:
    await _show_buttons_list(message, state)


@router.message(AdminMenuStates.button_detail, F.text == BTN_EDBTN_TEXT, IsAdminFilter())
async def handle_button_edit_text(message: Message, state: FSMContext) -> None:
    await state.set_state(AdminButtonStates.waiting_text)
    await message.answer("✏️ متن جدید این دکمه را ارسال کنید:", reply_markup=get_cancel_keyboard())


@router.message(StateFilter(AdminButtonStates.waiting_text, AdminButtonStates.waiting_emoji), F.text == BTN_CANCEL, IsAdminFilter())
async def handle_button_edit_cancel(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    key = str(data.get("adm_btn_key", ""))
    await state.set_state(AdminMenuStates.button_detail)
    await message.answer(_build_button_detail_text(key), reply_markup=get_admin_button_detail_keyboard())


@router.message(AdminButtonStates.waiting_text, F.text, IsAdminFilter())
async def handle_button_new_text(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text:
        return
    data = await state.get_data()
    key = str(data.get("adm_btn_key", ""))
    set_button_config_in_memory(key, text=message.text.strip())
    await db.save_buttons_config()
    await state.set_state(AdminMenuStates.button_detail)
    await message.answer(
        "✅ متن دکمه با موفقیت ذخیره شد!\n\n" + _build_button_detail_text(key),
        reply_markup=get_admin_button_detail_keyboard(),
    )


@router.message(AdminMenuStates.button_detail, F.text == BTN_EDBTN_EMOJI, IsAdminFilter())
async def handle_button_edit_emoji(message: Message, state: FSMContext) -> None:
    await state.set_state(AdminButtonStates.waiting_emoji)
    await message.answer(
        "⭐️ <b>تنظیم ایموجی پرمیوم دکمه</b>\n\n"
        "کافی است <b>خودِ ایموجی پرمیوم</b> را در یک پیام بفرستید (ربات خودش آیدی را استخراج می‌کند!) "
        "یا آیدی عددی آن را مستقیماً ارسال کنید.",
        reply_markup=get_cancel_keyboard(),
    )


@router.message(AdminButtonStates.waiting_emoji, F.text, IsAdminFilter())
async def handle_button_new_emoji(message: Message, state: FSMContext, db: Database) -> None:
    emoji_id: str | None = None
    if message.entities:
        for ent in message.entities:
            if ent.type == "custom_emoji" and ent.custom_emoji_id:
                emoji_id = str(ent.custom_emoji_id)
                break
    if emoji_id is None and message.text and message.text.strip().isdigit():
        emoji_id = message.text.strip()

    if not emoji_id:
        await message.answer(
            "⚠️ ایموجی پرمیوم یا آیدی عددی معتبری پیدا نشد.\n"
            "لطفاً یک <b>ایموجی پرمیوم (Custom Emoji)</b> بفرستید یا آیدی عددی آن را وارد کنید."
        )
        return

    data = await state.get_data()
    key = str(data.get("adm_btn_key", ""))
    set_button_config_in_memory(key, emoji_id=emoji_id)
    await db.save_buttons_config()
    await state.set_state(AdminMenuStates.button_detail)
    await message.answer(
        f"✅ ایموجی پرمیوم با آیدی <code>{emoji_id}</code> تنظیم شد!\n\n" + _build_button_detail_text(key),
        reply_markup=get_admin_button_detail_keyboard(),
    )


@router.message(AdminMenuStates.button_detail, F.text == BTN_EDBTN_CLEAR_EMOJI, IsAdminFilter())
async def handle_button_clear_emoji(message: Message, state: FSMContext, db: Database) -> None:
    data = await state.get_data()
    key = str(data.get("adm_btn_key", ""))
    set_button_config_in_memory(key, emoji_id="")
    await db.save_buttons_config()
    await message.answer(
        "✅ ایموجی پرمیوم حذف شد.\n\n" + _build_button_detail_text(key),
        reply_markup=get_admin_button_detail_keyboard(),
    )


@router.message(AdminMenuStates.button_detail, F.text == BTN_EDBTN_STYLE, IsAdminFilter())
async def handle_button_style_menu(message: Message, state: FSMContext) -> None:
    markup, style_map = get_admin_button_style_keyboard()
    await state.set_state(AdminMenuStates.button_style)
    await state.update_data(adm_style_map=style_map)
    await message.answer("🎨 رنگ دلخواه را برای این دکمه انتخاب کنید 👇", reply_markup=markup)


@router.message(AdminMenuStates.button_style, F.text == BTN_BACK, IsAdminFilter())
async def handle_button_style_back(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    key = str(data.get("adm_btn_key", ""))
    await state.set_state(AdminMenuStates.button_detail)
    await message.answer(_build_button_detail_text(key), reply_markup=get_admin_button_detail_keyboard())


@router.message(AdminMenuStates.button_style, F.text, IsAdminFilter())
async def handle_button_set_style(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text:
        return
    data = await state.get_data()
    style_map: dict[str, str] = data.get("adm_style_map") or {}
    if message.text.strip() not in style_map:
        await message.answer("لطفاً یکی از رنگ‌های پایین را انتخاب کنید.")
        return
    style_code = style_map[message.text.strip()]
    key = str(data.get("adm_btn_key", ""))
    set_button_config_in_memory(key, style=style_code)
    await db.save_buttons_config()
    await state.set_state(AdminMenuStates.button_detail)
    await message.answer(
        f"✅ رنگ دکمه روی <b>{get_style_label(style_code)}</b> تنظیم شد!\n\n" + _build_button_detail_text(key),
        reply_markup=get_admin_button_detail_keyboard(),
    )


@router.message(AdminMenuStates.button_detail, F.text == BTN_EDBTN_RESET, IsAdminFilter())
async def handle_button_reset(message: Message, state: FSMContext, db: Database) -> None:
    data = await state.get_data()
    key = str(data.get("adm_btn_key", ""))
    reset_button_in_memory(key)
    await db.save_buttons_config()
    await message.answer(
        "✅ دکمه به حالت پیش‌فرض برگشت.\n\n" + _build_button_detail_text(key),
        reply_markup=get_admin_button_detail_keyboard(),
    )


# ---------- جوین اجباری کانال ----------

@router.message(AdminMenuStates.home, F.text == BTN_ADM_FORCE_JOIN, IsAdminFilter())
async def handle_force_join_menu(message: Message, state: FSMContext, db: Database) -> None:
    text, enabled = await _build_force_join_text(db)
    await state.set_state(AdminMenuStates.force_join_menu)
    await message.answer(text, reply_markup=get_admin_force_join_keyboard(enabled))


@router.message(AdminMenuStates.force_join_menu, F.text.in_({BTN_FJ_ON, BTN_FJ_OFF}), IsAdminFilter())
async def handle_force_join_toggle(message: Message, db: Database) -> None:
    channel = (await db.get_setting("force_join_channel", "")).strip()
    cur = (await db.get_setting("force_join_enabled", "0")) == "1"
    if not cur and not channel:
        await message.answer("⚠️ ابتدا آیدی یا شناسه کانال را تنظیم کنید.")
        return
    await db.set_setting("force_join_enabled", "0" if cur else "1")
    text, enabled = await _build_force_join_text(db)
    await message.answer(text, reply_markup=get_admin_force_join_keyboard(enabled))


@router.message(AdminMenuStates.force_join_menu, F.text == BTN_FJ_CHANNEL, IsAdminFilter())
async def handle_fj_channel_start(message: Message, state: FSMContext) -> None:
    await state.set_state(AdminForceJoinStates.waiting_channel)
    await message.answer(
        "📢 آیدی کانال (مثلاً <code>@roobah_market</code>) یا شناسه عددی آن (مثلاً <code>-1001234567890</code>) را ارسال کنید:",
        reply_markup=get_cancel_keyboard(),
    )


@router.message(AdminMenuStates.force_join_menu, F.text == BTN_FJ_LINK, IsAdminFilter())
async def handle_fj_link_start(message: Message, state: FSMContext) -> None:
    await state.set_state(AdminForceJoinStates.waiting_link)
    await message.answer(
        "🔗 لینک دعوت کانال را ارسال کنید (مثلاً <code>https://t.me/roobah_market</code>):",
        reply_markup=get_cancel_keyboard(),
    )


@router.message(StateFilter(AdminForceJoinStates.waiting_channel, AdminForceJoinStates.waiting_link), F.text == BTN_CANCEL, IsAdminFilter())
async def handle_fj_cancel(message: Message, state: FSMContext, db: Database) -> None:
    text, enabled = await _build_force_join_text(db)
    await state.set_state(AdminMenuStates.force_join_menu)
    await message.answer(text, reply_markup=get_admin_force_join_keyboard(enabled))


@router.message(AdminForceJoinStates.waiting_channel, F.text, IsAdminFilter())
async def handle_force_join_channel(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text:
        return
    ch = message.text.strip()
    await db.set_setting("force_join_channel", ch)
    if ch.startswith("@"):
        await db.set_setting("force_join_link", f"https://t.me/{ch.lstrip('@')}")
    text, enabled = await _build_force_join_text(db)
    await state.set_state(AdminMenuStates.force_join_menu)
    await message.answer("✅ کانال ذخیره شد.\n\n" + text, reply_markup=get_admin_force_join_keyboard(enabled))


@router.message(AdminForceJoinStates.waiting_link, F.text, IsAdminFilter())
async def handle_force_join_link(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text or not message.text.strip().startswith("http"):
        await message.answer("⚠️ لینک باید با https:// شروع شود.")
        return
    await db.set_setting("force_join_link", message.text.strip())
    text, enabled = await _build_force_join_text(db)
    await state.set_state(AdminMenuStates.force_join_menu)
    await message.answer("✅ لینک عضویت ذخیره شد.\n\n" + text, reply_markup=get_admin_force_join_keyboard(enabled))


# ---------- تنظیمات دعوت دوستان ----------

@router.message(AdminMenuStates.home, F.text == BTN_ADM_REFERRAL, IsAdminFilter())
async def handle_referral_menu(message: Message, state: FSMContext, db: Database) -> None:
    text, enabled = await _build_referral_text(db)
    await state.set_state(AdminMenuStates.referral_menu)
    await message.answer(text, reply_markup=get_admin_referral_keyboard(enabled))


@router.message(AdminMenuStates.referral_menu, F.text.in_({BTN_REF_ON, BTN_REF_OFF}), IsAdminFilter())
async def handle_referral_toggle(message: Message, db: Database) -> None:
    cur = (await db.get_setting("referral_enabled", "1")) == "1"
    await db.set_setting("referral_enabled", "0" if cur else "1")
    text, enabled = await _build_referral_text(db)
    await message.answer(text, reply_markup=get_admin_referral_keyboard(enabled))


@router.message(AdminMenuStates.referral_menu, F.text == BTN_REF_REWARD, IsAdminFilter())
async def handle_referral_reward_start(message: Message, state: FSMContext) -> None:
    await state.set_state(AdminReferralStates.waiting_reward)
    await message.answer(
        "💰 مبلغ هدیه هر دعوت موفق را به <b>تومان</b> ارسال کنید (مثلاً <code>20000</code>):",
        reply_markup=get_cancel_keyboard(),
    )


@router.message(AdminReferralStates.waiting_reward, F.text == BTN_CANCEL, IsAdminFilter())
async def handle_referral_cancel(message: Message, state: FSMContext, db: Database) -> None:
    text, enabled = await _build_referral_text(db)
    await state.set_state(AdminMenuStates.referral_menu)
    await message.answer(text, reply_markup=get_admin_referral_keyboard(enabled))


@router.message(AdminReferralStates.waiting_reward, F.text, IsAdminFilter())
async def handle_referral_reward(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text:
        return
    cleaned = message.text.strip().replace(",", "").translate(_PERSIAN_TO_EN)
    if not cleaned.isdigit():
        await message.answer("⚠️ لطفاً یک عدد صحیح معتبر ارسال کنید.")
        return
    await db.set_setting("referral_reward_toman", cleaned)
    text, enabled = await _build_referral_text(db)
    await state.set_state(AdminMenuStates.referral_menu)
    await message.answer("✅ مبلغ هدیه بروزرسانی شد.\n\n" + text, reply_markup=get_admin_referral_keyboard(enabled))


# ---------- بکاپ فوری دیتابیس ----------

@router.message(AdminMenuStates.home, F.text == BTN_ADM_BACKUP, IsAdminFilter())
async def handle_backup_now(message: Message, bot: Bot, db: Database, config: Config) -> None:
    await message.answer("⏳ در حال تهیه و ارسال بکاپ دیتابیس...")
    sent, failed = await send_database_backup(bot, db, config, manual=True)
    await message.answer(
        f"💾 <b>نتیجه بکاپ فوری:</b>\n"
        f"✅ ارسال موفق به: <b>{to_persian_digits(sent)}</b> مدیر\n"
        f"❌ ناموفق: <b>{to_persian_digits(failed)}</b>",
        reply_markup=get_admin_back_home_keyboard(),
    )
