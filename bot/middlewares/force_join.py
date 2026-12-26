"""میان‌افزار جوین اجباری کانال (قابل تنظیم و خاموش/روشن‌کردن از پنل ادمین)."""

from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware, Bot
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import TelegramAPIError
from aiogram.types import CallbackQuery, InlineKeyboardMarkup, Message, TelegramObject

from config import Config
from database.db import Database
from utils.buttons import build_inline_button
from utils.formatting import escape_html, format_toman

logger = logging.getLogger("roobah_market.force_join")

_MEMBER_OK_STATUSES = {
    ChatMemberStatus.MEMBER,
    ChatMemberStatus.ADMINISTRATOR,
    ChatMemberStatus.CREATOR,
}


def build_force_join_keyboard(channel_link: str) -> InlineKeyboardMarkup:
    rows = []
    if channel_link:
        rows.append([build_inline_button(text="📢 عضویت در کانال", url=channel_link, style="primary")])
    rows.append([build_inline_button(text="✅ عضو شدم (بررسی مجدد)", callback_data="fj:check", style="success")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


async def is_user_channel_member(bot: Bot, channel: str, user_id: int) -> bool:
    """بررسی عضویت کاربر در کانال؛ در صورت خطای دسترسی ربات، به‌صورت امن اجازه عبور می‌دهد."""
    try:
        member = await bot.get_chat_member(chat_id=channel, user_id=user_id)
        return member.status in _MEMBER_OK_STATUSES
    except TelegramAPIError as exc:
        logger.warning(
            "بررسی جوین اجباری در کانال %s ناموفق بود (ممکن است ربات ادمین کانال نباشد): %s",
            channel,
            exc,
        )
        return True


class ForceJoinMiddleware(BaseMiddleware):
    """الزام عضویت در کانال فروشگاه قبل از استفاده کاربران عادی از ربات."""

    async def __call__(
        self,
        handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
        event: TelegramObject,
        data: dict[str, Any],
    ) -> Any:
        user = getattr(event, "from_user", None)
        config: Config | None = data.get("config")
        db: Database | None = data.get("db")
        bot: Bot | None = data.get("bot")

        if user is None or config is None or db is None or bot is None:
            return await handler(event, data)

        # مدیران همیشه معاف هستند
        if user.id in config.admin_ids:
            return await handler(event, data)

        # اجازه پردازش دکمه بررسی عضویت
        if isinstance(event, CallbackQuery) and event.data == "fj:check":
            return await handler(event, data)

        fj = await db.get_force_join_settings()
        if not fj["enabled"] or not fj["channel"]:
            return await handler(event, data)

        # اجازه اجرای /start برای ذخیره لینک دعوت (referral) حتی قبل از عضویت
        if isinstance(event, Message) and event.text and event.text.startswith("/start"):
            # کاربر جدید ابتدا ثبت‌نام شود تا لینک دعوتش نسوزد، سپس پیام عضویت نمایش یابد
            parts = event.text.split(maxsplit=1)
            ref_id = None
            if len(parts) > 1 and parts[1].startswith("ref_"):
                raw_ref = parts[1][4:].strip()
                if raw_ref.isdigit():
                    ref_id = int(raw_ref)
            _, _, awarded = await db.register_user_with_referral(
                user_id=user.id,
                username=user.username,
                full_name=user.full_name or "دوست عزیز",
                referrer_id=ref_id,
            )
            if awarded > 0 and ref_id:
                try:
                    await bot.send_message(
                        chat_id=ref_id,
                        text=f"🎉 یک کاربر جدید با لینک دعوت شما عضو شد و مبلغ <b>{format_toman(awarded)}</b> هدیه به کیف پولتان اضافه گردید!",
                    )
                except TelegramAPIError:
                    pass

        is_member = await is_user_channel_member(bot, fj["channel"], user.id)
        if is_member:
            return await handler(event, data)

        markup = build_force_join_keyboard(fj["link"])
        prompt_text = (
            f"سلام <b>{escape_html(user.full_name or 'دوست عزیز')}</b> عزیز! 👋\n\n"
            f"برای استفاده از فروشگاه <b>{escape_html(config.shop_name)}</b> و اطلاع از تخفیف‌ها، "
            "لطفاً ابتدا در کانال رسمی ما عضو شوید و سپس دکمه «✅ عضو شدم» را بزنید 👇"
        )
        if isinstance(event, Message):
            await event.answer(prompt_text, reply_markup=markup)
        elif isinstance(event, CallbackQuery):
            await event.answer("لطفاً ابتدا در کانال فروشگاه عضو شوید.", show_alert=True)
            if isinstance(event.message, Message):
                await event.message.answer(prompt_text, reply_markup=markup)
        return None
