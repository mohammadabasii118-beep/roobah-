"""مدیریت دسته‌بندی‌ها، محصولات (قیمت ثابت/USD/TON و حالت تحویل) و انبار خودکار (Bulk Stock)."""

from __future__ import annotations

from aiogram import F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.filters import StateFilter
from aiogram.fsm.context import FSMContext
from aiogram.types import CallbackQuery, Message

from database.db import Database
from database.models import DeliveryMode, Product, ProductType
from filters.admin import IsAdminFilter
from keyboards.inline import (
    AdminCatCB,
    AdminCB,
    AdminPickCB,
    AdminProdCB,
    AdminStockCB,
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
)
from states import AdminCategoryStates, AdminProductStates, AdminStockStates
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


# ---------- منوی کاتالوگ ----------

@router.callback_query(AdminCB.filter(F.action == "catalog"), IsAdminFilter(), StateFilter("*"))
async def cb_admin_catalog(callback: CallbackQuery, state: FSMContext) -> None:
    await state.clear()
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.edit_text(
            "📦 <b>مدیریت محصولات و دسته‌بندی‌ها</b>\n\nیکی از گزینه‌ها را انتخاب کنید:",
            reply_markup=get_admin_catalog_menu_keyboard(),
        )


# ---------- مدیریت دسته‌بندی‌ها ----------

@router.callback_query(AdminCatCB.filter(F.action == "list"), IsAdminFilter())
async def cb_cat_list(callback: CallbackQuery, db: Database) -> None:
    cats = await db.get_all_categories()
    await callback.answer()
    if not isinstance(callback.message, Message):
        return
    text = "📁 <b>فهرست دسته‌بندی‌ها</b>\nبرای تغییر وضعیت یا حذف، روی دسته بزنید:"
    if not cats:
        text = "هنوز هیچ دسته‌بندی ثبت نشده است."
    await callback.message.edit_text(text, reply_markup=get_admin_categories_keyboard(cats))


@router.callback_query(AdminCatCB.filter(F.action == "add"), IsAdminFilter())
async def cb_cat_add_start(callback: CallbackQuery, state: FSMContext) -> None:
    await state.set_state(AdminCategoryStates.waiting_name)
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.answer("➕ نام دسته‌بندی جدید را ارسال کنید (یا /admin برای انصراف):")


