"""مدیریت و بارگذاری تنظیمات ربات از فایل .env."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlparse

from dotenv import load_dotenv

logger = logging.getLogger(__name__)

BASE_DIR = Path(__file__).resolve().parent
ALLOWED_PROXY_SCHEMES = {"socks5", "socks5h", "socks4", "http", "https"}


@dataclass(frozen=True)
class Config:
    """تنظیمات ثابت و اعتبارسنجی‌شده برنامه."""

    bot_token: str
    admin_ids: frozenset[int]
    card_number: str
    card_holder_name: str
    proxy_url: str | None
    db_path: Path
    log_file: Path
    backup_interval_hours: int
    force_join_channel: str
    shop_name: str
    support_username: str
    fragment_api_url: str
    fragment_api_key: str
    dry_run: bool


def _parse_admin_ids(raw_value: str) -> frozenset[int]:
    admin_ids: set[int] = set()
    for part in raw_value.split(","):
        cleaned = part.strip()
        if not cleaned:
            continue
        if cleaned.isdigit():
            admin_ids.add(int(cleaned))
        else:
            logger.warning("شناسه ادمین نامعتبر نادیده گرفته شد: %s", cleaned)
    return frozenset(admin_ids)


def _parse_proxy_url(raw_value: str) -> str | None:
    cleaned = raw_value.strip()
    if not cleaned:
        return None

    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in ALLOWED_PROXY_SCHEMES or not parsed.hostname:
        raise ValueError(
            "مقدار PROXY_URL در فایل .env نامعتبر است. "
            "مثال صحیح: socks5://user:pass@host:port یا http://host:port"
        )
    return cleaned


def _parse_bool(raw_value: str, default: bool = True) -> bool:
    cleaned = raw_value.strip().lower()
    if not cleaned:
        return default
    if cleaned in {"1", "true", "yes", "on"}:
        return True
    if cleaned in {"0", "false", "no", "off"}:
        return False
    return default


def _parse_positive_int(raw_value: str, default: int) -> int:
    cleaned = raw_value.strip()
    if cleaned.isdigit() and int(cleaned) > 0:
        return int(cleaned)
    return default


def mask_proxy_url(proxy_url: str) -> str:
    parsed = urlparse(proxy_url)
    host = parsed.hostname or "unknown"
    port = f":{parsed.port}" if parsed.port else ""
    if parsed.username or parsed.password:
        return f"{parsed.scheme}://***:***@{host}{port}"
    return f"{parsed.scheme}://{host}{port}"


def load_config(env_path: Path | None = None) -> Config:
    load_dotenv(dotenv_path=env_path or (BASE_DIR / ".env"))

    bot_token = os.getenv("BOT_TOKEN", "").strip()
    if not bot_token or bot_token == "YOUR_BOT_TOKEN_HERE":
        raise ValueError(
            "توکن ربات (BOT_TOKEN) در فایل .env تنظیم نشده است. "
            "لطفاً فایل .env.example را به .env کپی کرده و توکن دریافتی از @BotFather را وارد کنید."
        )

    admin_ids = _parse_admin_ids(os.getenv("ADMIN_IDS", ""))
    if not admin_ids:
        logger.warning(
            "هیچ شناسه معتبری در ADMIN_IDS ثبت نشده است؛ دسترسی /admin و دریافت فیش‌ها غیرفعال خواهد بود."
        )

    card_number = os.getenv("CARD_NUMBER", "").strip()
    card_holder_name = os.getenv("CARD_HOLDER_NAME", "").strip()
    if not card_number or not card_holder_name:
        logger.warning(
            "اطلاعات کارت بانکی (CARD_NUMBER / CARD_HOLDER_NAME) کامل نیست؛ "
            "لطفاً پیش از فروش واقعی آن‌ها را در فایل .env وارد کنید."
        )

    proxy_url = _parse_proxy_url(os.getenv("PROXY_URL", ""))

    raw_db_path = os.getenv("DB_PATH", "database/roobah_market.db").strip() or "database/roobah_market.db"
    db_path = Path(raw_db_path)
    if not db_path.is_absolute():
        db_path = BASE_DIR / db_path

    raw_log_file = os.getenv("LOG_FILE", "bot.log").strip() or "bot.log"
    log_file = Path(raw_log_file)
    if not log_file.is_absolute():
        log_file = BASE_DIR / log_file

    backup_interval_hours = _parse_positive_int(os.getenv("BACKUP_INTERVAL_HOURS", "24"), default=24)
    force_join_channel = os.getenv("FORCE_JOIN_CHANNEL", "").strip()

    shop_name = os.getenv("SHOP_NAME", "روباه مارکت").strip() or "روباه مارکت"
    support_username = os.getenv("SUPPORT_USERNAME", "@roobah_support").strip() or "@roobah_support"

    fragment_api_url = os.getenv("FRAGMENT_API_URL", "").strip()
    fragment_api_key = os.getenv("FRAGMENT_API_KEY", "").strip()
    dry_run = _parse_bool(os.getenv("DRY_RUN", "True"), default=True)

    return Config(
        bot_token=bot_token,
        admin_ids=admin_ids,
        card_number=card_number or "ثبت نشده (CARD_NUMBER)",
        card_holder_name=card_holder_name or "ثبت نشده (CARD_HOLDER_NAME)",
        proxy_url=proxy_url,
        db_path=db_path,
        log_file=log_file,
        backup_interval_hours=backup_interval_hours,
        force_join_channel=force_join_channel,
        shop_name=shop_name,
        support_username=support_username,
        fragment_api_url=fragment_api_url,
        fragment_api_key=fragment_api_key,
        dry_run=dry_run,
    )
