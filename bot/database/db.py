"""مخزن داده ناهمزمان (Async Repository) روی SQLite با aiosqlite — فاز ۱ تا ۵."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import aiosqlite

from utils.buttons import dump_buttons_to_json, load_buttons_from_json

from .models import (
    Category,
    DeliveryMode,
    DiscountCode,
    Order,
    OrderStatus,
    Product,
    ProductType,
    TopUpRequest,
    TopUpStatus,
    User,
)

logger = logging.getLogger("roobah_market.db")

DEFAULT_SETTINGS: dict[str, str] = {
    "usd_rate_toman": "90000",
    "ton_rate_toman": "480000",
    "profit_margin_percent": "10",
    "force_join_enabled": "0",
    "force_join_channel": "",
    "force_join_link": "",
    "referral_enabled": "1",
    "referral_reward_toman": "20000",
    "buttons_config": "",
}

SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    user_id     INTEGER PRIMARY KEY,
    username    TEXT,
    full_name   TEXT    NOT NULL,
    balance     INTEGER NOT NULL DEFAULT 0,
    referred_by INTEGER,
    joined_at   TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now'))
);

CREATE TABLE IF NOT EXISTS settings (
    key         TEXT PRIMARY KEY,
    value       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS categories (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    name        TEXT    NOT NULL,
    is_active   INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS products (
    id             INTEGER PRIMARY KEY AUTOINCREMENT,
    category_id    INTEGER NOT NULL,
    name           TEXT    NOT NULL,
    description    TEXT    NOT NULL,
    price_toman    INTEGER NOT NULL CHECK (price_toman >= 0),
    product_type   TEXT    NOT NULL CHECK (
                       product_type IN ('telegram_stars', 'telegram_premium', 'subscription', 'account')
                   ),
    requires_input TEXT    NOT NULL DEFAULT 'none',
    is_active      INTEGER NOT NULL DEFAULT 1,
    base_price_usd REAL,
    base_price_ton REAL,
    delivery_mode  TEXT    NOT NULL DEFAULT 'manual',
    delivery_value INTEGER,
    FOREIGN KEY (category_id) REFERENCES categories(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS discount_codes (
    code             TEXT    PRIMARY KEY,
    discount_percent INTEGER NOT NULL CHECK (discount_percent BETWEEN 1 AND 99),
    max_uses         INTEGER NOT NULL DEFAULT 0 CHECK (max_uses >= 0),
    used_count       INTEGER NOT NULL DEFAULT 0 CHECK (used_count >= 0),
    is_active        INTEGER NOT NULL DEFAULT 1
);

CREATE TABLE IF NOT EXISTS orders (
    id                    INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id               INTEGER NOT NULL,
    product_id            INTEGER NOT NULL,
    target_info           TEXT    NOT NULL,
    amount_toman          INTEGER NOT NULL CHECK (amount_toman >= 0),
    status                TEXT    NOT NULL DEFAULT 'pending_payment' CHECK (
                              status IN ('pending_payment', 'waiting_approval', 'completed', 'rejected')
                          ),
    receipt_file_id       TEXT,
    admin_note            TEXT,
    discount_code         TEXT,
    discount_amount_toman INTEGER NOT NULL DEFAULT 0,
    delivery_ref          TEXT,
    created_at            TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
    updated_at            TEXT,
    FOREIGN KEY (user_id)    REFERENCES users(user_id)  ON DELETE CASCADE,
    FOREIGN KEY (product_id) REFERENCES products(id)    ON DELETE RESTRICT
);

CREATE TABLE IF NOT EXISTS product_stock (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    product_id  INTEGER NOT NULL,
    content     TEXT    NOT NULL,
    is_sold     INTEGER NOT NULL DEFAULT 0,
    order_id    INTEGER,
    added_at    TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
    FOREIGN KEY (product_id) REFERENCES products(id) ON DELETE CASCADE,
    FOREIGN KEY (order_id)   REFERENCES orders(id)   ON DELETE SET NULL
);

CREATE TABLE IF NOT EXISTS topup_requests (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    user_id         INTEGER NOT NULL,
    amount_toman    INTEGER NOT NULL CHECK (amount_toman > 0),
    receipt_file_id TEXT,
    status          TEXT    NOT NULL DEFAULT 'pending' CHECK (
                        status IN ('pending', 'approved', 'rejected')
                    ),
    admin_note      TEXT,
    created_at      TEXT    NOT NULL DEFAULT (strftime('%Y-%m-%d %H:%M:%S', 'now')),
    updated_at      TEXT,
    FOREIGN KEY (user_id) REFERENCES users(user_id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_products_category_id ON products(category_id);
CREATE INDEX IF NOT EXISTS idx_orders_user_id ON orders(user_id);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
CREATE INDEX IF NOT EXISTS idx_stock_product_available ON product_stock(product_id, is_sold);
CREATE INDEX IF NOT EXISTS idx_topup_user_id ON topup_requests(user_id);
"""

USER_MIGRATION_COLUMNS: tuple[tuple[str, str], ...] = (
    ("referred_by", "INTEGER"),
)

PRODUCT_MIGRATION_COLUMNS: tuple[tuple[str, str], ...] = (
    ("base_price_usd", "REAL"),
    ("base_price_ton", "REAL"),
    ("delivery_mode", "TEXT NOT NULL DEFAULT 'manual'"),
    ("delivery_value", "INTEGER"),
)

ORDER_MIGRATION_COLUMNS: tuple[tuple[str, str], ...] = (
    ("receipt_file_id", "TEXT"),
    ("admin_note", "TEXT"),
    ("updated_at", "TEXT"),
    ("discount_code", "TEXT"),
    ("discount_amount_toman", "INTEGER NOT NULL DEFAULT 0"),
    ("delivery_ref", "TEXT"),
)

_PRODUCT_SELECT_COLUMNS = (
    "id, category_id, name, description, price_toman, product_type, requires_input, "
    "is_active, base_price_usd, base_price_ton, delivery_mode, delivery_value"
)

_ORDER_SELECT_COLUMNS = (
    "id, user_id, product_id, target_info, amount_toman, status, "
    "receipt_file_id, admin_note, created_at, updated_at, "
    "discount_code, discount_amount_toman, delivery_ref"
)

