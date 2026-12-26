"""فیلتر بررسی دسترسی مدیر ربات بر اساس ADMIN_IDS فایل .env."""

from __future__ import annotations

from aiogram.filters import BaseFilter
from aiogram.types import CallbackQuery, Message

from config import Config


class IsAdminFilter(BaseFilter):
    """فیلتری که اجازه دسترسی را فقط به شناسه‌های ثبت‌شده در ADMIN_IDS می‌دهد."""

    async def __call__(self, event: Message | CallbackQuery, config: Config) -> bool:
        user = event.from_user
        if user is None:
            return False
        return user.id in config.admin_ids
