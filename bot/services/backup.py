"""سرویس بکاپ خودکار و ایمن دیتابیس SQLite و ارسال به تلگرام مدیران."""

from __future__ import annotations

import asyncio
import logging
import sqlite3
import tempfile
from datetime import datetime
from pathlib import Path

from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from aiogram.types import FSInputFile

from config import Config
from database.db import Database
from utils.formatting import escape_html, format_toman, to_persian_digits

logger = logging.getLogger("roobah_market.backup")


def _create_sqlite_snapshot(source_db: Path, target_file: Path) -> None:
    """گرفتن نسخه پشتیبان سازگار از فایل SQLite با استفاده از API رسمی backup."""
    src_conn = sqlite3.connect(str(source_db))
    dst_conn = sqlite3.connect(str(target_file))
    try:
        src_conn.backup(dst_conn)
    finally:
        dst_conn.close()
        src_conn.close()


async def send_database_backup(bot: Bot, db: Database, config: Config, manual: bool = False) -> tuple[int, int]:
    """تهیه فایل بکاپ یکدست و ارسال آن به تمام شناسه‌های ADMIN_IDS."""
    if not config.admin_ids:
        logger.warning("هیچ ادمینی برای ارسال بکاپ ثبت نشده است.")
        return 0, 0

    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M")
    backup_filename = f"roobah_market_backup_{timestamp}.db"
    stats = await db.get_stats()
    trigger_label = "دستی" if manual else "خودکار روزانه"

    caption = (
        f"💾 <b>بکاپ {trigger_label} دیتابیس {escape_html(config.shop_name)}</b>\n"
        "━━━━━━━━━━━━━━━━\n"
        f"📅 زمان: <code>{timestamp.replace('_', ' ')}</code>\n"
        f"👥 کاربران: <b>{to_persian_digits(stats['users'])}</b> نفر\n"
        f"📦 سفارش‌ها: <b>{to_persian_digits(stats['orders'])}</b> مورد\n"
        f"💰 درآمد تکمیل‌شده: <b>{format_toman(stats['revenue_toman'])}</b>"
    )

    sent = 0
    failed = 0

    with tempfile.TemporaryDirectory() as tmp_dir:
        backup_path = Path(tmp_dir) / backup_filename
        try:
            await asyncio.to_thread(_create_sqlite_snapshot, config.db_path, backup_path)
        except Exception as exc:
            logger.exception("خطا در تهیه فایل بکاپ دیتابیس: %s", exc)
            return 0, len(config.admin_ids)

        for admin_id in config.admin_ids:
            try:
                await bot.send_document(
                    chat_id=admin_id,
                    document=FSInputFile(path=backup_path, filename=backup_filename),
                    caption=caption,
                )
                sent += 1
            except TelegramAPIError as exc:
                logger.warning("ارسال بکاپ به ادمین %s ناموفق بود: %s", admin_id, exc)
                failed += 1

    logger.info("Backup (%s) finished: sent=%s, failed=%s", trigger_label, sent, failed)
    return sent, failed


async def backup_scheduler_loop(bot: Bot, db: Database, config: Config) -> None:
    """حلقه پس‌زمینه برای ارسال خودکار بکاپ هر چند ساعت یک‌بار."""
    interval_hours = max(1, config.backup_interval_hours)
    interval_seconds = interval_hours * 3600
    logger.info("بکاپ خودکار دیتابیس هر %s ساعت فعال شد.", interval_hours)

    while True:
        try:
            await asyncio.sleep(interval_seconds)
            await send_database_backup(bot, db, config, manual=False)
        except asyncio.CancelledError:
            logger.info("زمان‌بند بکاپ خودکار متوقف شد.")
            break
        except Exception as exc:
            logger.exception("خطای غیرمنتظره در زمان‌بند بکاپ: %s", exc)
            await asyncio.sleep(60)