SEED_DATA: list[dict[str, Any]] = [
    {
        "category": "تلگرام پرمیوم و استارز",
        "products": [
            {
                "name": "تلگرام پرمیوم ۳ ماهه",
                "description": (
                    "فعالسازی قانونی اشتراک تلگرام پرمیوم به صورت گیفت رسمی روی حساب شخصی شما.\n"
                    "• بدون نیاز به رمز عبور یا ورود به اکانت\n"
                    "• تحویل خودکار پس از تأیید پرداخت"
                ),
                "price_toman": 850_000,
                "product_type": ProductType.TELEGRAM_PREMIUM.value,
                "requires_input": "username",
                "base_price_usd": None,
                "base_price_ton": 1.6,
                "delivery_mode": DeliveryMode.API_FRAGMENT.value,
                "delivery_value": 3,
            },
            {
                "name": "تلگرام پرمیوم ۶ ماهه",
                "description": (
                    "اشتراک شش‌ماهه رسمی تلگرام پرمیوم با قابلیت‌های کامل، سرعت دانلود بالا و استوری نامحدود.\n"
                    "• فعالسازی مستقیم با آیدی تلگرام شما\n"
                    "• پشتیبانی تا پایان مدت اشتراک"
                ),
                "price_toman": 1_290_000,
                "product_type": ProductType.TELEGRAM_PREMIUM.value,
                "requires_input": "username",
                "base_price_usd": None,
                "base_price_ton": 2.45,
                "delivery_mode": DeliveryMode.API_FRAGMENT.value,
                "delivery_value": 6,
            },
            {
                "name": "بسته ۱۰۰ استارز تلگرام",
                "description": (
                    "ارسال آنی ۱۰۰ استارز رسمی تلگرام برای خرید از ربات‌ها، مینی‌اپ‌ها و حمایت از کانال‌ها.\n"
                    "• فقط با وارد کردن آیدی تلگرام گیرنده"
                ),
                "price_toman": 180_000,
                "product_type": ProductType.TELEGRAM_STARS.value,
                "requires_input": "username",
                "base_price_usd": None,
                "base_price_ton": 0.34,
                "delivery_mode": DeliveryMode.API_FRAGMENT.value,
                "delivery_value": 100,
            },
            {
                "name": "بسته ۵۰۰ استارز تلگرام",
                "description": (
                    "بسته اقتصادی ۵۰۰ استارز تلگرام با قیمت مناسب‌تر نسبت به خرید خرد.\n"
                    "• واریز مستقیم و امن به اکانت تلگرام شما"
                ),
                "price_toman": 820_000,
                "product_type": ProductType.TELEGRAM_STARS.value,
                "requires_input": "username",
                "base_price_usd": None,
                "base_price_ton": 1.55,
                "delivery_mode": DeliveryMode.API_FRAGMENT.value,
                "delivery_value": 500,
            },
        ],
    },
    {
        "category": "هوش مصنوعی",
        "products": [
            {
                "name": "ChatGPT Plus یک‌ماهه",
                "description": (
                    "فعالسازی اشتراک اختصاصی ChatGPT Plus روی ایمیل شخصی خودتان.\n"
                    "• دسترسی به مدل‌های پیشرفته، ساخت تصویر و تحلیل فایل\n"
                    "• تضمین سلامت اشتراک در طول دوره"
                ),
                "price_toman": 1_980_000,
                "product_type": ProductType.SUBSCRIPTION.value,
                "requires_input": "email",
                "base_price_usd": 20.0,
                "base_price_ton": None,
                "delivery_mode": DeliveryMode.MANUAL.value,
                "delivery_value": None,
            },
            {
                "name": "اکانت آماده Claude Pro یک‌ماهه",
                "description": (
                    "اکانت اختصاصی و آماده با اشتراک فعال یک‌ماهه Claude Pro برای نوشتن، برنامه‌نویسی و تحلیل.\n"
                    "• تحویل آنی اطلاعات ورود از انبار خودکار پس از تأیید پرداخت"
                ),
                "price_toman": 1_980_000,
                "product_type": ProductType.ACCOUNT.value,
                "requires_input": "none",
                "base_price_usd": 20.0,
                "base_price_ton": None,
                "delivery_mode": DeliveryMode.AUTO_STOCK.value,
                "delivery_value": None,
            },
        ],
    },
    {
        "category": "اشتراک‌های دیجیتال",
        "products": [
            {
                "name": "اسپاتیفای پرمیوم یک‌ماهه (فردی)",
                "description": (
                    "گوش دادن بدون تبلیغ و با کیفیت بالا به موسیقی‌ها و پادکست‌ها، حتی در حالت آفلاین.\n"
                    "• فعالسازی روی ایمیل حساب اسپاتیفای شما"
                ),
                "price_toman": 297_000,
                "product_type": ProductType.SUBSCRIPTION.value,
                "requires_input": "email",
                "base_price_usd": 3.0,
                "base_price_ton": None,
                "delivery_mode": DeliveryMode.MANUAL.value,
                "delivery_value": None,
            },
            {
                "name": "یوتیوب پرمیوم یک‌ماهه",
                "description": (
                    "تماشای بدون تبلیغ ویدیوها، پخش در پس‌زمینه و دسترسی به YouTube Music.\n"
                    "• فعالسازی آسان از طریق دعوت‌نامه روی ایمیل شما"
                ),
                "price_toman": 198_000,
                "product_type": ProductType.SUBSCRIPTION.value,
                "requires_input": "email",
                "base_price_usd": 2.0,
                "base_price_ton": None,
                "delivery_mode": DeliveryMode.MANUAL.value,
                "delivery_value": None,
            },
        ],
    },
]


def round_to_thousand(amount: float) -> int:
    if amount <= 0:
        return 0
    return max(1000, int(round(amount / 1000.0) * 1000))


