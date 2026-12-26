"""مدل‌های داده (Dataclass) و وضعیت‌های مجاز برای فازهای ۱ تا ۵ ربات روباه مارکت."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class ProductType(str, Enum):
    TELEGRAM_STARS = "telegram_stars"
    TELEGRAM_PREMIUM = "telegram_premium"
    SUBSCRIPTION = "subscription"
    ACCOUNT = "account"


class DeliveryMode(str, Enum):
    MANUAL = "manual"
    AUTO_STOCK = "auto_stock"
    API_FRAGMENT = "api_fragment"


class OrderStatus(str, Enum):
    PENDING_PAYMENT = "pending_payment"
    WAITING_APPROVAL = "waiting_approval"
    COMPLETED = "completed"
    REJECTED = "rejected"


class TopUpStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


@dataclass(frozen=True)
class User:
    user_id: int
    username: str | None
    full_name: str
    balance: int
    joined_at: str
    referred_by: int | None = None


@dataclass(frozen=True)
class Category:
    id: int
    name: str
    is_active: bool


@dataclass(frozen=True)
class Product:
    id: int
    category_id: int
    name: str
    description: str
    price_toman: int
    product_type: ProductType
    requires_input: str
    is_active: bool
    base_price_usd: float | None = None
    base_price_ton: float | None = None
    delivery_mode: DeliveryMode = DeliveryMode.MANUAL
    delivery_value: int | None = None


@dataclass(frozen=True)
class DiscountCode:
    code: str
    discount_percent: int
    max_uses: int
    used_count: int
    is_active: bool


@dataclass(frozen=True)
class StockItem:
    id: int
    product_id: int
    content: str
    is_sold: bool
    order_id: int | None
    added_at: str


@dataclass(frozen=True)
class TopUpRequest:
    id: int
    user_id: int
    amount_toman: int
    receipt_file_id: str | None
    status: TopUpStatus
    admin_note: str | None
    created_at: str
    updated_at: str | None = None


@dataclass(frozen=True)
class Order:
    id: int
    user_id: int
    product_id: int
    target_info: str
    amount_toman: int
    status: OrderStatus
    created_at: str
    receipt_file_id: str | None = None
    admin_note: str | None = None
    updated_at: str | None = None
    discount_code: str | None = None
    discount_amount_toman: int = 0
    delivery_ref: str | None = None
