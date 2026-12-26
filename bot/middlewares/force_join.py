"""میان‌افزار جوین اجباری کانال با دکمه پایین صفحه (بدون دکمه شیشه‌ای)."""

from __future__ import annotations

import logging
from typing import Any, Awaitable, Callable

from aiogram import BaseMiddleware, Bot
from aiogram.enums import ChatMemberStatus
from aiogram.exceptions import TelegramAPIError
from aiogram.types import Message, TelegramObject

from config import Config
from database.db import Database
from keyboards.reply import BTN_FORCE_JOIN_CHECK, get_force_join_keyboard
from utils.formatting import escape_html, format_toman

logger = logging.getLogger("roobah_market.force_join")

_MEMBER_OK_STATUSES = {
    ChatMemberStatus.MEMBER,
    ChatMemberStatus.ADMINISTRATOR,
    ChatMemberStatus.CREATOR,
}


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
        if not isinstance(event, Message):
            return await handler(event, data)

        user = event.from_user
        config: Config | None = data.get("config")
        db: Database | None = data.get("db")
        bot: Bot | None = data.get("bot")

        if user is None or config is None or db is None or bot is None:
            return await handler(event, data)

        # مدیران همیشه معاف هستند
        if user.id in config.admin_ids:
            return await handler(event, data)

        # اجازه پردازش دکمه بررسی عضویت پایین صفحه
        if event.text and event.text.strip() == BTN_FORCE_JOIN_CHECK:
            return await handler(event, data)

        fj = await db.get_force_join_settings()
        if not fj["enabled"] or not fj["channel"]:
            return await handler(event, data)

        # ثبت‌نام /start همراه با لینک دعوت حتی قبل از عضویت تا هدیه دعوت نسوزد
        if event.text and event.text.startswith("/start"):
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

        channel_display = fj["link"] or fj["channel"]
        prompt_text = (
            f"سلام <b>{escape_html(user.full_name or 'دوست عزیز')}</b> عزیز! 👋\n\n"
            f"برای استفاده از فروشگاه <b>{escape_html(config.shop_name)}</b> و اطلاع از تخفیف‌ها، "
            "لطفاً ابتدا در کانال رسمی ما عضو شوید:\n\n"
            f"📢 {escape_html(channel_display)}\n\n"
            "پس از عضویت، دکمه <b>«✅ عضو شدم (بررسی مجدد)»</b> در پایین صفحه را بزنید 👇"
        )
        await event.answer(prompt_text, reply_markup=get_force_join_keyboard())
        return None
