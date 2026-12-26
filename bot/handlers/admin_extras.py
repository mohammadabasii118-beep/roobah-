"""ابزارهای تکمیلی پنل مدیریت: ویرایش دکمه‌ها و ایموجی پرمیوم، جوین اجباری، دعوت دوستان و بکاپ فوری."""

from __future__ import annotations

from aiogram import Bot, F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from config import Config
from database.db import Database
from filters.admin import IsAdminFilter
from keyboards.inline import (
    AdminBtnCB,
    AdminCB,
    AdminFJCB,
    AdminRefCB,
    get_admin_back_home_keyboard,
    get_admin_button_detail_keyboard,
    get_admin_button_style_keyboard,
    get_admin_buttons_list_keyboard,
    get_admin_force_join_keyboard,
    get_admin_referral_keyboard,
)
from keyboards.reply import get_main_menu_keyboard
from services.backup import send_database_backup
from states import AdminButtonStates, AdminForceJoinStates, AdminReferralStates
from utils.buttons import (
    get_button_config,
    get_button_meta,
    get_style_label,
    reset_button_in_memory,
    set_button_config_in_memory,
)
from utils.formatting import escape_html, format_toman, to_persian_digits

router = Router(name="admin_extras_router")


def _build_button_detail_text(button_key: str) -> str:
    meta = get_button_meta(button_key)
    cfg = get_button_config(button_key)
    title = meta.title if meta else button_key
    emoji_line = f"<code>{escape_html(cfg['emoji_id'])}</code>" if cfg["emoji_id"] else "ندارد (پیش‌فرض)"
    kind = "کیبورد اصلی پایین صفحه" if (meta and meta.is_reply) else "دکمه شیشه‌ای داخل پیام"
    return (
        f"🎨 <b>تنظیمات {escape_html(title)}</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        f"📍 نوع دکمه: {kind}\n"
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


# ---------- ویرایش دکمه‌ها، رنگ و ایموجی پرمیوم ----------

@router.callback_query(AdminCB.filter(F.action == "buttons"), IsAdminFilter(), StateFilter("*"))
@router.callback_query(AdminBtnCB.filter(F.action == "list"), IsAdminFilter(), StateFilter("*"))
async def cb_buttons_list(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.edit_text(
            "🎨 <b>ویرایش دکمه‌ها، رنگ و ایموجی پرمیوم</b>\n\n"
            "روی هر دکمه بزنید تا متن، رنگ یا ایموجی پرمیوم آن را بدون نیاز به ریستارت عوض کنید:",
            reply_markup=get_admin_buttons_list_keyboard(),
        )


@router.callback_query(AdminBtnCB.filter(F.action == "view"), IsAdminFilter())
async def cb_button_view(callback: CallbackQuery, callback_data: AdminBtnCB) -> None:
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.edit_text(
            _build_button_detail_text(callback_data.key),
            reply_markup=get_admin_button_detail_keyboard(callback_data.key),
        )


@router.callback_query(AdminBtnCB.filter(F.action == "edit_text"), IsAdminFilter())
async def cb_button_edit_text(callback: CallbackQuery, callback_data: AdminBtnCB, state: FSMContext) -> None:
    await state.set_state(AdminButtonStates.waiting_text)
    await state.update_data(btn_key=callback_data.key)
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.answer("✏️ متن جدید این دکمه را ارسال کنید (یا /admin برای انصراف):")


@router.message(AdminButtonStates.waiting_text, IsAdminFilter(), F.text)
async def handle_button_new_text(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text:
        return
    data = await state.get_data()
    key = str(data.get("btn_key", ""))
    set_button_config_in_memory(key, text=message.text.strip())
    await db.save_buttons_config()
    await state.clear()

    meta = get_button_meta(key)
    await message.answer(
        "✅ متن دکمه با موفقیت ذخیره شد!\n\n" + _build_button_detail_text(key),
        reply_markup=get_admin_button_detail_keyboard(key),
    )
    if meta and meta.is_reply:
        await message.answer("پیش‌نمایش کیبورد اصلی به‌روزشده 👇", reply_markup=get_main_menu_keyboard())


@router.callback_query(AdminBtnCB.filter(F.action == "edit_emoji"), IsAdminFilter())
async def cb_button_edit_emoji(callback: CallbackQuery, callback_data: AdminBtnCB, state: FSMContext) -> None:
    await state.set_state(AdminButtonStates.waiting_emoji)
    await state.update_data(btn_key=callback_data.key)
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.answer(
            "⭐️ <b>تنظیم ایموجی پرمیوم دکمه</b>\n\n"
            "کافی است <b>خودِ ایموجی پرمیوم</b> را در یک پیام بفرستید (ربات خودش آیدی را استخراج می‌کند!) "
            "یا آیدی عددی آن را مستقیماً ارسال کنید.\n"
            "<i>(برای انصراف /admin را بزنید.)</i>"
        )


@router.message(AdminButtonStates.waiting_emoji, IsAdminFilter(), F.text)
async def handle_button_new_emoji(message: Message, state: FSMContext, db: Database) -> None:
    emoji_id: str | None = None

    # استخراج خودکار آیدی ایموجی پرمیوم از پیام ارسالی کاربر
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
    key = str(data.get("btn_key", ""))
    set_button_config_in_memory(key, emoji_id=emoji_id)
    await db.save_buttons_config()
    await state.clear()

    meta = get_button_meta(key)
    await message.answer(
        f"✅ ایموجی پرمیوم با آیدی <code>{emoji_id}</code> روی دکمه تنظیم شد!\n\n"
        + _build_button_detail_text(key),
        reply_markup=get_admin_button_detail_keyboard(key),
    )
    if meta and meta.is_reply:
        await message.answer("پیش‌نمایش کیبورد اصلی به‌روزشده 👇", reply_markup=get_main_menu_keyboard())


@router.callback_query(AdminBtnCB.filter(F.action == "clear_emoji"), IsAdminFilter())
async def cb_button_clear_emoji(callback: CallbackQuery, callback_data: AdminBtnCB, db: Database) -> None:
    set_button_config_in_memory(callback_data.key, emoji_id="")
    await db.save_buttons_config()
    await callback.answer("ایموجی پرمیوم دکمه حذف شد.")
    if isinstance(callback.message, Message):
        await callback.message.edit_text(
            _build_button_detail_text(callback_data.key),
            reply_markup=get_admin_button_detail_keyboard(callback_data.key),
        )


@router.callback_query(AdminBtnCB.filter(F.action == "style_menu"), IsAdminFilter())
async def cb_button_style_menu(callback: CallbackQuery, callback_data: AdminBtnCB) -> None:
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.edit_text(
            "🎨 رنگ دلخواه را برای این دکمه انتخاب کنید:",
            reply_markup=get_admin_button_style_keyboard(callback_data.key),
        )


@router.callback_query(AdminBtnCB.filter(F.action == "set_style"), IsAdminFilter())
async def cb_button_set_style(callback: CallbackQuery, callback_data: AdminBtnCB, db: Database) -> None:
    set_button_config_in_memory(callback_data.key, style=callback_data.extra)
    await db.save_buttons_config()
    await callback.answer(f"رنگ دکمه روی {get_style_label(callback_data.extra)} تنظیم شد.")
    if isinstance(callback.message, Message):
        await callback.message.edit_text(
            _build_button_detail_text(callback_data.key),
            reply_markup=get_admin_button_detail_keyboard(callback_data.key),
        )
        meta = get_button_meta(callback_data.key)
        if meta and meta.is_reply:
            await callback.message.answer("پیش‌نمایش کیبورد اصلی 👇", reply_markup=get_main_menu_keyboard())


@router.callback_query(AdminBtnCB.filter(F.action == "reset"), IsAdminFilter())
async def cb_button_reset(callback: CallbackQuery, callback_data: AdminBtnCB, db: Database) -> None:
    reset_button_in_memory(callback_data.key)
    await db.save_buttons_config()
    await callback.answer("دکمه به حالت پیش‌فرض برگشت.", show_alert=True)
    if isinstance(callback.message, Message):
        await callback.message.edit_text(
            _build_button_detail_text(callback_data.key),
            reply_markup=get_admin_button_detail_keyboard(callback_data.key),
        )


# ---------- جوین اجباری کانال ----------

@router.callback_query(AdminCB.filter(F.action == "force_join"), IsAdminFilter(), StateFilter("*"))
async def cb_force_join_menu(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    await state.clear()
    text, enabled = await _build_force_join_text(db)
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.edit_text(text, reply_markup=get_admin_force_join_keyboard(enabled))


@router.callback_query(AdminFJCB.filter(F.action == "toggle"), IsAdminFilter())
async def cb_force_join_toggle(callback: CallbackQuery, db: Database) -> None:
    channel = (await db.get_setting("force_join_channel", "")).strip()
    cur = (await db.get_setting("force_join_enabled", "0")) == "1"
    if not cur and not channel:
        await callback.answer("ابتدا آیدی یا شناسه کانال را تنظیم کنید.", show_alert=True)
        return
    await db.set_setting("force_join_enabled", "0" if cur else "1")
    text, enabled = await _build_force_join_text(db)
    await callback.answer("جوین اجباری روشن شد." if enabled else "جوین اجباری خاموش شد.")
    if isinstance(callback.message, Message):
        await callback.message.edit_text(text, reply_markup=get_admin_force_join_keyboard(enabled))


@router.callback_query(AdminFJCB.filter(F.action == "set_channel"), IsAdminFilter())
async def cb_force_join_set_channel(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminForceJoinStates.waiting_channel)
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.answer(
            "📢 آیدی کانال (مثلاً <code>@roobah_market</code>) یا شناسه عددی آن (مثلاً <code>-1001234567890</code>) را ارسال کنید:"
        )


@router.message(AdminForceJoinStates.waiting_channel, IsAdminFilter(), F.text)
async def handle_force_join_channel(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text:
        return
    ch = message.text.strip()
    await db.set_setting("force_join_channel", ch)
    if ch.startswith("@"):
        await db.set_setting("force_join_link", f"https://t.me/{ch.lstrip('@')}")
    await state.clear()
    text, enabled = await _build_force_join_text(db)
    await message.answer("✅ کانال ذخیره شد.\n\n" + text, reply_markup=get_admin_force_join_keyboard(enabled))


@router.callback_query(AdminFJCB.filter(F.action == "set_link"), IsAdminFilter())
async def cb_force_join_set_link(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminForceJoinStates.waiting_link)
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.answer("🔗 لینک دعوت کانال را ارسال کنید (مثلاً <code>https://t.me/roobah_market</code>):")


@router.message(AdminForceJoinStates.waiting_link, IsAdminFilter(), F.text)
async def handle_force_join_link(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text or not message.text.strip().startswith("http"):
        await message.answer("⚠️ لینک باید با https:// شروع شود.")
        return
    await db.set_setting("force_join_link", message.text.strip())
    await state.clear()
    text, enabled = await _build_force_join_text(db)
    await message.answer("✅ لینک عضویت ذخیره شد.\n\n" + text, reply_markup=get_admin_force_join_keyboard(enabled))


# ---------- تنظیمات دعوت دوستان ----------

@router.callback_query(AdminCB.filter(F.action == "referral"), IsAdminFilter(), StateFilter("*"))
async def cb_referral_menu(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    await state.clear()
    text, enabled = await _build_referral_text(db)
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.edit_text(text, reply_markup=get_admin_referral_keyboard(enabled))


@router.callback_query(AdminRefCB.filter(F.action == "toggle"), IsAdminFilter())
async def cb_referral_toggle(callback: CallbackQuery, db: Database) -> None:
    cur = (await db.get_setting("referral_enabled", "1")) == "1"
    await db.set_setting("referral_enabled", "0" if cur else "1")
    text, enabled = await _build_referral_text(db)
    await callback.answer("دعوت دوستان فعال شد." if enabled else "دعوت دوستان غیرفعال شد.")
    if isinstance(callback.message, Message):
        await callback.message.edit_text(text, reply_markup=get_admin_referral_keyboard(enabled))


@router.callback_query(AdminRefCB.filter(F.action == "set_reward"), IsAdminFilter())
async def cb_referral_set_reward(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminReferralStates.waiting_reward)
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.answer("💰 مبلغ هدیه هر دعوت موفق را به <b>تومان</b> ارسال کنید (مثلاً <code>20000</code>):")


@router.message(AdminReferralStates.waiting_reward, IsAdminFilter(), F.text)
async def handle_referral_reward(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text:
        return
    cleaned = message.text.strip().replace(",", "").translate(str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789"))
    if not cleaned.isdigit():
        await message.answer("⚠️ لطفاً یک عدد صحیح معتبر ارسال کنید.")
        return
    await db.set_setting("referral_reward_toman", cleaned)
    await state.clear()
    text, enabled = await _build_referral_text(db)
    await message.answer("✅ مبلغ هدیه بروزرسانی شد.\n\n" + text, reply_markup=get_admin_referral_keyboard(enabled))


# ---------- بکاپ فوری دیتابیس ----------

@router.callback_query(AdminCB.filter(F.action == "backup_now"), IsAdminFilter())
async def cb_backup_now(callback: CallbackQuery, bot: Bot, db: Database, config: Config) -> None:
    await callback.answer("در حال تهیه و ارسال بکاپ دیتابیس...")
    sent, failed = await send_database_backup(bot, db, config, manual=True)
    if isinstance(callback.message, Message):
        await callback.message.answer(
            f"💾 <b>نتیجه بکاپ فوری:</b>\n"
            f"✅ ارسال موفق به: <b>{to_persian_digits(sent)}</b> مدیر\n"
            f"❌ ناموفق: <b>{to_persian_digits(failed)}</b>",
            reply_markup=get_admin_back_home_keyboard(),
        )