class Database:
    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self._conn: aiosqlite.Connection | None = None

    @property
    def conn(self) -> aiosqlite.Connection:
        if self._conn is None:
            raise RuntimeError("دیتابیس هنوز راه‌اندازی نشده است. ابتدا متد init() را فراخوانی کنید.")
        return self._conn

    async def init(self, env_force_join_channel: str = "") -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = await aiosqlite.connect(self.db_path, isolation_level=None)
        self._conn.row_factory = aiosqlite.Row

        await self._conn.execute("PRAGMA foreign_keys = ON;")
        await self._conn.execute("PRAGMA journal_mode = WAL;")
        await self._conn.executescript(SCHEMA_SQL)

        await self._migrate_table_columns("users", USER_MIGRATION_COLUMNS)
        await self._migrate_table_columns("products", PRODUCT_MIGRATION_COLUMNS)
        await self._migrate_table_columns("orders", ORDER_MIGRATION_COLUMNS)
        await self._ensure_default_settings(env_force_join_channel)
        await self.sync_buttons_to_memory()
        await self.seed_if_empty()
        logger.info("دیتابیس روباه مارکت آماده شد: %s", self.db_path)

    async def _migrate_table_columns(
        self,
        table_name: str,
        columns: tuple[tuple[str, str], ...],
    ) -> None:
        async with self.conn.execute(f"PRAGMA table_info({table_name})") as cursor:
            rows = await cursor.fetchall()
            existing = {row["name"] for row in rows}

        for col_name, col_def in columns:
            if col_name not in existing:
                await self.conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {col_def}")
                logger.info("مهاجرت دیتابیس: ستون %s به جدول %s اضافه شد.", col_name, table_name)

    async def _ensure_default_settings(self, env_force_join_channel: str = "") -> None:
        for key, value in DEFAULT_SETTINGS.items():
            await self.conn.execute(
                "INSERT OR IGNORE INTO settings (key, value) VALUES (?, ?)",
                (key, value),
            )
        if env_force_join_channel:
            current_ch = await self.get_setting("force_join_channel", "")
            if not current_ch:
                await self.set_setting("force_join_channel", env_force_join_channel)
                await self.set_setting("force_join_enabled", "1")
                if env_force_join_channel.startswith("@"):
                    await self.set_setting(
                        "force_join_link",
                        f"https://t.me/{env_force_join_channel.lstrip('@')}",
                    )

    async def sync_buttons_to_memory(self) -> None:
        raw_json = await self.get_setting("buttons_config", "")
        load_buttons_from_json(raw_json)

    async def save_buttons_config(self) -> None:
        await self.set_setting("buttons_config", dump_buttons_to_json())

    async def close(self) -> None:
        if self._conn is not None:
            await self._conn.close()
            self._conn = None
            logger.info("اتصال دیتابیس با موفقیت بسته شد.")

    async def seed_if_empty(self) -> None:
        async with self.conn.execute("SELECT COUNT(*) AS cnt FROM categories") as cursor:
            row = await cursor.fetchone()
            if row and row["cnt"] > 0:
                return

        rates = await self.get_currency_settings()
        for block in SEED_DATA:
            cursor = await self.conn.execute(
                "INSERT INTO categories (name, is_active) VALUES (?, 1)",
                (block["category"],),
            )
            category_id = cursor.lastrowid
            for item in block["products"]:
                calculated_price = self.calculate_price_toman(
                    fixed_toman=item["price_toman"],
                    base_usd=item["base_price_usd"],
                    base_ton=item["base_price_ton"],
                    usd_rate=rates["usd_rate_toman"],
                    ton_rate=rates["ton_rate_toman"],
                    profit_margin_percent=rates["profit_margin_percent"],
                )
                await self.conn.execute(
                    """
                    INSERT INTO products (
                        category_id, name, description, price_toman, product_type,
                        requires_input, is_active, base_price_usd, base_price_ton,
                        delivery_mode, delivery_value
                    )
                    VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?)
                    """,
                    (
                        category_id,
                        item["name"],
                        item["description"],
                        calculated_price,
                        item["product_type"],
                        item["requires_input"],
                        item["base_price_usd"],
                        item["base_price_ton"],
                        item["delivery_mode"],
                        item["delivery_value"],
                    ),
                )

        logger.info("دسته‌بندی‌ها و محصولات نمونه اولیه در دیتابیس درج شدند.")

    # ---------- تنظیمات عمومی، ارز، جوین اجباری و دعوت ----------

    @staticmethod
    def calculate_price_toman(
        fixed_toman: int,
        base_usd: float | None,
        base_ton: float | None,
        usd_rate: float,
        ton_rate: float,
        profit_margin_percent: float,
    ) -> int:
        multiplier = 1.0 + (profit_margin_percent / 100.0)
        if base_usd is not None and base_usd > 0:
            return round_to_thousand(base_usd * usd_rate * multiplier)
        if base_ton is not None and base_ton > 0:
            return round_to_thousand(base_ton * ton_rate * multiplier)
        return int(fixed_toman)

    async def get_setting(self, key: str, default: str = "") -> str:
        async with self.conn.execute("SELECT value FROM settings WHERE key = ?", (key,)) as cursor:
            row = await cursor.fetchone()
            return str(row["value"]) if row else default

    async def set_setting(self, key: str, value: str) -> None:
        await self.conn.execute(
            """
            INSERT INTO settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (key, str(value)),
        )

    async def get_currency_settings(self) -> dict[str, float]:
        return {
            "usd_rate_toman": float(await self.get_setting("usd_rate_toman", "90000")),
            "ton_rate_toman": float(await self.get_setting("ton_rate_toman", "480000")),
            "profit_margin_percent": float(await self.get_setting("profit_margin_percent", "10")),
        }

    async def get_force_join_settings(self) -> dict[str, Any]:
        enabled = (await self.get_setting("force_join_enabled", "0")) == "1"
        channel = (await self.get_setting("force_join_channel", "")).strip()
        link = (await self.get_setting("force_join_link", "")).strip()
        if not link and channel.startswith("@"):
            link = f"https://t.me/{channel.lstrip('@')}"
        return {"enabled": enabled and bool(channel), "channel": channel, "link": link}

    async def get_referral_settings(self) -> dict[str, Any]:
        enabled = (await self.get_setting("referral_enabled", "1")) == "1"
        raw_reward = await self.get_setting("referral_reward_toman", "20000")
        reward = int(raw_reward) if raw_reward.isdigit() else 20000
        return {"enabled": enabled, "reward_toman": reward}

    async def update_currency_setting_and_recalculate(self, key: str, value: float) -> int:
        await self.set_setting(key, str(value))
        return await self.recalculate_all_linked_prices()

    async def recalculate_all_linked_prices(self) -> int:
        rates = await self.get_currency_settings()
        async with self.conn.execute(
            """
            SELECT id, price_toman, base_price_usd, base_price_ton
            FROM products
            WHERE base_price_usd IS NOT NULL OR base_price_ton IS NOT NULL
            """
        ) as cursor:
            rows = await cursor.fetchall()

        updated_count = 0
        await self.conn.execute("BEGIN IMMEDIATE")
        try:
            for row in rows:
                new_price = self.calculate_price_toman(
                    fixed_toman=row["price_toman"],
                    base_usd=row["base_price_usd"],
                    base_ton=row["base_price_ton"],
                    usd_rate=rates["usd_rate_toman"],
                    ton_rate=rates["ton_rate_toman"],
                    profit_margin_percent=rates["profit_margin_percent"],
                )
                await self.conn.execute(
                    "UPDATE products SET price_toman = ? WHERE id = ?",
                    (new_price, row["id"]),
                )
                updated_count += 1
            await self.conn.execute("COMMIT")
        except Exception:
            await self.conn.execute("ROLLBACK")
            raise

        logger.info("قیمت %s محصول ارزی با نرخ جدید بروزرسانی شد.", updated_count)
        return updated_count

    # ---------- عملیات کاربران و سیستم دعوت دوستان ----------

    @staticmethod
    def _row_to_user(row: aiosqlite.Row) -> User:
        return User(
            user_id=row["user_id"],
            username=row["username"],
            full_name=row["full_name"],
            balance=row["balance"],
            joined_at=row["joined_at"],
            referred_by=row["referred_by"],
        )

    async def upsert_user(self, user_id: int, username: str | None, full_name: str) -> User:
        await self.conn.execute(
            """
            INSERT INTO users (user_id, username, full_name)
            VALUES (?, ?, ?)
            ON CONFLICT(user_id) DO UPDATE SET
                username  = excluded.username,
                full_name = excluded.full_name
            """,
            (user_id, username, full_name),
        )
        user = await self.get_user(user_id)
        if user is None:
            raise RuntimeError(f"خطا در بازیابی اطلاعات کاربر با شناسه {user_id}")
        return user

    async def register_user_with_referral(
        self,
        user_id: int,
        username: str | None,
        full_name: str,
        referrer_id: int | None = None,
    ) -> tuple[User, bool, int]:
        """ثبت‌نام کاربر با بررسی اتمیک دعوت دوستان.

        خروجی: (user, is_new, awarded_toman_to_referrer)
        """
        ref_settings = await self.get_referral_settings()
        await self.conn.execute("BEGIN IMMEDIATE")
        try:
            async with self.conn.execute("SELECT user_id FROM users WHERE user_id = ?", (user_id,)) as cursor:
                exists = await cursor.fetchone() is not None

            valid_referrer: int | None = None
            awarded = 0

            if not exists and referrer_id and referrer_id != user_id:
                async with self.conn.execute("SELECT user_id FROM users WHERE user_id = ?", (referrer_id,)) as cursor:
                    if await cursor.fetchone() is not None:
                        valid_referrer = referrer_id

            if not exists:
                await self.conn.execute(
                    "INSERT INTO users (user_id, username, full_name, referred_by) VALUES (?, ?, ?, ?)",
                    (user_id, username, full_name, valid_referrer),
                )
                if valid_referrer and ref_settings["enabled"] and ref_settings["reward_toman"] > 0:
                    awarded = int(ref_settings["reward_toman"])
                    await self.conn.execute(
                        "UPDATE users SET balance = balance + ? WHERE user_id = ?",
                        (awarded, valid_referrer),
                    )
            else:
                await self.conn.execute(
                    "UPDATE users SET username = ?, full_name = ? WHERE user_id = ?",
                    (username, full_name, user_id),
                )

            await self.conn.execute("COMMIT")
        except Exception:
            await self.conn.execute("ROLLBACK")
            raise

        user = await self.get_user(user_id)
        if user is None:
            raise RuntimeError(f"خطا در بازیابی کاربر {user_id}")
        return user, (not exists), awarded

    async def get_user(self, user_id: int) -> User | None:
        async with self.conn.execute(
            "SELECT user_id, username, full_name, balance, referred_by, joined_at FROM users WHERE user_id = ?",
            (user_id,),
        ) as cursor:
            row = await cursor.fetchone()
            return self._row_to_user(row) if row else None

    async def get_referral_count(self, user_id: int) -> int:
        async with self.conn.execute(
            "SELECT COUNT(*) AS cnt FROM users WHERE referred_by = ?",
            (user_id,),
        ) as cursor:
            row = await cursor.fetchone()
            return int(row["cnt"]) if row else 0

    async def get_all_user_ids(self) -> list[int]:
        async with self.conn.execute("SELECT user_id FROM users ORDER BY joined_at ASC") as cursor:
            rows = await cursor.fetchall()
            return [int(r["user_id"]) for r in rows]

    # ---------- عملیات شارژ کیف پول ----------

    @staticmethod
    def _row_to_topup(row: aiosqlite.Row) -> TopUpRequest:
        return TopUpRequest(
            id=int(row["id"]),
            user_id=int(row["user_id"]),
            amount_toman=int(row["amount_toman"]),
            receipt_file_id=row["receipt_file_id"],
            status=TopUpStatus(row["status"]),
            admin_note=row["admin_note"],
            created_at=row["created_at"],
            updated_at=row["updated_at"],
        )

    async def create_topup_request(
        self,
        user_id: int,
        amount_toman: int,
        receipt_file_id: str,
    ) -> TopUpRequest:
        cursor = await self.conn.execute(
            """
            INSERT INTO topup_requests (user_id, amount_toman, receipt_file_id, status)
            VALUES (?, ?, ?, ?)
            """,
            (user_id, int(amount_toman), receipt_file_id, TopUpStatus.PENDING.value),
        )
        req = await self.get_topup_request(int(cursor.lastrowid))
        if req is None:
            raise RuntimeError("خطا در ثبت درخواست شارژ کیف پول.")
        return req

    async def get_topup_request(self, request_id: int) -> TopUpRequest | None:
        async with self.conn.execute(
            """
            SELECT id, user_id, amount_toman, receipt_file_id, status, admin_note, created_at, updated_at
            FROM topup_requests WHERE id = ?
            """,
            (request_id,),
        ) as cursor:
            row = await cursor.fetchone()
            return self._row_to_topup(row) if row else None

    async def approve_topup_request(self, request_id: int, admin_name: str) -> tuple[bool, TopUpRequest | None, int]:
        """تأیید اتمیک شارژ کیف پول و افزایش موجودی مشتری."""
        await self.conn.execute("BEGIN IMMEDIATE")
        try:
            async with self.conn.execute(
                "SELECT id, user_id, amount_toman, status FROM topup_requests WHERE id = ?",
                (request_id,),
            ) as cursor:
                row = await cursor.fetchone()
            if row is None or row["status"] != TopUpStatus.PENDING.value:
                await self.conn.execute("ROLLBACK")
                return False, None, 0

            user_id = int(row["user_id"])
            amount = int(row["amount_toman"])

            await self.conn.execute(
                """
                UPDATE topup_requests
                SET status = ?, admin_note = ?, updated_at = strftime('%Y-%m-%d %H:%M:%S', 'now')
                WHERE id = ? AND status = ?
                """,
                (TopUpStatus.APPROVED.value, f"تأیید شده توسط {admin_name}", request_id, TopUpStatus.PENDING.value),
            )
            await self.conn.execute(
                "UPDATE users SET balance = balance + ? WHERE user_id = ?",
                (amount, user_id),
            )
            async with self.conn.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,)) as cursor:
                bal_row = await cursor.fetchone()
                new_balance = int(bal_row["balance"]) if bal_row else 0

            await self.conn.execute("COMMIT")
        except Exception:
            await self.conn.execute("ROLLBACK")
            raise

        logger.info("TopUp #%s approved: +%s Toman for user %s", request_id, amount, user_id)
        return True, await self.get_topup_request(request_id), new_balance

    async def reject_topup_request(self, request_id: int, reason: str) -> tuple[bool, TopUpRequest | None]:
        await self.conn.execute("BEGIN IMMEDIATE")
        try:
            cursor = await self.conn.execute(
                """
                UPDATE topup_requests
                SET status = ?, admin_note = ?, updated_at = strftime('%Y-%m-%d %H:%M:%S', 'now')
                WHERE id = ? AND status = ?
                """,
                (TopUpStatus.REJECTED.value, reason, request_id, TopUpStatus.PENDING.value),
            )
            await self.conn.execute("COMMIT")
            if cursor.rowcount == 0:
                return False, None
        except Exception:
            await self.conn.execute("ROLLBACK")
            raise
        return True, await self.get_topup_request(request_id)

    async def get_pending_topup_requests(self, limit: int = 20) -> list[tuple[TopUpRequest, str]]:
        """دریافت لیست درخواست‌های شارژ در انتظار تأیید همراه با نام کاربر."""
        async with self.conn.execute(
            """
            SELECT t.id, t.user_id, t.amount_toman, t.receipt_file_id, t.status,
                   t.admin_note, t.created_at, t.updated_at, u.full_name
            FROM topup_requests t
            JOIN users u ON u.user_id = t.user_id
            WHERE t.status = ?
            ORDER BY t.id ASC
            LIMIT ?
            """,
            (TopUpStatus.PENDING.value, limit),
        ) as cursor:
            rows = await cursor.fetchall()
            return [(self._row_to_topup(r), str(r["full_name"])) for r in rows]

    # ---------- عملیات دسته‌بندی‌ها ----------

    @staticmethod
    def _row_to_category(row: aiosqlite.Row) -> Category:
        return Category(
            id=row["id"],
            name=row["name"],
            is_active=bool(row["is_active"]),
        )

    async def get_active_categories(self) -> list[Category]:
        async with self.conn.execute(
            "SELECT id, name, is_active FROM categories WHERE is_active = 1 ORDER BY id ASC"
        ) as cursor:
            rows = await cursor.fetchall()
            return [self._row_to_category(r) for r in rows]

    async def get_all_categories(self) -> list[Category]:
        async with self.conn.execute(
            "SELECT id, name, is_active FROM categories ORDER BY id ASC"
        ) as cursor:
            rows = await cursor.fetchall()
            return [self._row_to_category(r) for r in rows]

    async def get_category(self, category_id: int) -> Category | None:
        async with self.conn.execute(
            "SELECT id, name, is_active FROM categories WHERE id = ?",
            (category_id,),
        ) as cursor:
            row = await cursor.fetchone()
            return self._row_to_category(row) if row else None

    async def create_category(self, name: str) -> Category:
        cursor = await self.conn.execute(
            "INSERT INTO categories (name, is_active) VALUES (?, 1)",
            (name.strip(),),
        )
        cat = await self.get_category(int(cursor.lastrowid))
        if cat is None:
            raise RuntimeError("خطا در ساخت دسته‌بندی جدید.")
        return cat

    async def toggle_category_active(self, category_id: int) -> Category | None:
        await self.conn.execute(
            "UPDATE categories SET is_active = CASE WHEN is_active = 1 THEN 0 ELSE 1 END WHERE id = ?",
            (category_id,),
        )
        return await self.get_category(category_id)

    async def delete_category(self, category_id: int) -> tuple[bool, str]:
        try:
            cursor = await self.conn.execute("DELETE FROM categories WHERE id = ?", (category_id,))
            if cursor.rowcount == 0:
                return False, "دسته‌بندی پیدا نشد."
            return True, "دسته‌بندی با موفقیت حذف شد."
        except aiosqlite.IntegrityError:
            return False, "به دلیل وجود سفارش‌های ثبت‌شده برای محصولات این دسته، امکان حذف آن نیست؛ می‌توانید آن را غیرفعال کنید."

    # ---------- عملیات محصولات ----------

    @staticmethod
    def _row_to_product(row: aiosqlite.Row) -> Product:
        raw_mode = row["delivery_mode"] or DeliveryMode.MANUAL.value
        try:
            mode = DeliveryMode(raw_mode)
        except ValueError:
            mode = DeliveryMode.MANUAL
        return Product(
            id=row["id"],
            category_id=row["category_id"],
            name=row["name"],
            description=row["description"],
            price_toman=row["price_toman"],
            product_type=ProductType(row["product_type"]),
            requires_input=row["requires_input"],
            is_active=bool(row["is_active"]),
            base_price_usd=row["base_price_usd"],
            base_price_ton=row["base_price_ton"],
            delivery_mode=mode,
            delivery_value=row["delivery_value"],
        )

    async def get_products_by_category(self, category_id: int, include_inactive: bool = False) -> list[Product]:
        where_clause = "WHERE category_id = ?" if include_inactive else "WHERE category_id = ? AND is_active = 1"
        async with self.conn.execute(
            f"SELECT {_PRODUCT_SELECT_COLUMNS} FROM products {where_clause} ORDER BY price_toman ASC, id ASC",
            (category_id,),
        ) as cursor:
            rows = await cursor.fetchall()
            return [self._row_to_product(r) for r in rows]

    async def get_all_products(self, delivery_mode: DeliveryMode | None = None) -> list[Product]:
        if delivery_mode is not None:
            sql = f"SELECT {_PRODUCT_SELECT_COLUMNS} FROM products WHERE delivery_mode = ? ORDER BY category_id ASC, id ASC"
            params: tuple[Any, ...] = (delivery_mode.value,)
        else:
            sql = f"SELECT {_PRODUCT_SELECT_COLUMNS} FROM products ORDER BY category_id ASC, id ASC"
            params = ()
        async with self.conn.execute(sql, params) as cursor:
            rows = await cursor.fetchall()
            return [self._row_to_product(r) for r in rows]

    async def get_product(self, product_id: int) -> Product | None:
        async with self.conn.execute(
            f"SELECT {_PRODUCT_SELECT_COLUMNS} FROM products WHERE id = ?",
            (product_id,),
        ) as cursor:
            row = await cursor.fetchone()
            return self._row_to_product(row) if row else None

    async def create_product(
        self,
        category_id: int,
        name: str,
        description: str,
        price_toman: int,
        product_type: ProductType,
        requires_input: str,
        base_price_usd: float | None = None,
        base_price_ton: float | None = None,
        delivery_mode: DeliveryMode = DeliveryMode.MANUAL,
        delivery_value: int | None = None,
    ) -> Product:
        rates = await self.get_currency_settings()
        final_price = self.calculate_price_toman(
            fixed_toman=price_toman,
            base_usd=base_price_usd,
            base_ton=base_price_ton,
            usd_rate=rates["usd_rate_toman"],
            ton_rate=rates["ton_rate_toman"],
            profit_margin_percent=rates["profit_margin_percent"],
        )
        cursor = await self.conn.execute(
            """
            INSERT INTO products (
                category_id, name, description, price_toman, product_type,
                requires_input, is_active, base_price_usd, base_price_ton,
                delivery_mode, delivery_value
            )
            VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?, ?, ?)
            """,
            (
                category_id,
                name.strip(),
                description.strip(),
                final_price,
                product_type.value,
                requires_input,
                base_price_usd,
                base_price_ton,
                delivery_mode.value,
                delivery_value,
            ),
        )
        product = await self.get_product(int(cursor.lastrowid))
        if product is None:
            raise RuntimeError("خطا در ثبت محصول جدید.")
        return product

    async def update_product_field(self, product_id: int, field: str, value: Any) -> Product | None:
        allowed = {"name", "description", "price_toman", "base_price_usd", "base_price_ton", "delivery_mode", "delivery_value"}
        if field not in allowed:
            raise ValueError(f"فیلد غیرمجاز برای ویرایش محصول: {field}")
        await self.conn.execute(f"UPDATE products SET {field} = ? WHERE id = ?", (value, product_id))
        return await self.get_product(product_id)

    async def set_product_pricing(self, product_id: int, pricing_mode: str, value: float) -> Product | None:
        rates = await self.get_currency_settings()
        if pricing_mode == "usd":
            base_usd, base_ton, fixed = value, None, 0
        elif pricing_mode == "ton":
            base_usd, base_ton, fixed = None, value, 0
        else:
            base_usd, base_ton, fixed = None, None, int(value)

        final_price = self.calculate_price_toman(
            fixed_toman=fixed,
            base_usd=base_usd,
            base_ton=base_ton,
            usd_rate=rates["usd_rate_toman"],
            ton_rate=rates["ton_rate_toman"],
            profit_margin_percent=rates["profit_margin_percent"],
        )
        await self.conn.execute(
            "UPDATE products SET price_toman = ?, base_price_usd = ?, base_price_ton = ? WHERE id = ?",
            (final_price, base_usd, base_ton, product_id),
        )
        return await self.get_product(product_id)

    async def toggle_product_active(self, product_id: int) -> Product | None:
        await self.conn.execute(
            "UPDATE products SET is_active = CASE WHEN is_active = 1 THEN 0 ELSE 1 END WHERE id = ?",
            (product_id,),
        )
        return await self.get_product(product_id)

    async def delete_product(self, product_id: int) -> tuple[bool, str]:
        try:
            cursor = await self.conn.execute("DELETE FROM products WHERE id = ?", (product_id,))
            if cursor.rowcount == 0:
                return False, "محصول پیدا نشد."
            return True, "محصول با موفقیت حذف شد."
        except aiosqlite.IntegrityError:
            return False, "این محصول سابقه سفارش دارد و قابل حذف نیست؛ می‌توانید آن را غیرفعال کنید."

    # ---------- عملیات کدهای تخفیف ----------

    @staticmethod
    def _row_to_discount(row: aiosqlite.Row) -> DiscountCode:
        return DiscountCode(
            code=row["code"],
            discount_percent=int(row["discount_percent"]),
            max_uses=int(row["max_uses"]),
            used_count=int(row["used_count"]),
            is_active=bool(row["is_active"]),
        )

    async def create_discount_code(self, code: str, discount_percent: int, max_uses: int) -> DiscountCode:
        clean_code = code.strip().upper()
        await self.conn.execute(
            "INSERT INTO discount_codes (code, discount_percent, max_uses, used_count, is_active) VALUES (?, ?, ?, 0, 1)",
            (clean_code, int(discount_percent), int(max_uses)),
        )
        discount = await self.get_discount_code(clean_code)
        if discount is None:
            raise RuntimeError("خطا در ثبت کد تخفیف.")
        return discount

    async def get_discount_code(self, code: str) -> DiscountCode | None:
        async with self.conn.execute(
            "SELECT code, discount_percent, max_uses, used_count, is_active FROM discount_codes WHERE code = ?",
            (code.strip().upper(),),
        ) as cursor:
            row = await cursor.fetchone()
            return self._row_to_discount(row) if row else None

    async def get_all_discount_codes(self) -> list[DiscountCode]:
        async with self.conn.execute(
            "SELECT code, discount_percent, max_uses, used_count, is_active FROM discount_codes ORDER BY code ASC"
        ) as cursor:
            rows = await cursor.fetchall()
            return [self._row_to_discount(r) for r in rows]

    async def toggle_discount_active(self, code: str) -> DiscountCode | None:
        clean_code = code.strip().upper()
        await self.conn.execute(
            "UPDATE discount_codes SET is_active = CASE WHEN is_active = 1 THEN 0 ELSE 1 END WHERE code = ?",
            (clean_code,),
        )
        return await self.get_discount_code(clean_code)

    async def validate_discount_for_amount(self, code: str, base_amount: int) -> tuple[bool, str, int, int]:
        discount = await self.get_discount_code(code)
        if discount is None:
            return False, "کد تخفیف واردشده وجود ندارد.", 0, base_amount
        if not discount.is_active:
            return False, "این کد تخفیف غیرفعال شده است.", 0, base_amount
        if discount.max_uses > 0 and discount.used_count >= discount.max_uses:
            return False, "ظرفیت استفاده از این کد تخفیف به پایان رسیده است.", 0, base_amount

        discount_amount = int(round((base_amount * discount.discount_percent / 100.0) / 1000.0) * 1000)
        if discount_amount == 0 and base_amount > 0:
            discount_amount = int(base_amount * discount.discount_percent / 100)
        final_amount = max(0, base_amount - discount_amount)
        return True, f"کد تخفیف {discount.code} ({discount.discount_percent}٪) با موفقیت اعمال شد.", discount_amount, final_amount

    async def apply_discount_to_order(
        self,
        order_id: int,
        user_id: int,
        code: str,
    ) -> tuple[bool, str, Order | None]:
        order = await self.get_order(order_id)
        if order is None or order.user_id != user_id or order.status != OrderStatus.PENDING_PAYMENT:
            return False, "این سفارش دیگر قابل ویرایش نیست.", None
        product = await self.get_product(order.product_id)
        if product is None:
            return False, "محصول مرتبط با این سفارش پیدا نشد.", None

        ok, msg, discount_amount, final_amount = await self.validate_discount_for_amount(code, product.price_toman)
        if not ok:
            return False, msg, None

        clean_code = code.strip().upper()
        await self.conn.execute(
            """
            UPDATE orders
            SET discount_code = ?, discount_amount_toman = ?, amount_toman = ?,
                updated_at = strftime('%Y-%m-%d %H:%M:%S', 'now')
            WHERE id = ? AND user_id = ? AND status = ?
            """,
            (clean_code, discount_amount, final_amount, order_id, user_id, OrderStatus.PENDING_PAYMENT.value),
        )
        return True, msg, await self.get_order(order_id)

    # ---------- عملیات انبار خودکار ----------

    async def get_available_stock_count(self, product_id: int) -> int:
        async with self.conn.execute(
            "SELECT COUNT(*) AS cnt FROM product_stock WHERE product_id = ? AND is_sold = 0",
            (product_id,),
        ) as cursor:
            row = await cursor.fetchone()
            return int(row["cnt"]) if row else 0

    async def get_stock_counts_map(self) -> dict[int, int]:
        async with self.conn.execute(
            "SELECT product_id, COUNT(*) AS cnt FROM product_stock WHERE is_sold = 0 GROUP BY product_id"
        ) as cursor:
            rows = await cursor.fetchall()
            return {int(r["product_id"]): int(r["cnt"]) for r in rows}

    async def add_bulk_stock_items(self, product_id: int, lines: list[str]) -> int:
        cleaned_items = [line.strip() for line in lines if line.strip()]
        if not cleaned_items:
            return 0
        await self.conn.execute("BEGIN IMMEDIATE")
        try:
            await self.conn.executemany(
                "INSERT INTO product_stock (product_id, content, is_sold) VALUES (?, ?, 0)",
                [(product_id, item) for item in cleaned_items],
            )
            await self.conn.execute("COMMIT")
        except Exception:
            await self.conn.execute("ROLLBACK")
            raise
        logger.info("%s آیتم جدید به انبار محصول #%s اضافه شد.", len(cleaned_items), product_id)
        return len(cleaned_items)

    # ---------- عملیات سفارش‌ها و پرداخت از کیف پول ----------

    @staticmethod
    def _row_to_order(row: aiosqlite.Row) -> Order:
        return Order(
            id=row["id"],
            user_id=row["user_id"],
            product_id=row["product_id"],
            target_info=row["target_info"],
            amount_toman=row["amount_toman"],
            status=OrderStatus(row["status"]),
            created_at=row["created_at"],
            receipt_file_id=row["receipt_file_id"],
            admin_note=row["admin_note"],
            updated_at=row["updated_at"],
            discount_code=row["discount_code"],
            discount_amount_toman=int(row["discount_amount_toman"] or 0),
            delivery_ref=row["delivery_ref"],
        )

    async def create_order(
        self,
        user_id: int,
        product_id: int,
        target_info: str,
        amount_toman: int,
        status: OrderStatus = OrderStatus.PENDING_PAYMENT,
    ) -> Order:
        cursor = await self.conn.execute(
            "INSERT INTO orders (user_id, product_id, target_info, amount_toman, status) VALUES (?, ?, ?, ?, ?)",
            (user_id, product_id, target_info, amount_toman, status.value),
        )
        order = await self.get_order(int(cursor.lastrowid))
        if order is None:
            raise RuntimeError("خطا در بازیابی سفارش ثبت‌شده.")
        return order

    async def get_order(self, order_id: int) -> Order | None:
        async with self.conn.execute(
            f"SELECT {_ORDER_SELECT_COLUMNS} FROM orders WHERE id = ?",
            (order_id,),
        ) as cursor:
            row = await cursor.fetchone()
            return self._row_to_order(row) if row else None

    async def get_order_with_details(self, order_id: int) -> tuple[Order, Product, User] | None:
        order = await self.get_order(order_id)
        if order is None:
            return None
        product = await self.get_product(order.product_id)
        user = await self.get_user(order.user_id)
        if product is None or user is None:
            return None
        return order, product, user

    async def attach_receipt(self, order_id: int, user_id: int, receipt_file_id: str) -> tuple[bool, str]:
        await self.conn.execute("BEGIN IMMEDIATE")
        try:
            async with self.conn.execute(
                "SELECT status, discount_code FROM orders WHERE id = ? AND user_id = ?",
                (order_id, user_id),
            ) as cursor:
                row = await cursor.fetchone()

            if row is None:
                await self.conn.execute("ROLLBACK")
                return False, "سفارش مورد نظر پیدا نشد."
            if row["status"] != OrderStatus.PENDING_PAYMENT.value:
                await self.conn.execute("ROLLBACK")
                return False, "این سفارش قبلاً ثبت یا لغو شده است."

            discount_code = row["discount_code"]
            if discount_code:
                dc_cursor = await self.conn.execute(
                    """
                    UPDATE discount_codes
                    SET used_count = used_count + 1
                    WHERE code = ? AND is_active = 1 AND (max_uses = 0 OR used_count < max_uses)
                    """,
                    (discount_code,),
                )
                if dc_cursor.rowcount == 0:
                    await self.conn.execute("ROLLBACK")
                    return (
                        False,
                        f"کد تخفیف {discount_code} دیگر معتبر نیست یا ظرفیت آن پر شده است. "
                        "لطفاً سفارش را لغو کرده و مجدداً ثبت کنید.",
                    )

            await self.conn.execute(
                """
                UPDATE orders
                SET receipt_file_id = ?, status = ?, updated_at = strftime('%Y-%m-%d %H:%M:%S', 'now')
                WHERE id = ? AND user_id = ? AND status = ?
                """,
                (receipt_file_id, OrderStatus.WAITING_APPROVAL.value, order_id, user_id, OrderStatus.PENDING_PAYMENT.value),
            )
            await self.conn.execute("COMMIT")
            return True, "فیش با موفقیت ثبت شد."
        except Exception:
            await self.conn.execute("ROLLBACK")
            raise

    async def pay_order_from_wallet(self, order_id: int, user_id: int) -> tuple[bool, str, int]:
        """پرداخت اتمیک سفارش از موجودی کیف پول کاربر."""
        await self.conn.execute("BEGIN IMMEDIATE")
        try:
            async with self.conn.execute(
                "SELECT status, amount_toman, discount_code FROM orders WHERE id = ? AND user_id = ?",
                (order_id, user_id),
            ) as cursor:
                order_row = await cursor.fetchone()

            if order_row is None:
                await self.conn.execute("ROLLBACK")
                return False, "سفارش پیدا نشد.", 0
            if order_row["status"] != OrderStatus.PENDING_PAYMENT.value:
                await self.conn.execute("ROLLBACK")
                return False, "این سفارش قبلاً پرداخت یا لغو شده است.", 0

            amount = int(order_row["amount_toman"])
            bal_cursor = await self.conn.execute(
                "UPDATE users SET balance = balance - ? WHERE user_id = ? AND balance >= ?",
                (amount, user_id, amount),
            )
            if bal_cursor.rowcount == 0:
                await self.conn.execute("ROLLBACK")
                return False, "موجودی کیف پول شما برای پرداخت این سفارش کافی نیست.", 0

            discount_code = order_row["discount_code"]
            if discount_code:
                dc_cursor = await self.conn.execute(
                    """
                    UPDATE discount_codes
                    SET used_count = used_count + 1
                    WHERE code = ? AND is_active = 1 AND (max_uses = 0 OR used_count < max_uses)
                    """,
                    (discount_code,),
                )
                if dc_cursor.rowcount == 0:
                    await self.conn.execute("ROLLBACK")
                    return False, f"کد تخفیف {discount_code} دیگر معتبر نیست.", 0

            await self.conn.execute(
                """
                UPDATE orders
                SET receipt_file_id = 'WALLET_PAID',
                    status = ?,
                    updated_at = strftime('%Y-%m-%d %H:%M:%S', 'now')
                WHERE id = ? AND user_id = ? AND status = ?
                """,
                (OrderStatus.WAITING_APPROVAL.value, order_id, user_id, OrderStatus.PENDING_PAYMENT.value),
            )
            async with self.conn.execute("SELECT balance FROM users WHERE user_id = ?", (user_id,)) as cursor:
                new_bal = int((await cursor.fetchone())["balance"])

            await self.conn.execute("COMMIT")
            logger.info("Order #%s paid from wallet by user %s (%s Toman)", order_id, user_id, amount)
            return True, "پرداخت با موفقیت از کیف پول انجام شد.", new_bal
        except Exception:
            await self.conn.execute("ROLLBACK")
            raise

    async def claim_stock_and_complete_order(
        self,
        order_id: int,
        admin_note: str | None = None,
    ) -> tuple[str, str | None]:
        await self.conn.execute("BEGIN IMMEDIATE")
        try:
            async with self.conn.execute(
                "SELECT id, product_id, status, delivery_ref FROM orders WHERE id = ?",
                (order_id,),
            ) as cursor:
                order_row = await cursor.fetchone()

            if order_row is None:
                await self.conn.execute("ROLLBACK")
                return "not_found", None
            if order_row["status"] != OrderStatus.WAITING_APPROVAL.value or order_row["delivery_ref"]:
                await self.conn.execute("ROLLBACK")
                return "already_processed", None

            async with self.conn.execute(
                "SELECT id, content FROM product_stock WHERE product_id = ? AND is_sold = 0 ORDER BY id ASC LIMIT 1",
                (order_row["product_id"],),
            ) as cursor:
                stock_row = await cursor.fetchone()

            if stock_row is None:
                await self.conn.execute("ROLLBACK")
                logger.warning("موجودی انبار برای تکمیل سفارش #%s کافی نیست.", order_id)
                return "out_of_stock", None

            stock_id = int(stock_row["id"])
            stock_content = str(stock_row["content"])

            await self.conn.execute(
                "UPDATE product_stock SET is_sold = 1, order_id = ? WHERE id = ? AND is_sold = 0",
                (order_id, stock_id),
            )
            final_note = stock_content if not admin_note else f"{stock_content}\n\n{admin_note}"
            await self.conn.execute(
                """
                UPDATE orders
                SET status = ?, admin_note = ?, delivery_ref = ?, updated_at = strftime('%Y-%m-%d %H:%M:%S', 'now')
                WHERE id = ? AND status = ?
                """,
                (OrderStatus.COMPLETED.value, final_note, f"stock:{stock_id}", order_id, OrderStatus.WAITING_APPROVAL.value),
            )
            await self.conn.execute("COMMIT")
            logger.info("تحویل خودکار انبار موفق: سفارش #%s <- آیتم انبار #%s", order_id, stock_id)
            return "ok", stock_content
        except Exception:
            await self.conn.execute("ROLLBACK")
            raise

    async def complete_order(
        self,
        order_id: int,
        admin_note: str | None = None,
        delivery_ref: str | None = None,
    ) -> bool:
        await self.conn.execute("BEGIN IMMEDIATE")
        try:
            cursor = await self.conn.execute(
                """
                UPDATE orders
                SET status = ?, admin_note = ?, delivery_ref = COALESCE(?, delivery_ref),
                    updated_at = strftime('%Y-%m-%d %H:%M:%S', 'now')
                WHERE id = ? AND status = ?
                """,
                (OrderStatus.COMPLETED.value, admin_note, delivery_ref, order_id, OrderStatus.WAITING_APPROVAL.value),
            )
            await self.conn.execute("COMMIT")
            return cursor.rowcount > 0
        except Exception:
            await self.conn.execute("ROLLBACK")
            raise

    async def reject_order(self, order_id: int, reason: str) -> bool:
        await self.conn.execute("BEGIN IMMEDIATE")
        try:
            cursor = await self.conn.execute(
                """
                UPDATE orders
                SET status = ?, admin_note = ?, updated_at = strftime('%Y-%m-%d %H:%M:%S', 'now')
                WHERE id = ? AND status = ?
                """,
                (OrderStatus.REJECTED.value, reason, order_id, OrderStatus.WAITING_APPROVAL.value),
            )
            await self.conn.execute("COMMIT")
            return cursor.rowcount > 0
        except Exception:
            await self.conn.execute("ROLLBACK")
            raise

    async def delete_pending_order(self, order_id: int, user_id: int) -> bool:
        cursor = await self.conn.execute(
            "DELETE FROM orders WHERE id = ? AND user_id = ? AND status = ?",
            (order_id, user_id, OrderStatus.PENDING_PAYMENT.value),
        )
        return cursor.rowcount > 0

    async def get_user_orders(self, user_id: int, limit: int = 10) -> list[tuple[Order, str]]:
        async with self.conn.execute(
            """
            SELECT
                o.id, o.user_id, o.product_id, o.target_info, o.amount_toman, o.status,
                o.receipt_file_id, o.admin_note, o.created_at, o.updated_at,
                o.discount_code, o.discount_amount_toman, o.delivery_ref,
                p.name AS product_name
            FROM orders o
            INNER JOIN products p ON p.id = o.product_id
            WHERE o.user_id = ?
            ORDER BY o.id DESC
            LIMIT ?
            """,
            (user_id, limit),
        ) as cursor:
            rows = await cursor.fetchall()
            return [(self._row_to_order(r), r["product_name"]) for r in rows]

    async def get_orders_by_status(self, status: OrderStatus, limit: int = 20) -> list[tuple[Order, str, str]]:
        async with self.conn.execute(
            """
            SELECT
                o.id, o.user_id, o.product_id, o.target_info, o.amount_toman, o.status,
                o.receipt_file_id, o.admin_note, o.created_at, o.updated_at,
                o.discount_code, o.discount_amount_toman, o.delivery_ref,
                p.name AS product_name,
                u.full_name AS user_full_name
            FROM orders o
            INNER JOIN products p ON p.id = o.product_id
            INNER JOIN users u ON u.user_id = o.user_id
            WHERE o.status = ?
            ORDER BY o.id ASC
            LIMIT ?
            """,
            (status.value, limit),
        ) as cursor:
            rows = await cursor.fetchall()
            return [(self._row_to_order(r), r["product_name"], r["user_full_name"]) for r in rows]

    async def get_stats(self) -> dict[str, int]:
        queries = {
            "users": "SELECT COUNT(*) AS cnt FROM users",
            "categories": "SELECT COUNT(*) AS cnt FROM categories WHERE is_active = 1",
            "products": "SELECT COUNT(*) AS cnt FROM products WHERE is_active = 1",
            "orders": "SELECT COUNT(*) AS cnt FROM orders",
            "waiting_approval": (
                f"SELECT COUNT(*) AS cnt FROM orders WHERE status = '{OrderStatus.WAITING_APPROVAL.value}'"
            ),
            "pending_topups": (
                f"SELECT COUNT(*) AS cnt FROM topup_requests WHERE status = '{TopUpStatus.PENDING.value}'"
            ),
            "revenue_toman": (
                f"SELECT COALESCE(SUM(amount_toman), 0) AS cnt FROM orders WHERE status = '{OrderStatus.COMPLETED.value}'"
            ),
            "available_stock": "SELECT COUNT(*) AS cnt FROM product_stock WHERE is_sold = 0",
        }
        stats: dict[str, int] = {}
        for key, sql in queries.items():
            async with self.conn.execute(sql) as cursor:
                row = await cursor.fetchone()
                stats[key] = int(row["cnt"]) if row else 0
        return stats
