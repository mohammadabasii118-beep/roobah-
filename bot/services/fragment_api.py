"""سرویس مجزای ارسال خودکار استارز و تلگرام پرمیوم (Fragment / API Hook).

پشتیبانی کامل از حالت امن DRY_RUN=True برای تست کامل فرآیند قبل از اتصال مالی واقعی،
و پشتیبانی خودکار از PROXY_URL (SOCKS5 / HTTP) با استفاده از aiohttp-socks.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import time
from dataclasses import dataclass
from typing import Any

import aiohttp
from aiohttp_socks import ProxyConnector

logger = logging.getLogger("roobah_market.fragment")


@dataclass(frozen=True)
class DeliveryResult:
    """نتیجه ساختاریافته درخواست تحویل خودکار."""

    success: bool
    tx_hash: str | None = None
    error_message: str | None = None
    dry_run: bool = False


class FragmentDeliveryService:
    """کلاس ارتباط ناهمزمان با API فرگمنت (یا سرویس واسط استارز/پرمیوم)."""

    def __init__(
        self,
        api_url: str,
        api_key: str,
        proxy_url: str | None = None,
        dry_run: bool = True,
        timeout_seconds: float = 25.0,
    ) -> None:
        self.api_url = api_url.rstrip("/")
        self.api_key = api_key
        self.proxy_url = proxy_url
        self.dry_run = dry_run
        self.timeout_seconds = timeout_seconds

    def _build_connector(self) -> aiohttp.BaseConnector:
        """ساخت کانکتور با پشتیبانی از پروکسی SOCKS5/HTTP در صورت تنظیم."""
        if self.proxy_url:
            return ProxyConnector.from_url(self.proxy_url)
        return aiohttp.TCPConnector()

    @staticmethod
    def _make_dry_run_hash(prefix: str, target: str, value: int) -> str:
        """تولید کد رهگیری یکتای شبیه‌سازی‌شده برای تست امن DRY_RUN."""
        raw = f"{prefix}:{target}:{value}:{time.time_ns()}".encode("utf-8")
        digest = hashlib.sha256(raw).hexdigest()[:10].upper()
        return f"DRYRUN-{prefix}-{digest}"

    @staticmethod
    def _normalize_username(username: str) -> str:
        """پاکسازی آیدی تلگرام قبل از ارسال به API."""
        return username.strip().lstrip("@")

    async def _post(self, endpoint: str, payload: dict[str, Any]) -> DeliveryResult:
        """ارسال درخواست POST امن با لاگ‌گیری دقیق و مدیریت خطاهای شبکه."""
        if not self.api_url or not self.api_key:
            error = "تنظیمات FRAGMENT_API_URL یا FRAGMENT_API_KEY در فایل .env وارد نشده است."
            logger.error("Fragment API config error: %s", error)
            return DeliveryResult(success=False, error_message=error, dry_run=False)

        url = f"{self.api_url}/{endpoint.lstrip('/')}"
        headers = {
            "Authorization": f"Bearer {self.api_key}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        }
        timeout = aiohttp.ClientTimeout(total=self.timeout_seconds)

        try:
            async with aiohttp.ClientSession(
                connector=self._build_connector(),
                timeout=timeout,
            ) as session:
                async with session.post(url, json=payload, headers=headers) as response:
                    status = response.status
                    try:
                        body = await response.json(content_type=None)
                    except Exception:
                        body = {"raw": await response.text()}

                    if 200 <= status < 300:
                        tx_hash = str(
                            body.get("tx_hash")
                            or body.get("transaction_id")
                            or body.get("reference")
                            or ""
                        ).strip()
                        if not tx_hash:
                            error = f"پاسخ API فاقد شناسه تراکنش است: {body}"
                            logger.error("Fragment API missing tx_hash: %s", error)
                            return DeliveryResult(success=False, error_message=error)
                        logger.info("Fragment API success [%s]: tx_hash=%s", endpoint, tx_hash)
                        return DeliveryResult(success=True, tx_hash=tx_hash, dry_run=False)

                    error_msg = str(
                        body.get("error")
                        or body.get("message")
                        or body.get("detail")
                        or f"HTTP {status}"
                    )
                    logger.error("Fragment API failed [%s] HTTP %s: %s", endpoint, status, error_msg)
                    return DeliveryResult(success=False, error_message=f"خطای سرویس ({status}): {error_msg}")

        except asyncio.TimeoutError:
            error = "زمان پاسخ‌گویی سرویس Fragment به پایان رسید (Timeout)."
            logger.error("Fragment API timeout [%s]: %s", endpoint, error)
            return DeliveryResult(success=False, error_message=error)
        except aiohttp.ClientError as exc:
            error = f"خطا در اتصال به سرویس Fragment: {exc}"
            logger.error("Fragment API client error [%s]: %s", endpoint, exc)
            return DeliveryResult(success=False, error_message=error)
        except Exception as exc:
            error = f"خطای غیرمنتظره در تحویل خودکار: {exc}"
            logger.exception("Fragment API unexpected error [%s]", endpoint)
            return DeliveryResult(success=False, error_message=error)

    async def send_stars(self, username: str, amount: int) -> DeliveryResult:
        """ارسال خودکار استارز تلگرام به آیدی مقصد."""
        clean_username = self._normalize_username(username)
        if not clean_username or amount <= 0:
            return DeliveryResult(
                success=False,
                error_message="آیدی تلگرام یا تعداد استارز نامعتبر است.",
                dry_run=self.dry_run,
            )

        if self.dry_run:
            await asyncio.sleep(0.3)
            tx_hash = self._make_dry_run_hash("STARS", clean_username, amount)
            logger.info(
                "[DRY_RUN] ارسال شبیه‌سازی‌شده %s استارز به @%s | tx_hash=%s",
                amount,
                clean_username,
                tx_hash,
            )
            return DeliveryResult(success=True, tx_hash=tx_hash, dry_run=True)

        return await self._post(
            "stars/send",
            {"username": clean_username, "amount": int(amount)},
        )

    async def send_premium(self, username: str, months: int) -> DeliveryResult:
        """فعالسازی خودکار تلگرام پرمیوم (۳، ۶ یا ۱۲ ماهه) روی آیدی مقصد."""
        clean_username = self._normalize_username(username)
        if not clean_username or months not in {3, 6, 12}:
            return DeliveryResult(
                success=False,
                error_message="آیدی تلگرام یا مدت اشتراک پرمیوم (۳، ۶ یا ۱۲ ماه) نامعتبر است.",
                dry_run=self.dry_run,
            )

        if self.dry_run:
            await asyncio.sleep(0.3)
            tx_hash = self._make_dry_run_hash(f"PREM{months}M", clean_username, months)
            logger.info(
                "[DRY_RUN] فعالسازی شبیه‌سازی‌شده تلگرام پرمیوم %s ماهه برای @%s | tx_hash=%s",
                months,
                clean_username,
                tx_hash,
            )
            return DeliveryResult(success=True, tx_hash=tx_hash, dry_run=True)

        return await self._post(
            "premium/gift",
            {"username": clean_username, "months": int(months)},
        )
