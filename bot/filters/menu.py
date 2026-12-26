"""فیلتر پویا برای تشخیص دکمه‌های منوی اصلی حتی پس از تغییر نام توسط ادمین."""

from __future__ import annotations

from aiogram.filters import BaseFilter
from aiogram.types import Message

from utils.buttons import is_reply_button_match


class MainMenuButtonFilter(BaseFilter):
    """تطبیق متن دکمه ارسال‌شده با عنوان فعلی یا پیش‌فرض یک دکمه منوی اصلی."""

    def __init__(self, button_key: str) -> None:
        self.button_key = button_key

    async def __call__(self, message: Message) -> bool:
        return is_reply_button_match(self.button_key, message.text)
