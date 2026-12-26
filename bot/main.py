"""نقطه شروع (Entry Point) ربات فروشگاهی تلگرام روباه مارکت — نسخه کامل فاز ۱ تا ۵."""

from __future__ import annotations

import asyncio
import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from aiogram import Bot, Dispatcher, Router
from aiogram.client.default import DefaultBotProperties
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ParseMode
from aiogram.filters import Command
from aiogram.fsm.storage.memory import MemoryStorage
from aiogram.types import CallbackQuery, Message

from config import load_config, mask_proxy_url
from database.db import Database
from handlers import admin, admin_extras, admin_products, admin_settings, order, user, wallet
from keyboards.inline import (
    AdminBtnCB,
    AdminCatCB,
    AdminCB,
    AdminCurrCB,
    AdminDiscCB,
    AdminFJCB,
    AdminOrderCB,
    AdminPickCB,
    AdminProdCB,
    AdminRefCB,
    AdminStockCB,
    AdminTopUpCB,
)
from middlewares.force_join import ForceJoinMiddleware
from services.backup import backup_scheduler_loop
from services.fragment_api import FragmentDeliveryService


def setup_logging(log_file: Path) -> None:
    log_file.parent.mkdir(parents=True, exist_ok=True)
    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-7s | %(name)s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    file_handler = RotatingFileHandler(
        filename=log_file,
        maxBytes=5 * 1024 * 1024,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setFormatter(formatter)

    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setFormatter(formatter)

    root_logger = logging.getLogger()
    root_logger.setLevel(logging.INFO)
    root_logger.handlers.clear()
    root_logger.addHandler(file_handler)
    root_logger.addHandler(console_handler)


def _build_admin_fallback_router() -> Router:
    fallback = Router(name="admin_unauthorized_fallback")

    @fallback.message(Command("admin"))
    async def cmd_admin_unauthorized(message: Message) -> None:
        await message.answer(
            "⛔️ شما دسترسی به بخش مدیریت فروشگاه ندارید.\n"
            "برای خرید و مشاهده محصولات از دکمه فروشگاه استفاده کنید."
        )

    @fallback.callback_query(AdminCB.filter())
    @fallback.callback_query(AdminOrderCB.filter())
    @fallback.callback_query(AdminTopUpCB.filter())
    @fallback.callback_query(AdminCatCB.filter())
    @fallback.callback_query(AdminProdCB.filter())
    @fallback.callback_query(AdminPickCB.filter())
    @fallback.callback_query(AdminCurrCB.filter())
    @fallback.callback_query(AdminDiscCB.filter())
    @fallback.callback_query(AdminStockCB.filter())
    @fallback.callback_query(AdminBtnCB.filter())
    @fallback.callback_query(AdminFJCB.filter())
    @fallback.callback_query(AdminRefCB.filter())
    async def cb_admin_unauthorized(callback: CallbackQuery) -> None:
        await callback.answer("شما مجوز انجام این عملیات را ندارید.", show_alert=True)

    return fallback


async def main() -> None:
    config = load_config()
    setup_logging(config.log_file)
    logger = logging.getLogger("roobah_market")

    db = Database(config.db_path)
    await db.init(env_force_join_channel=config.force_join_channel)

    fragment_service = FragmentDeliveryService(
        api_url=config.fragment_api_url,
        api_key=config.fragment_api_key,
        proxy_url=config.proxy_url,
        dry_run=config.dry_run,
    )
    logger.info("سرویس تحویل Fragment راه‌اندازی شد (DRY_RUN=%s).", config.dry_run)

    if config.proxy_url:
        logger.info("اتصال به تلگرام از طریق پروکسی: %s", mask_proxy_url(config.proxy_url))
        session = AiohttpSession(proxy=config.proxy_url)
    else:
        logger.info("PROXY_URL تنظیم نشده است؛ اتصال مستقیم به سرورهای تلگرام برقرار می‌شود.")
        session = AiohttpSession()

    bot = Bot(
        token=config.bot_token,
        session=session,
        default=DefaultBotProperties(parse_mode=ParseMode.HTML),
    )

    dp = Dispatcher(storage=MemoryStorage())
    dp["db"] = db
    dp["config"] = config
    dp["fragment_service"] = fragment_service

    # میان‌افزار جوین اجباری کانال (فقط روی کاربران عادی و قابل خاموش/روشن از /admin)
    fj_middleware = ForceJoinMiddleware()
    dp.message.middleware(fj_middleware)
    dp.callback_query.middleware(fj_middleware)

    dp.include_router(admin.router)
    dp.include_router(admin_products.router)
    dp.include_router(admin_settings.router)
    dp.include_router(admin_extras.router)
    dp.include_router(_build_admin_fallback_router())
    dp.include_router(wallet.router)
    dp.include_router(order.router)
    dp.include_router(user.router)

    backup_task = asyncio.create_task(backup_scheduler_loop(bot, db, config))

    try:
        await bot.delete_webhook(drop_pending_updates=True)
        logger.info("ربات «%s» با موفقیت روشن شد و آماده پاسخگویی است!", config.shop_name)
        await dp.start_polling(bot, allowed_updates=dp.resolve_used_update_types())
    finally:
        logger.info("در حال خاموش کردن ایمن ربات...")
        backup_task.cancel()
        try:
            await backup_task
        except asyncio.CancelledError:
            pass
        await bot.session.close()
        await db.close()


if __name__ == "__main__":
    try:
        asyncio.run(main())
    except (KeyboardInterrupt, SystemExit):
        print("\nربات روباه مارکت توسط کاربر متوقف شد.")
    except ValueError as err:
        print(f"\n[خطای تنظیمات] {err}")
        sys.exit(1)
