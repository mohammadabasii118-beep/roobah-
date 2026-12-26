"""وضعیت‌های ماشین حالت محدود (FSM) برای کیبورد پایین صفحه در تمام بخش‌های ربات روباه مارکت."""

from __future__ import annotations

from aiogram.fsm.state import State, StatesGroup


class ShopStates(StatesGroup):
    browsing_categories = State()
    browsing_products = State()
    viewing_product = State()


class OrderStates(StatesGroup):
    waiting_target_info = State()
    waiting_discount_code = State()
    waiting_receipt = State()


class WalletStates(StatesGroup):
    menu = State()
    choosing_topup_amount = State()
    waiting_topup_amount = State()
    waiting_topup_receipt = State()


class AdminMenuStates(StatesGroup):
    home = State()
    orders_list = State()
    order_detail = State()
    order_api_retry = State()
    order_stock_empty = State()
    topups_list = State()
    topup_detail = State()
    catalog_menu = State()
    cats_list = State()
    cat_detail = State()
    prods_list = State()
    prod_detail = State()
    prod_edit_mode = State()
    currency_menu = State()
    discounts_list = State()
    stock_list = State()
    buttons_list = State()
    button_detail = State()
    button_style = State()
    force_join_menu = State()
    referral_menu = State()


class AdminOrderStates(StatesGroup):
    waiting_delivery_note = State()
    waiting_reject_reason = State()


class AdminTopUpStates(StatesGroup):
    waiting_reject_reason = State()


class AdminCategoryStates(StatesGroup):
    waiting_name = State()


class AdminProductStates(StatesGroup):
    waiting_category = State()
    waiting_name = State()
    waiting_description = State()
    waiting_pricing_type = State()
    waiting_price_value = State()
    waiting_product_type = State()
    waiting_required_input = State()
    waiting_delivery_mode = State()
    waiting_delivery_value = State()
    waiting_edit_value = State()


class AdminCurrencyStates(StatesGroup):
    waiting_value = State()


class AdminDiscountStates(StatesGroup):
    waiting_code = State()
    waiting_percent = State()
    waiting_max_uses = State()


class AdminBroadcastStates(StatesGroup):
    waiting_message = State()


class AdminStockStates(StatesGroup):
    waiting_bulk_items = State()


class AdminButtonStates(StatesGroup):
    waiting_text = State()
    waiting_emoji = State()


class AdminForceJoinStates(StatesGroup):
    waiting_channel = State()
    waiting_link = State()


class AdminReferralStates(StatesGroup):
    waiting_reward = State()