@router.message(AdminCategoryStates.waiting_name, IsAdminFilter(), F.text)
async def handle_cat_add_name(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text or len(message.text.strip()) < 2:
        await message.answer("⚠️ نام دسته‌بندی حداقل باید ۲ کاراکتر باشد.")
        return
    cat = await db.create_category(message.text.strip())
    await state.clear()
    await message.answer(
        f"✅ دسته‌بندی <b>{escape_html(cat.name)}</b> با موفقیت ایجاد شد.",
        reply_markup=get_admin_catalog_menu_keyboard(),
    )


@router.callback_query(AdminCatCB.filter(F.action == "view"), IsAdminFilter())
async def cb_cat_view(callback: CallbackQuery, callback_data: AdminCatCB, db: Database) -> None:
    cat = await db.get_category(callback_data.category_id)
    if cat is None:
        await callback.answer("دسته‌بندی پیدا نشد.", show_alert=True)
        return
    products = await db.get_products_by_category(cat.id, include_inactive=True)
    status = "🟢 فعال" if cat.is_active else "🔴 غیرفعال"
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.edit_text(
            f"📁 <b>{escape_html(cat.name)}</b>\n"
            f"وضعیت: {status}\n"
            f"تعداد محصولات: {to_persian_digits(len(products))} مورد",
            reply_markup=get_admin_category_detail_keyboard(cat),
        )


@router.callback_query(AdminCatCB.filter(F.action == "toggle"), IsAdminFilter())
async def cb_cat_toggle(callback: CallbackQuery, callback_data: AdminCatCB, db: Database) -> None:
    cat = await db.toggle_category_active(callback_data.category_id)
    if cat is None:
        await callback.answer("دسته‌بندی پیدا نشد.", show_alert=True)
        return
    products = await db.get_products_by_category(cat.id, include_inactive=True)
    status = "فعال" if cat.is_active else "غیرفعال"
    await callback.answer(f"دسته‌بندی {status} شد.")
    if isinstance(callback.message, Message):
        await callback.message.edit_text(
            f"📁 <b>{escape_html(cat.name)}</b>\n"
            f"وضعیت: {'🟢 فعال' if cat.is_active else '🔴 غیرفعال'}\n"
            f"تعداد محصولات: {to_persian_digits(len(products))} مورد",
            reply_markup=get_admin_category_detail_keyboard(cat),
        )


@router.callback_query(AdminCatCB.filter(F.action == "delete"), IsAdminFilter())
async def cb_cat_delete(callback: CallbackQuery, callback_data: AdminCatCB, db: Database) -> None:
    ok, msg = await db.delete_category(callback_data.category_id)
    await callback.answer(msg, show_alert=True)
    if ok and isinstance(callback.message, Message):
        cats = await db.get_all_categories()
        await callback.message.edit_text(
            "📁 <b>فهرست دسته‌بندی‌ها</b>",
            reply_markup=get_admin_categories_keyboard(cats),
        )


# ---------- مدیریت محصولات ----------

@router.callback_query(AdminProdCB.filter(F.action == "list"), IsAdminFilter())
async def cb_prod_list(callback: CallbackQuery, db: Database) -> None:
    products = await db.get_all_products()
    await callback.answer()
    if not isinstance(callback.message, Message):
        return
    text = "🛍 <b>فهرست محصولات فروشگاه</b>\nبرای ویرایش، تغییر حالت تحویل یا حذف، روی محصول بزنید:"
    if not products:
        text = "هنوز محصولی ثبت نشده است."
    await callback.message.edit_text(text, reply_markup=get_admin_products_keyboard(products))


@router.callback_query(AdminProdCB.filter(F.action == "view"), IsAdminFilter())
async def cb_prod_view(callback: CallbackQuery, callback_data: AdminProdCB, db: Database) -> None:
    product = await db.get_product(callback_data.product_id)
    if product is None:
        await callback.answer("محصول پیدا نشد.", show_alert=True)
        return
    cat = await db.get_category(product.category_id)
    stock_qty = await db.get_available_stock_count(product.id) if product.delivery_mode == DeliveryMode.AUTO_STOCK else None
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.edit_text(
            _format_admin_product_detail(product, cat.name if cat else "نامشخص", stock_qty),
            reply_markup=get_admin_product_detail_keyboard(product),
        )


@router.callback_query(AdminProdCB.filter(F.action == "toggle"), IsAdminFilter())
async def cb_prod_toggle(callback: CallbackQuery, callback_data: AdminProdCB, db: Database) -> None:
    product = await db.toggle_product_active(callback_data.product_id)
    if product is None:
        await callback.answer("محصول پیدا نشد.", show_alert=True)
        return
    cat = await db.get_category(product.category_id)
    stock_qty = await db.get_available_stock_count(product.id) if product.delivery_mode == DeliveryMode.AUTO_STOCK else None
    await callback.answer("وضعیت محصول تغییر کرد.")
    if isinstance(callback.message, Message):
        try:
            await callback.message.edit_text(
                _format_admin_product_detail(product, cat.name if cat else "نامشخص", stock_qty),
                reply_markup=get_admin_product_detail_keyboard(product),
            )
        except TelegramBadRequest:
            pass


@router.callback_query(AdminProdCB.filter(F.action == "delete"), IsAdminFilter())
async def cb_prod_delete(callback: CallbackQuery, callback_data: AdminProdCB, db: Database) -> None:
    ok, msg = await db.delete_product(callback_data.product_id)
    await callback.answer(msg, show_alert=True)
    if ok and isinstance(callback.message, Message):
        products = await db.get_all_products()
        await callback.message.edit_text(
            "🛍 <b>فهرست محصولات فروشگاه</b>",
            reply_markup=get_admin_products_keyboard(products),
        )


# ---------- ویرایش سریع نام / توضیحات / قیمت / حالت تحویل ----------

@router.callback_query(AdminProdCB.filter(F.action == "edit_name"), IsAdminFilter())
async def cb_prod_edit_name(callback: CallbackQuery, callback_data: AdminProdCB, state: FSMContext) -> None:
    await state.set_state(AdminProductStates.waiting_edit_value)
    await state.update_data(edit_product_id=callback_data.product_id, edit_field="name")
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.answer("✏️ نام جدید محصول را ارسال کنید (یا /admin برای انصراف):")


@router.callback_query(AdminProdCB.filter(F.action == "edit_desc"), IsAdminFilter())
async def cb_prod_edit_desc(callback: CallbackQuery, callback_data: AdminProdCB, state: FSMContext) -> None:
    await state.set_state(AdminProductStates.waiting_edit_value)
    await state.update_data(edit_product_id=callback_data.product_id, edit_field="description")
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.answer("📝 توضیحات جدید محصول را ارسال کنید:")


@router.callback_query(AdminProdCB.filter(F.action == "edit_price"), IsAdminFilter())
async def cb_prod_edit_price(callback: CallbackQuery, callback_data: AdminProdCB, state: FSMContext) -> None:
    await state.set_state(AdminProductStates.waiting_edit_value)
    await state.update_data(edit_product_id=callback_data.product_id, edit_field="price")
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.answer(
            "💰 قیمت جدید محصول را با یکی از این قالب‌ها بفرستید:\n"
            "• ثابت به تومان: <code>250000</code>\n"
            "• دلاری خودکار: <code>20 usd</code>\n"
            "• تونی خودکار: <code>1.5 ton</code>"
        )


@router.callback_query(AdminProdCB.filter(F.action == "edit_mode"), IsAdminFilter())
async def cb_prod_edit_mode(callback: CallbackQuery, callback_data: AdminProdCB, state: FSMContext) -> None:
    await state.update_data(edit_product_id=callback_data.product_id)
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.edit_text(
            "🚚 حالت تحویل جدید را برای این محصول انتخاب کنید:",
            reply_markup=get_admin_pick_delivery_mode_keyboard(prefix_action="edit_dmode"),
        )


@router.callback_query(AdminPickCB.filter(F.kind == "edit_dmode"), IsAdminFilter())
async def cb_prod_apply_edit_mode(
    callback: CallbackQuery,
    callback_data: AdminPickCB,
    state: FSMContext,
    db: Database,
) -> None:
    data = await state.get_data()
    product_id = int(data.get("edit_product_id", 0) or 0)
    await state.clear()
    if product_id <= 0:
        await callback.answer("محصول پیدا نشد.", show_alert=True)
        return
    product = await db.update_product_field(product_id, "delivery_mode", callback_data.value)
    if product is None:
        await callback.answer("محصول پیدا نشد.", show_alert=True)
        return
    cat = await db.get_category(product.category_id)
    stock_qty = await db.get_available_stock_count(product.id) if product.delivery_mode == DeliveryMode.AUTO_STOCK else None
    await callback.answer("حالت تحویل با موفقیت تغییر کرد.")
    if isinstance(callback.message, Message):
        await callback.message.edit_text(
            _format_admin_product_detail(product, cat.name if cat else "نامشخص", stock_qty),
            reply_markup=get_admin_product_detail_keyboard(product),
        )


@router.message(AdminProductStates.waiting_edit_value, IsAdminFilter(), F.text)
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

    await state.clear()
    if product is None:
        await message.answer("محصول پیدا نشد.")
        return

    cat = await db.get_category(product.category_id)
    stock_qty = await db.get_available_stock_count(product.id) if product.delivery_mode == DeliveryMode.AUTO_STOCK else None
    await message.answer(
        "✅ تغییرات با موفقیت ذخیره شد.\n\n"
        + _format_admin_product_detail(product, cat.name if cat else "نامشخص", stock_qty),
        reply_markup=get_admin_product_detail_keyboard(product),
    )


# ---------- ویزارد گام‌به‌گام افزودن محصول جدید ----------

@router.callback_query(AdminProdCB.filter(F.action == "add"), IsAdminFilter())
async def cb_prod_add_start(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    cats = await db.get_all_categories()
    if not cats:
        await callback.answer("ابتدا حداقل یک دسته‌بندی ایجاد کنید.", show_alert=True)
        return
    await state.clear()
    await state.set_state(AdminProductStates.waiting_category)
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.edit_text(
            "➕ <b>افزودن محصول جدید (گام ۱ از ۸)</b>\nدسته‌بندی محصول را انتخاب کنید:",
            reply_markup=get_admin_pick_category_keyboard(cats),
        )


@router.callback_query(AdminProductStates.waiting_category, AdminPickCB.filter(F.kind == "cat"), IsAdminFilter())
async def cb_prod_pick_cat(callback: CallbackQuery, callback_data: AdminPickCB, state: FSMContext) -> None:
    await state.update_data(category_id=int(callback_data.value))
    await state.set_state(AdminProductStates.waiting_name)
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.answer("➕ <b>گام ۲ از ۸:</b> نام محصول را ارسال کنید:")


@router.message(AdminProductStates.waiting_name, IsAdminFilter(), F.text)
async def handle_prod_name(message: Message, state: FSMContext) -> None:
    if not message.text or len(message.text.strip()) < 2:
        await message.answer("⚠️ نام محصول حداقل باید ۲ کاراکتر باشد.")
        return
    await state.update_data(name=message.text.strip())
    await state.set_state(AdminProductStates.waiting_description)
    await message.answer("➕ <b>گام ۳ از ۸:</b> توضیحات کامل محصول را ارسال کنید:")


@router.message(AdminProductStates.waiting_description, IsAdminFilter(), F.text)
async def handle_prod_desc(message: Message, state: FSMContext) -> None:
    if not message.text or len(message.text.strip()) < 3:
        await message.answer("⚠️ لطفاً توضیحات محصول را ارسال کنید.")
        return
    await state.update_data(description=message.text.strip())
    await state.set_state(AdminProductStates.waiting_pricing_type)
    await message.answer(
        "➕ <b>گام ۴ از ۸:</b> نوع قیمت‌گذاری را انتخاب کنید:",
        reply_markup=get_admin_pick_pricing_keyboard(),
    )


@router.callback_query(AdminProductStates.waiting_pricing_type, AdminPickCB.filter(F.kind == "pricing"), IsAdminFilter())
async def cb_prod_pick_pricing(callback: CallbackQuery, callback_data: AdminPickCB, state: FSMContext) -> None:
    pricing_type = callback_data.value
    await state.update_data(pricing_type=pricing_type)
    await state.set_state(AdminProductStates.waiting_price_value)
    await callback.answer()
    prompts = {
        "fixed": "مبلغ ثابت محصول را به <b>تومان</b> بفرستید (مثلاً <code>250000</code>):",
        "usd": "قیمت پایه محصول را به <b>دلار (USD)</b> بفرستید (مثلاً <code>20</code>):",
        "ton": "قیمت پایه محصول را به <b>تون (TON)</b> بفرستید (مثلاً <code>1.5</code>):",
    }
    if isinstance(callback.message, Message):
        await callback.message.answer(f"➕ <b>گام ۵ از ۸:</b> {prompts[pricing_type]}")


@router.message(AdminProductStates.waiting_price_value, IsAdminFilter(), F.text)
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
    await message.answer(
        "➕ <b>گام ۶ از ۸:</b> نوع محصول را انتخاب کنید:",
        reply_markup=get_admin_pick_product_type_keyboard(),
    )


@router.callback_query(AdminProductStates.waiting_product_type, AdminPickCB.filter(F.kind == "ptype"), IsAdminFilter())
async def cb_prod_pick_ptype(callback: CallbackQuery, callback_data: AdminPickCB, state: FSMContext) -> None:
    await state.update_data(product_type=callback_data.value)
    await state.set_state(AdminProductStates.waiting_required_input)
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.answer(
            "➕ <b>گام ۷ از ۸:</b> چه اطلاعاتی از مشتری در هنگام خرید گرفته شود؟",
            reply_markup=get_admin_pick_required_input_keyboard(),
        )


@router.callback_query(AdminProductStates.waiting_required_input, AdminPickCB.filter(F.kind == "req"), IsAdminFilter())
async def cb_prod_pick_req(callback: CallbackQuery, callback_data: AdminPickCB, state: FSMContext) -> None:
    await state.update_data(requires_input=callback_data.value)
    await state.set_state(AdminProductStates.waiting_delivery_mode)
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.answer(
            "➕ <b>گام ۸ از ۸:</b> حالت تحویل محصول پس از تأیید سفارش چیست؟",
            reply_markup=get_admin_pick_delivery_mode_keyboard(prefix_action="dmode"),
        )


async def _commit_new_product(message_or_cb_msg: Message, state: FSMContext, db: Database, delivery_value: int | None) -> None:
    data = await state.get_data()
    pricing_type = data["pricing_type"]
    price_val = float(data["price_value"])

    base_usd = price_val if pricing_type == "usd" else None
    base_ton = price_val if pricing_type == "ton" else None
    fixed_toman = int(price_val) if pricing_type == "fixed" else 0

    product = await db.create_product(
        category_id=int(data["category_id"]),
        name=str(data["name"]),
        description=str(data["description"]),
        price_toman=fixed_toman,
        product_type=ProductType(str(data["product_type"])),
        requires_input=str(data["requires_input"]),
        base_price_usd=base_usd,
        base_price_ton=base_ton,
        delivery_mode=DeliveryMode(str(data["delivery_mode"])),
        delivery_value=delivery_value,
    )
    await state.clear()
    cat = await db.get_category(product.category_id)
    stock_qty = 0 if product.delivery_mode == DeliveryMode.AUTO_STOCK else None
    await message_or_cb_msg.answer(
        "✅ <b>محصول جدید با موفقیت ثبت شد!</b>\n\n"
        + _format_admin_product_detail(product, cat.name if cat else "نامشخص", stock_qty),
        reply_markup=get_admin_product_detail_keyboard(product),
    )


@router.callback_query(AdminProductStates.waiting_delivery_mode, AdminPickCB.filter(F.kind == "dmode"), IsAdminFilter())
async def cb_prod_pick_dmode(
    callback: CallbackQuery,
    callback_data: AdminPickCB,
    state: FSMContext,
    db: Database,
) -> None:
    delivery_mode = callback_data.value
    await state.update_data(delivery_mode=delivery_mode)
    await callback.answer()
    if not isinstance(callback.message, Message):
        return

    if delivery_mode == DeliveryMode.API_FRAGMENT.value:
        await state.set_state(AdminProductStates.waiting_delivery_value)
        await callback.message.answer(
            "🔢 مقدار تحویل API را وارد کنید:\n"
            "• برای استارز: تعداد استارز (مثلاً <code>100</code> یا <code>500</code>)\n"
            "• برای تلگرام پرمیوم: تعداد ماه (<code>3</code>، <code>6</code> یا <code>12</code>)"
        )
        return

    await _commit_new_product(callback.message, state, db, delivery_value=None)


@router.message(AdminProductStates.waiting_delivery_value, IsAdminFilter(), F.text)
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

@router.callback_query(AdminCB.filter(F.action == "stock"), IsAdminFilter(), StateFilter("*"))
async def cb_stock_list(callback: CallbackQuery, state: FSMContext, db: Database) -> None:
    await state.clear()
    products = await db.get_all_products(delivery_mode=DeliveryMode.AUTO_STOCK)
    stock_map = await db.get_stock_counts_map()
    await callback.answer()
    if not isinstance(callback.message, Message):
        return

    if not products:
        await callback.message.edit_text(
            "📥 <b>مدیریت انبار (موجودی اکانت)</b>\n\n"
            "فعلاً هیچ محصولی روی حالت «⚡ تحویل آنی از انبار» تنظیم نشده است.\n"
            "از بخش «محصولات و دسته‌ها» حالت تحویل محصول مورد نظر را تغییر دهید.",
            reply_markup=get_admin_back_home_keyboard(),
        )
        return

    await callback.message.edit_text(
        "📥 <b>مدیریت انبار خودکار</b>\n\n"
        "روی هر محصول بزنید تا اکانت‌ها یا کدهای جدید را به‌صورت دسته‌جمعی (هر خط یک مورد) وارد کنید:",
        reply_markup=get_admin_stock_keyboard(products, stock_map),
    )


@router.callback_query(AdminStockCB.filter(F.action == "add"), IsAdminFilter())
async def cb_stock_add_start(
    callback: CallbackQuery,
    callback_data: AdminStockCB,
    state: FSMContext,
    db: Database,
) -> None:
    product = await db.get_product(callback_data.product_id)
    if product is None:
        await callback.answer("محصول پیدا نشد.", show_alert=True)
        return
    current_qty = await db.get_available_stock_count(product.id)
    await state.set_state(AdminStockStates.waiting_bulk_items)
    await state.update_data(stock_product_id=product.id)
    await callback.answer()
    if isinstance(callback.message, Message):
        await callback.message.answer(
            f"📥 <b>شارژ انبار محصول: {escape_html(product.name)}</b>\n"
            f"موجودی فعلی: <b>{to_persian_digits(current_qty)} عدد</b>\n\n"
            "اکانت‌ها یا کدها را در یک پیام ارسال کنید (<b>هر خط یک آیتم</b>):\n"
            "<code>user1@mail.com:pass1\nuser2@mail.com:pass2</code>\n\n"
            "<i>(برای انصراف /admin را بزنید.)</i>"
        )


@router.message(AdminStockStates.waiting_bulk_items, IsAdminFilter(), F.text)
async def handle_stock_bulk_items(message: Message, state: FSMContext, db: Database) -> None:
    if not message.text:
        return
    data = await state.get_data()
    product_id = int(data.get("stock_product_id", 0) or 0)
    lines = message.text.splitlines()
    added_count = await db.add_bulk_stock_items(product_id, lines)
    await state.clear()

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
