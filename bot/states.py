"""وضعیت‌های ماشین حالت محدود (FSM) برای فازهای ۲، ۳ و ۴ ربات روباه مارکت."""

from __future__ import annotations

from aiogram.fsm.state import State, StatesGroup


class OrderStates(StatesGroup):
    """مراحل ثبت سفارش، اعمال کد تخفیف و پرداخت کارت‌به‌کارت توسط مشتری."""

    waiting_target_info = State()   # دریافت آیدی تلگرام یا ایمیل مقصد
    waiting_discount_code = State() # دریافت کد تخفیف از مشتری
    waiting_receipt = State()       # دریافت تصویر فیش واریزی


class AdminOrderStates(StatesGroup):
    """مراحل تأیید، تکمیل دستی یا رد سفارش توسط مدیر."""

    waiting_delivery_note = State()  # پیام تحویل اختیاری یا تکمیل دستی
    waiting_reject_reason = State()  # دلیل رد سفارش


class AdminCategoryStates(StatesGroup):
    """افزودن دسته‌بندی جدید توسط مدیر."""

    waiting_name = State()


class AdminProductStates(StatesGroup):
    """مراحل گام‌به‌گام افزودن یا ویرایش محصول توسط مدیر."""

    waiting_category = State()
    waiting_name = State()
    waiting_description = State()
    waiting_pricing_type = State()
    waiting_price_value = State()
    waiting_product_type = State()
    waiting_required_input = State()
    waiting_delivery_mode = State()
    waiting_delivery_value = State()

    # ویرایش سریع قیمت یا نام محصول موجود
    waiting_edit_value = State()


class AdminCurrencyStates(StatesGroup):
    """ویرایش نرخ دلار، تون‌کوین یا درصد سود."""

    waiting_value = State()


class AdminDiscountStates(StatesGroup):
    """ایجاد کد تخفیف جدید."""

    waiting_code = State()
    waiting_percent = State()
    waiting_max_uses = State()


class AdminBroadcastStates(StatesGroup):
    """ارسال پیام همگانی (متن یا رسانه) به همه کاربران."""

    waiting_message = State()


class AdminStockStates(StatesGroup):
    """افزودن دسته‌جمعی اکانت/کد به انبار یک محصول."""

    waiting_bulk_items = State()
