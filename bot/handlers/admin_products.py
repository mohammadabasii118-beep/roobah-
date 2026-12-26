"""مدیریت دسته‌بندی‌ها، محصولات (قیمت ثابت/USD/TON و حالت تحویل) و انبار خودکار — فقط کیبورد پایین صفحه."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import Message

from database.db import Database
from database.models import DeliveryMode, Product, ProductType
from filters.admin import IsAdminFilter
from keyboards.reply import (
    BTN_ADM_CATALOG,
    BTN_ADM_FILL_STOCK,
    BTN_ADM_STOCK,
    BTN_BACK,
    BTN_CANCEL,
    BTN_CAT_ADD,
    BTN_CAT_LIST,
    BTN_DELETE,
    BTN_EDIT_DESC,
    BTN_EDIT_MODE,
    BTN_EDIT_NAME,
    BTN_EDIT_PRICE,
    BTN_PROD_ADD,
    BTN_PROD_LIST,
    BTN_TOGGLE_OFF,
    BTN_TOGGLE_ON,
    DELIVERY_MODE_CHOICE_MAP,
    PRICING_CHOICE_MAP,
    PRODUCT_TYPE_CHOICE_MAP,
    REQ_INPUT_CHOICE_MAP,
    get_admin_back_home_keyboard,
    get_admin_catalog_menu_keyboard,
    get_admin_categories_keyboard,
    get_admin_category_detail_keyboard,
    get_admin_pick_category_keyboard,
    get_admin_pick_delivery_mode_keyboard,
    get_admin_pick_pricing_keyboard,
    get_admin_pick_product_type_keyboard,
    get_admin_pick_required_input_keyboard,
    get_admin_product_detail_keyboard,
    get_admin_products_keyboard,
    get_admin_stock_keyboard,
    get_cancel_keyboard,
)
from states import AdminCategoryStates, AdminMenuStates, AdminProductStates, AdminStockStates
from utils.formatting import (
    DELIVERY_MODE_LABELS,
    PRODUCT_TYPE_LABELS,
    REQUIRED_INPUT_LABELS,
    escape_html,
    format_toman,
    to_persian_digits,
)

router = Router(name="admin_products_router")


def _format_admin_product_detail(product: Product, category_name: str, stock_qty: int | None) -> str:
    pricing_line = "ثابت (تومان)"
    if product.base_price_usd is not None:
        pricing_line = f"دلاری ({product.base_price_usd:g} USD)"
    elif product.base_price_ton is not None:
        pricing_line = f"تونی ({product.base_price_ton:g} TON)"

    status_label = "🟢 فعال" if product.is_active else "🔴 غیرفعال"
    mode_label = DELIVERY_MODE_LABELS.get(product.delivery_mode.value, "دستی")
    type_label = PRODUCT_TYPE_LABELS.get(product.product_type.value, "محصول")
    req_label = REQUIRED_INPUT_LABELS.get(product.requires_input, product.requires_input)

    extra_lines = ""
    if product.delivery_mode == DeliveryMode.AUTO_STOCK and stock_qty is not None:
        extra_lines += f"\n📥 موجودی انبار: <b>{to_persian_digits(stock_qty)} عدد</b>"
    elif product.delivery_mode == DeliveryMode.API_FRAGMENT and product.delivery_value:
        extra_lines += f"\n🔢 مقدار تحویل API: <b>{to_persian_digits(product.delivery_value)}</b>"

    return (
        f"🛍 <b>{escape_html(product.name)}</b> ({status_label})\n"
        "━━━━━━━━━━━━━━━━\n"
        f"📁 دسته‌بندی: {escape_html(category_name)}\n"
        f"📂 نوع محصول: {type_label}\n"
        f"💱 نوع قیمت‌گذاری: {pricing_line}\n"
        f"💰 قیمت فروش فعلی: <b>{format_toman(product.price_toman)}</b>\n"
        f"📝 ورودی مشتری: {escape_html(req_label)}\n"
        f"🚚 حالت تحویل: {mode_label}"
        f"{extra_lines}\n\n"
        f"📋 <b>توضیحات:</b>\n{escape_html(product.description)}"
    )


async def _show_catalog_menu(message: Message, state: FSMContext) -> None:
    await state.set_state(AdminMenuStates.catalog_menu)
    await message.answer(
        "📦 <b>مدیریت محصولات و دسته‌بندی‌ها</b>\n\nیکی از گزینه‌های پایین را انتخاب کنید 👇",
        reply_markup=get_admin_catalog_menu_keyboard(),
    )


async def _show_cats_list(message: Message, state: FSMContext, db: Database) -> None:
    cats = await db.get_all_categories()
    markup, cat_map = get_admin_categories_keyboard(cats)
    await state.set_state(AdminMenuStates.cats_list)
    await state.update_data(adm_cat_map=cat_map)
    text = "📁 <b>فهرست دسته‌بندی‌ها</b>\nبرای تغییر وضعیت یا حذف، یک دسته را انتخاب کنید:" if cats else "هنوز هیچ دسته‌بندی ثبت نشده است."
    await message.answer(text, reply_markup=markup)


async def _show_prods_list(message: Message, state: FSMContext, db: Database) -> None:
    prods = await db.get_all_products()
    markup, prod_map = get_admin_products_keyboard(prods)
    await state.set_state(AdminMenuStates.prods_list)
    await state.update_data(adm_prod_map=prod_map)
    text = "🛍 <b>فهرست محصولات فروشگاه</b>\nبرای ویرایش یا حذف، یک محصول را انتخاب کنید:" if prods else "هنوز محصولی ثبت نشده است."
    await message.answer(text, reply_markup=markup)


async def _show_prod_detail(message: Message, state: FSMContext, db: Database, product: Product, prefix: str = "") -> None:
    cat = await db.get_category(product.category_id)
    stock_qty = await db.get_available_stock_count(product.id) if product.delivery_mode == DeliveryMode.AUTO_STOCK else None
    await state.set_state(AdminMenuStates.prod_detail)
    await state.update_data(adm_product_id=product.id)
    body = _format_admin_product_detail(product, cat.name if cat else "نامشخص", stock_qty)
    await message.answer(f"{prefix}\n\n{body}" if prefix else body, reply_markup=get_admin_product_detail_keyboard(product))


# ---------- منوی کاتالوگ ----------

@router.message(AdminMenuStates.home, F.text == BTN_ADM_CATALOG, IsAdminFilter())
async def handle_admin_catalog(message: Message, state: FSMContext) -> None:
    await _show_catalog_menu(message, state)


@router.message(StateFilter(AdminMenuStates.cats_list, AdminMenuStates.prods_list), F.text == BTN_BACK, IsAdminFilter())
async def handle_back_to_catalog(message: Message, state: FSMContext) -> None:
    await _show_catalog_menu(message, state)


# ---------- مدیریت دسته‌بندی‌ها ----------

@router.message(AdminMenuStates.catalog_menu, F.text == BTN_CAT_LIST, IsAdminFilter())
async def handle_cat_list(message: Message, state: FSMContext, db: Database) -> None:
    await _show_cats_list(message, state, db)


@router.message(StateFilter(AdminMenuStates.catalog_menu, AdminMenuStates.cats_list), F.text == BTN_CAT_ADD, IsAdminFilter())
async def handle_cat_add_start(message: Message, state: FSMContext) -> None:
    await state.set_state(AdminCategoryStates.waiting_name)
    await message.answer("➕ نام دسته‌بندی جدید را ارسال کنید:", reply_markup=get_cancel_keyboard())


@router.message(AdminCategoryStates.waiting_name, F.text == BTN_CANCEL, IsAdminFilter())
async def handle_cat_add_cancel(message: Message, state: FSMContext) -> None:
    await _show_catalog_menu(message, state)


@router.message(AdminCategoryStates.waiting_name, F.text, IsAdminFilter())
async def handle_cat_add_name(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text or len(message.text.strip()) < 2:
        await message.answer("⚠️ نام دسته‌بندی حداقل باید ۲ کاراکتر باشد.")
        return
    cat = await db.create_category(message.text.strip())
    await state.set_state(AdminMenuStates.catalog_menu)
    await message.answer(
        f"✅ دسته‌بندی <b>{escape_html(cat.name)}</b> با موفقیت ایجاد شد.",
        reply_markup=get_admin_catalog_menu_keyboard(),
    )


@router.message(AdminMenuStates.cats_list, F.text, IsAdminFilter())
async def handle_cat_pick(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text:
        return
    data = await state.get_data()
    cat_map: dict[str, int] = data.get("adm_cat_map") or {}
    cat_id = cat_map.get(message.text.strip())
    if not cat_id:
        await message.answer("لطفاً یکی از دسته‌بندی‌های پایین را انتخاب کنید.")
        return
    cat = await db.get_category(int(cat_id))
    if cat is None:
        await _show_cats_list(message, state, db)
        return
    products = await db.get_products_by_category(cat.id, include_inactive=True)
    status = "🟢 فعال" if cat.is_active else "🔴 غیرفعال"
    await state.set_state(AdminMenuStates.cat_detail)
    await state.update_data(adm_category_id=cat.id)
    await message.answer(
        f"📁 <b>{escape_html(cat.name)}</b>\n"
        f"وضعیت: {status}\n"
        f"تعداد محصولات: {to_persian_digits(len(products))} مورد",
        reply_markup=get_admin_category_detail_keyboard(cat),
    )


@router.message(AdminMenuStates.cat_detail, F.text == BTN_BACK, IsAdminFilter())
async def handle_cat_detail_back(message: Message, state: FSMContext, db: Database) -> None:
    await _show_cats_list(message, state, db)


@router.message(AdminMenuStates.cat_detail, F.text.in_({BTN_TOGGLE_ON, BTN_TOGGLE_OFF}), IsAdminFilter())
async def handle_cat_toggle(message: Message, state: FSMContext, db: Database) -> None:
    data = await state.get_data()
    cat_id = int(data.get("adm_category_id", 0) or 0)
    cat = await db.toggle_category_active(cat_id)
    if cat is None:
        await _show_cats_list(message, state, db)
        return
    products = await db.get_products_by_category(cat.id, include_inactive=True)
    await message.answer(
        f"📁 <b>{escape_html(cat.name)}</b>\n"
        f"وضعیت: {'🟢 فعال' if cat.is_active else '🔴 غیرفعال'}\n"
        f"تعداد محصولات: {to_persian_digits(len(products))} مورد",
        reply_markup=get_admin_category_detail_keyboard(cat),
    )


@router.message(AdminMenuStates.cat_detail, F.text == BTN_DELETE, IsAdminFilter())
async def handle_cat_delete(message: Message, state: FSMContext, db: Database) -> None:
    data = await state.get_data()
    cat_id = int(data.get("adm_category_id", 0) or 0)
    ok, msg = await db.delete_category(cat_id)
    await message.answer(escape_html(msg))
    if ok:
        await _show_cats_list(message, state, db)


# ---------- مدیریت محصولات ----------

@router.message(AdminMenuStates.catalog_menu, F.text == BTN_PROD_LIST, IsAdminFilter())
async def handle_prod_list(message: Message, state: FSMContext, db: Database) -> None:
    await _show_prods_list(message, state, db)


@router.message(AdminMenuStates.prods_list, F.text, IsAdminFilter())
async def handle_prod_pick(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text:
        return
    if message.text.strip() == BTN_PROD_ADD:
        await handle_prod_add_start(message, state, db)
        return
    data = await state.get_data()
    prod_map: dict[str, int] = data.get("adm_prod_map") or {}
    prod_id = prod_map.get(message.text.strip())
    if not prod_id:
        await message.answer("لطفاً یکی از محصولات پایین را انتخاب کنید.")
        return
    product = await db.get_product(int(prod_id))
    if product is None:
        await _show_prods_list(message, state, db)
        return
    await _show_prod_detail(message, state, db, product)


@router.message(AdminMenuStates.prod_detail, F.text == BTN_BACK, IsAdminFilter())
async def handle_prod_detail_back(message: Message, state: FSMContext, db: Database) -> None:
    await _show_prods_list(message, state, db)


@router.message(AdminMenuStates.prod_detail, F.text.in_({BTN_TOGGLE_ON, BTN_TOGGLE_OFF}), IsAdminFilter())
async def handle_prod_toggle(message: Message, state: FSMContext, db: Database) -> None:
    data = await state.get_data()
    product = await db.toggle_product_active(int(data.get("adm_product_id", 0) or 0))
    if product is None:
        await _show_prods_list(message, state, db)
        return
    await _show_prod_detail(message, state, db, product, prefix="✅ وضعیت محصول تغییر کرد.")


@router.message(AdminMenuStates.prod_detail, F.text == BTN_DELETE, IsAdminFilter())
async def handle_prod_delete(message: Message, state: FSMContext, db: Database) -> None:
    data = await state.get_data()
    ok, msg = await db.delete_product(int(data.get("adm_product_id", 0) or 0))
    await message.answer(escape_html(msg))
    if ok:
        await _show_prods_list(message, state, db)


@router.message(AdminMenuStates.prod_detail, F.text == BTN_EDIT_NAME, IsAdminFilter())
async def handle_prod_edit_name(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    await state.set_state(AdminProductStates.waiting_edit_value)
    await state.update_data(edit_product_id=int(data.get("adm_product_id", 0) or 0), edit_field="name")
    await message.answer("✏️ نام جدید محصول را ارسال کنید:", reply_markup=get_cancel_keyboard())


@router.message(AdminMenuStates.prod_detail, F.text == BTN_EDIT_DESC, IsAdminFilter())
async def handle_prod_edit_desc(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    await state.set_state(AdminProductStates.waiting_edit_value)
    await state.update_data(edit_product_id=int(data.get("adm_product_id", 0) or 0), edit_field="description")
    await message.answer("📝 توضیحات جدید محصول را ارسال کنید:", reply_markup=get_cancel_keyboard())


@router.message(AdminMenuStates.prod_detail, F.text == BTN_EDIT_PRICE, IsAdminFilter())
async def handle_prod_edit_price(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    await state.set_state(AdminProductStates.waiting_edit_value)
    await state.update_data(edit_product_id=int(data.get("adm_product_id", 0) or 0), edit_field="price")
    await message.answer(
        "💰 قیمت جدید محصول را با یکی از این قالب‌ها بفرستید:\n"
        "• ثابت به تومان: <code>250000</code>\n"
        "• دلاری خودکار: <code>20 usd</code>\n"
        "• تونی خودکار: <code>1.5 ton</code>",
        reply_markup=get_cancel_keyboard(),
    )


@router.message(AdminMenuStates.prod_detail, F.text == BTN_EDIT_MODE, IsAdminFilter())
async def handle_prod_edit_mode(message: Message, state: FSMContext) -> None:
    data = await state.get_data()
    await state.set_state(AdminMenuStates.prod_edit_mode)
    await state.update_data(edit_product_id=int(data.get("adm_product_id", 0) or 0))
    await message.answer(
        "🚚 حالت تحویل جدید را انتخاب کنید:",
        reply_markup=get_admin_pick_delivery_mode_keyboard(),
    )


@router.message(AdminMenuStates.prod_detail, F.text == BTN_ADM_FILL_STOCK, IsAdminFilter())
async def handle_prod_fill_stock(message: Message, state: FSMContext, db: Database) -> None:
    data = await state.get_data()
    product_id = int(data.get("adm_product_id", 0) or 0)
    product = await db.get_product(product_id)
    if product is None:
        return
    qty = await db.get_available_stock_count(product.id)
    await state.set_state(AdminStockStates.waiting_bulk_items)
    await state.update_data(stock_product_id=product.id)
    await message.answer(
        f"📥 <b>شارژ انبار محصول: {escape_html(product.name)}</b>\n"
        f"موجودی فعلی: <b>{to_persian_digits(qty)} عدد</b>\n\n"
        "اکانت‌ها یا کدها را در یک پیام ارسال کنید (<b>هر خط یک آیتم</b>):",
        reply_markup=get_cancel_keyboard(),
    )


@router.message(AdminMenuStates.prod_edit_mode, F.text == BTN_CANCEL, IsAdminFilter())
async def handle_prod_edit_mode_cancel(message: Message, state: FSMContext, db: Database) -> None:
    data = await state.get_data()
    product = await db.get_product(int(data.get("edit_product_id", 0) or 0))
    if product:
        await _show_prod_detail(message, state, db, product)
    else:
        await _show_prods_list(message, state, db)


@router.message(AdminMenuStates.prod_edit_mode, F.text, IsAdminFilter())
async def handle_prod_apply_edit_mode(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text:
        return
    mode_val = DELIVERY_MODE_CHOICE_MAP.get(message.text.strip())
    if not mode_val:
        await message.answer("لطفاً یکی از حالت‌های پایین را انتخاب کنید.")
        return
    data = await state.get_data()
    product_id = int(data.get("edit_product_id", 0) or 0)
    product = await db.update_product_field(product_id, "delivery_mode", mode_val)
    if product is None:
        await _show_prods_list(message, state, db)
        return
    await _show_prod_detail(message, state, db, product, prefix="✅ حالت تحویل با موفقیت تغییر کرد.")


@router.message(AdminProductStates.waiting_edit_value, F.text == BTN_CANCEL, IsAdminFilter())
async def handle_prod_edit_cancel(message: Message, state: FSMContext, db: Database) -> None:
    data = await state.get_data()
    product = await db.get_product(int(data.get("edit_product_id", 0) or 0))
    if product:
        await _show_prod_detail(message, state, db, product)
    else:
        await _show_prods_list(message, state, db)


@router.message(AdminProductStates.waiting_edit_value, F.text, IsAdminFilter())
async def handle_prod_edit_value(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text:
        return
    data = await state.get_data()
    product_id = int(data.get("edit_product_id", 0) or 0)
    field = data.get("edit_field")
    raw = message.text.strip()

    if field == "price":
        lower = raw.lower().replace(",", "")
        try:
            if lower.endswith("usd"):
                val = float(lower[:-3].strip())
                if val <= 0:
                    raise ValueError
                product = await db.set_product_pricing(product_id, "usd", val)
            elif lower.endswith("ton"):
                val = float(lower[:-3].strip())
                if val <= 0:
                    raise ValueError
                product = await db.set_product_pricing(product_id, "ton", val)
            else:
                val = float(lower)
                if val < 0:
                    raise ValueError
                product = await db.set_product_pricing(product_id, "fixed", val)
        except ValueError:
            await message.answer("⚠️ فرمت قیمت نامعتبر است. مثال: <code>250000</code> یا <code>20 usd</code> یا <code>1.5 ton</code>")
            return
    else:
        product = await db.update_product_field(product_id, str(field), raw)

    if product is None:
        await _show_prods_list(message, state, db)
        return
    await _show_prod_detail(message, state, db, product, prefix="✅ تغییرات با موفقیت ذخیره شد.")


# ---------- ویزارد گام‌به‌گام افزودن محصول جدید ----------

@router.message(StateFilter(AdminMenuStates.catalog_menu, AdminMenuStates.prods_list), F.text == BTN_PROD_ADD, IsAdminFilter())
async def handle_prod_add_start(message: Message, state: FSMContext, db: Database) -> None:
    cats = await db.get_all_categories()
    if not cats:
        await message.answer("ابتدا حداقل یک دسته‌بندی ایجاد کنید.", reply_markup=get_admin_catalog_menu_keyboard())
        return
    markup, cat_map = get_admin_pick_category_keyboard(cats)
    await state.set_state(AdminProductStates.waiting_category)
    await state.update_data(wiz_cat_map=cat_map)
    await message.answer("➕ <b>افزودن محصول جدید (گام ۱ از ۸)</b>\nدسته‌بندی محصول را انتخاب کنید:", reply_markup=markup)


@router.message(
    StateFilter(
        AdminProductStates.waiting_category,
        AdminProductStates.waiting_name,
        AdminProductStates.waiting_description,
        AdminProductStates.waiting_pricing_type,
        AdminProductStates.waiting_price_value,
        AdminProductStates.waiting_product_type,
        AdminProductStates.waiting_required_input,
        AdminProductStates.waiting_delivery_mode,
        AdminProductStates.waiting_delivery_value,
    ),
    F.text == BTN_CANCEL,
    IsAdminFilter(),
)
async def handle_prod_wizard_cancel(message: Message, state: FSMContext) -> None:
    await _show_catalog_menu(message, state)


@router.message(AdminProductStates.waiting_category, F.text, IsAdminFilter())
async def handle_prod_pick_cat(message: Message, state: FSMContext) -> None:
    if not message.text:
        return
    data = await state.get_data()
    cat_map: dict[str, int] = data.get("wiz_cat_map") or {}
    cat_id = cat_map.get(message.text.strip())
    if not cat_id:
        await message.answer("لطفاً یکی از دسته‌بندی‌های پایین را انتخاب کنید.")
        return
    await state.update_data(category_id=int(cat_id))
    await state.set_state(AdminProductStates.waiting_name)
    await message.answer("➕ <b>گام ۲ از ۸:</b> نام محصول را ارسال کنید:", reply_markup=get_cancel_keyboard())


@router.message(AdminProductStates.waiting_name, F.text, IsAdminFilter())
async def handle_prod_name(message: Message, state: FSMContext) -> None:
    if not message.text or len(message.text.strip()) < 2:
        await message.answer("⚠️ نام محصول حداقل باید ۲ کاراکتر باشد.")
        return
    await state.update_data(name=message.text.strip())
    await state.set_state(AdminProductStates.waiting_description)
    await message.answer("➕ <b>گام ۳ از ۸:</b> توضیحات کامل محصول را ارسال کنید:", reply_markup=get_cancel_keyboard())


@router.message(AdminProductStates.waiting_description, F.text, IsAdminFilter())
async def handle_prod_desc(message: Message, state: FSMContext) -> None:
    if not message.text or len(message.text.strip()) < 3:
        await message.answer("⚠️ لطفاً توضیحات محصول را ارسال کنید.")
        return
    await state.update_data(description=message.text.strip())
    await state.set_state(AdminProductStates.waiting_pricing_type)
    await message.answer("➕ <b>گام ۴ از ۸:</b> نوع قیمت‌گذاری را انتخاب کنید:", reply_markup=get_admin_pick_pricing_keyboard())


@router.message(AdminProductStates.waiting_pricing_type, F.text, IsAdminFilter())
async def handle_prod_pick_pricing(message: Message, state: FSMContext) -> None:
    if not message.text:
        return
    pricing_type = PRICING_CHOICE_MAP.get(message.text.strip())
    if not pricing_type:
        await message.answer("لطفاً یکی از گزینه‌های پایین را انتخاب کنید.")
        return
    await state.update_data(pricing_type=pricing_type)
    await state.set_state(AdminProductStates.waiting_price_value)
    prompts = {
        "fixed": "مبلغ ثابت محصول را به <b>تومان</b> بفرستید (مثلاً <code>250000</code>):",
        "usd": "قیمت پایه محصول را به <b>دلار (USD)</b> بفرستید (مثلاً <code>20</code>):",
        "ton": "قیمت پایه محصول را به <b>تون (TON)</b> بفرستید (مثلاً <code>1.5</code>):",
    }
    await message.answer(f"➕ <b>گام ۵ از ۸:</b> {prompts[pricing_type]}", reply_markup=get_cancel_keyboard())


@router.message(AdminProductStates.waiting_price_value, F.text, IsAdminFilter())
async def handle_prod_price_value(message: Message, state: FSMContext) -> None:
    if not message.text:
        return
    raw = message.text.strip().replace(",", "")
    try:
        value = float(raw)
        if value <= 0:
            raise ValueError
    except ValueError:
        await message.answer("⚠️ لطفاً فقط یک عدد مثبت معتبر ارسال کنید.")
        return
    await state.update_data(price_value=value)
    await state.set_state(AdminProductStates.waiting_product_type)
    await message.answer("➕ <b>گام ۶ از ۸:</b> نوع محصول را انتخاب کنید:", reply_markup=get_admin_pick_product_type_keyboard())


@router.message(AdminProductStates.waiting_product_type, F.text, IsAdminFilter())
async def handle_prod_pick_ptype(message: Message, state: FSMContext) -> None:
    if not message.text:
        return
    ptype = PRODUCT_TYPE_CHOICE_MAP.get(message.text.strip())
    if not ptype:
        await message.answer("لطفاً یکی از گزینه‌های پایین را انتخاب کنید.")
        return
    await state.update_data(product_type=ptype)
    await state.set_state(AdminProductStates.waiting_required_input)
    await message.answer(
        "➕ <b>گام ۷ از ۸:</b> چه اطلاعاتی از مشتری در هنگام خرید گرفته شود؟",
        reply_markup=get_admin_pick_required_input_keyboard(),
    )


@router.message(AdminProductStates.waiting_required_input, F.text, IsAdminFilter())
async def handle_prod_pick_req(message: Message, state: FSMContext) -> None:
    if not message.text:
        return
    req = REQ_INPUT_CHOICE_MAP.get(message.text.strip())
    if not req:
        await message.answer("لطفاً یکی از گزینه‌های پایین را انتخاب کنید.")
        return
    await state.update_data(requires_input=req)
    await state.set_state(AdminProductStates.waiting_delivery_mode)
    await message.answer(
        "➕ <b>گام ۸ از ۸:</b> حالت تحویل محصول پس از تأیید سفارش چیست؟",
        reply_markup=get_admin_pick_delivery_mode_keyboard(),
    )


async def _commit_new_product(message: Message, state: FSMContext, db: Database, delivery_value: int | None) -> None:
    data = await state.get_data()
    pricing_type = data["pricing_type"]
    price_val = float(data["price_value"])

    product = await db.create_product(
        category_id=int(data["category_id"]),
        name=str(data["name"]),
        description=str(data["description"]),
        price_toman=int(price_val) if pricing_type == "fixed" else 0,
        product_type=ProductType(str(data["product_type"])),
        requires_input=str(data["requires_input"]),
        base_price_usd=price_val if pricing_type == "usd" else None,
        base_price_ton=price_val if pricing_type == "ton" else None,
        delivery_mode=DeliveryMode(str(data["delivery_mode"])),
        delivery_value=delivery_value,
    )
    await _show_prod_detail(message, state, db, product, prefix="✅ <b>محصول جدید با موفقیت ثبت شد!</b>")


@router.message(AdminProductStates.waiting_delivery_mode, F.text, IsAdminFilter())
async def handle_prod_pick_dmode(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text:
        return
    dmode = DELIVERY_MODE_CHOICE_MAP.get(message.text.strip())
    if not dmode:
        await message.answer("لطفاً یکی از حالت‌های پایین را انتخاب کنید.")
        return
    await state.update_data(delivery_mode=dmode)
    if dmode == DeliveryMode.API_FRAGMENT.value:
        await state.set_state(AdminProductStates.waiting_delivery_value)
        await message.answer(
            "🔢 مقدار تحویل API را وارد کنید:\n"
            "• برای استارز: تعداد استارز (مثلاً <code>100</code> یا <code>500</code>)\n"
            "• برای تلگرام پرمیوم: تعداد ماه (<code>3</code>، <code>6</code> یا <code>12</code>)",
            reply_markup=get_cancel_keyboard(),
        )
        return
    await _commit_new_product(message, state, db, delivery_value=None)


@router.message(AdminProductStates.waiting_delivery_value, F.text, IsAdminFilter())
async def handle_prod_delivery_value(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text or not message.text.strip().isdigit():
        await message.answer("⚠️ لطفاً یک عدد صحیح مثبت وارد کنید (مثل 100 یا 3).")
        return
    val = int(message.text.strip())
    if val <= 0:
        await message.answer("⚠️ مقدار باید بزرگ‌تر از صفر باشد.")
        return
    await _commit_new_product(message, state, db, delivery_value=val)


# ---------- مدیریت انبار خودکار (Bulk Auto-Stock) ----------

@router.message(AdminMenuStates.home, F.text == BTN_ADM_STOCK, IsAdminFilter())
async def handle_stock_list(message: Message, state: FSMContext, db: Database) -> None:
    products = await db.get_all_products(delivery_mode=DeliveryMode.AUTO_STOCK)
    if not products:
        await message.answer(
            "📥 <b>مدیریت انبار (موجودی اکانت)</b>\n\n"
            "فعلاً هیچ محصولی روی حالت «⚡ تحویل آنی از انبار» تنظیم نشده است.\n"
            "از بخش «محصولات و دسته‌ها» حالت تحویل محصول مورد نظر را تغییر دهید.",
            reply_markup=get_admin_back_home_keyboard(),
        )
        return
    stock_map = await db.get_stock_counts_map()
    markup, prod_map = get_admin_stock_keyboard(products, stock_map)
    await state.set_state(AdminMenuStates.stock_list)
    await state.update_data(adm_stock_map=prod_map)
    await message.answer(
        "📥 <b>مدیریت انبار خودکار</b>\n\n"
        "یک محصول را از پایین انتخاب کنید تا اکانت‌ها یا کدهای جدید را به‌صورت دسته‌جمعی (هر خط یک مورد) وارد کنید 👇",
        reply_markup=markup,
    )


@router.message(AdminMenuStates.stock_list, F.text, IsAdminFilter())
async def handle_stock_pick(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text:
        return
    data = await state.get_data()
    prod_map: dict[str, int] = data.get("adm_stock_map") or {}
    prod_id = prod_map.get(message.text.strip())
    if not prod_id:
        await message.answer("لطفاً یکی از محصولات پایین را انتخاب کنید.")
        return
    product = await db.get_product(int(prod_id))
    if product is None:
        return
    qty = await db.get_available_stock_count(product.id)
    await state.set_state(AdminStockStates.waiting_bulk_items)
    await state.update_data(stock_product_id=product.id)
    await message.answer(
        f"📥 <b>شارژ انبار محصول: {escape_html(product.name)}</b>\n"
        f"موجودی فعلی: <b>{to_persian_digits(qty)} عدد</b>\n\n"
        "اکانت‌ها یا کدها را در یک پیام ارسال کنید (<b>هر خط یک آیتم</b>):\n"
        "<code>user1@mail.com:pass1\nuser2@mail.com:pass2</code>",
        reply_markup=get_cancel_keyboard(),
    )


@router.message(AdminStockStates.waiting_bulk_items, F.text == BTN_CANCEL, IsAdminFilter())
async def handle_stock_cancel(message: Message, state: FSMContext) -> None:
    await state.set_state(AdminMenuStates.home)
    await message.answer("↩️ عملیات شارژ انبار لغو شد.", reply_markup=get_admin_back_home_keyboard())


@router.message(AdminStockStates.waiting_bulk_items, F.text, IsAdminFilter())
async def handle_stock_bulk_items(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text:
        return
    data = await state.get_data()
    product_id = int(data.get("stock_product_id", 0) or 0)
    added_count = await db.add_bulk_stock_items(product_id, message.text.splitlines())
    await state.set_state(AdminMenuStates.home)
    if added_count == 0:
        await message.answer("⚠️ هیچ خط معتبری برای افزودن پیدا نشد.", reply_markup=get_admin_back_home_keyboard())
        return
    new_qty = await db.get_available_stock_count(product_id)
    product = await db.get_product(product_id)
    prod_name = escape_html(product.name) if product else ""
    await message.answer(
        f"✅ تعداد <b>{to_persian_digits(added_count)} آیتم</b> جدید به انبار <b>{prod_name}</b> اضافه شد.\n"
        f"📦 موجودی کل قابل فروش اکنون: <b>{to_persian_digits(new_qty)} عدد</b>",
        reply_markup=get_admin_back_home_keyboard(),
    )
