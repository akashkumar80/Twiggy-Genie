from datetime import datetime, timedelta, timezone
import hashlib
import json
import uuid
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.entities import (
    Cart,
    CartItem,
    Dish,
    Order,
    OrderConfirmation,
    Restaurant,
    User,
)
from app.schemas.commerce import (
    CartItemView,
    CartResponse,
    DishItem,
    MenuResponse,
    OrderResponse,
    PreviewOrderResponse,
    RestaurantSummary,
)
from app.services.guardrails import (
    check_allergens_allowed,
    check_diet_allowed,
    check_restaurant_open,
    compute_eta_minutes,
    haversine_km,
    requires_high_value_confirmation,
    sanitize_untrusted_text,
    validate_dish_for_user,
)

CONFIRMATION_TTL_MINUTES = 5

ORDER_STAGES = [
    (0, "PLACED"),
    (15, "ACCEPTED"),
    (45, "PREPARING"),
    (120, "OUT_FOR_DELIVERY"),
    (180, "DELIVERED"),
]


class CommerceError(Exception):
    def __init__(self, message: str, status_code: int = 400):
        super().__init__(message)
        self.message = message
        self.status_code = status_code


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ensure_aware(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


def _dish_to_schema(dish: Dish, eta_minutes: int) -> DishItem:
    return DishItem(
        id=dish.id,
        restaurant_id=dish.restaurant_id,
        name=dish.name,
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        spice_level=dish.spice_level,
        allergens=dish.allergens or [],
        price=dish.price,
        prep_minutes=dish.prep_minutes,
        rating=dish.rating,
        estimated_eta_minutes=eta_minutes,
    )


def _restaurant_to_summary(
    restaurant: Restaurant,
    user: User,
    matching_dishes: list[DishItem] | None = None,
) -> RestaurantSummary:
    dist_km = round(haversine_km(user.lat, user.lng, restaurant.lat, restaurant.lng), 2)
    eta = compute_eta_minutes(user.lat, user.lng, restaurant.lat, restaurant.lng, prep_minutes=15)
    return RestaurantSummary(
        id=restaurant.id,
        name=restaurant.name,
        city=restaurant.city,
        cuisine=restaurant.cuisine,
        description=sanitize_untrusted_text(restaurant.description),
        rating=restaurant.rating,
        open_hours=restaurant.open_hours,
        is_open=restaurant.is_open,
        price_band=restaurant.price_band,
        distance_km=dist_km,
        estimated_eta_minutes=eta,
        matching_dishes=matching_dishes or [],
    )


async def _get_or_create_cart(db: AsyncSession, user: User) -> Cart:
    stmt = (
        select(Cart)
        .where(Cart.user_id == user.id)
        .options(selectinload(Cart.items).selectinload(CartItem.dish))
    )
    cart = await db.scalar(stmt)
    if cart is None:
        cart = Cart(user_id=user.id)
        db.add(cart)
        await db.flush()
        cart = await db.scalar(stmt)
    return cart


def _cart_hash(restaurant_id: str, items: list[CartItem]) -> str:
    payload = {
        "restaurant_id": restaurant_id,
        "items": sorted([(item.dish_id, item.quantity) for item in items]),
    }
    raw = json.dumps(payload, separators=(",", ":"), sort_keys=True)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _build_cart_response(cart: Cart, restaurant_name: str | None) -> CartResponse:
    views: list[CartItemView] = []
    subtotal = 0
    total_qty = 0
    for item in cart.items:
        line_total = item.dish.price * item.quantity
        subtotal += line_total
        total_qty += item.quantity
        views.append(
            CartItemView(
                dish_id=item.dish_id,
                name=item.dish.name,
                veg_type=item.dish.veg_type,
                jain_friendly=item.dish.jain_friendly,
                spice_level=item.dish.spice_level,
                allergens=item.dish.allergens or [],
                unit_price=item.dish.price,
                quantity=item.quantity,
                line_total=line_total,
                special_instructions=item.special_instructions,
            )
        )
    return CartResponse(
        restaurant_id=cart.restaurant_id,
        restaurant_name=restaurant_name,
        items=views,
        subtotal=subtotal,
        item_count=total_qty,
    )


async def search_restaurants(
    db: AsyncSession,
    user: User,
    query: str | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    only_open: bool = True,
    respect_user_constraints: bool = True,
    limit: int = 10,
) -> list[RestaurantSummary]:
    target_city = (city or user.city).strip()
    stmt = select(Restaurant).options(selectinload(Restaurant.dishes))
    if target_city:
        stmt = stmt.where(Restaurant.city.ilike(target_city))
    if cuisine:
        stmt = stmt.where(Restaurant.cuisine.ilike(f"%{cuisine.strip()}%"))
    if min_rating is not None:
        stmt = stmt.where(Restaurant.rating >= min_rating)
    if only_open:
        stmt = stmt.where(Restaurant.is_open.is_(True))

    restaurants = (await db.scalars(stmt)).all()
    q_lower = query.strip().lower() if query else None

    results: list[RestaurantSummary] = []
    for r in restaurants:
        matching_dishes: list[DishItem] = []
        for d in r.dishes:
            if respect_user_constraints:
                ok_diet, _ = check_diet_allowed(user.diet, d)
                ok_allergen, _ = check_allergens_allowed(user.allergens or [], d)
                if not (ok_diet and ok_allergen):
                    continue
            if max_price is not None and d.price > max_price:
                continue
            if min_spice is not None and d.spice_level < min_spice:
                continue
            if max_spice is not None and d.spice_level > max_spice:
                continue

            eta = compute_eta_minutes(user.lat, user.lng, r.lat, r.lng, prep_minutes=d.prep_minutes)
            if max_eta_minutes is not None and eta > max_eta_minutes:
                continue

            if q_lower:
                rest_match = q_lower in r.name.lower() or q_lower in r.cuisine.lower()
                dish_match = q_lower in d.name.lower()
                if not (rest_match or dish_match):
                    continue

            matching_dishes.append(_dish_to_schema(d, eta))

        if matching_dishes:
            matching_dishes.sort(key=lambda x: (-x.rating, x.price))
            summary = _restaurant_to_summary(r, user, matching_dishes=matching_dishes[:6])
            results.append(summary)

    results.sort(key=lambda x: (-x.rating, x.estimated_eta_minutes))
    return results[:limit]


async def get_menu(
    db: AsyncSession,
    user: User,
    restaurant_id: str,
    query: str | None = None,
    max_price: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    safe_only: bool = True,
) -> MenuResponse:
    stmt = (
        select(Restaurant)
        .where(Restaurant.id == restaurant_id.strip())
        .options(selectinload(Restaurant.dishes))
    )
    restaurant = await db.scalar(stmt)
    if restaurant is None:
        raise CommerceError(f"Restaurant '{restaurant_id}' not found.", status_code=404)

    q_lower = query.strip().lower() if query else None
    dishes_out: list[DishItem] = []
    for d in restaurant.dishes:
        if safe_only:
            ok_diet, _ = check_diet_allowed(user.diet, d)
            ok_allergen, _ = check_allergens_allowed(user.allergens or [], d)
            if not (ok_diet and ok_allergen):
                continue
        if max_price is not None and d.price > max_price:
            continue
        if min_spice is not None and d.spice_level < min_spice:
            continue
        if max_spice is not None and d.spice_level > max_spice:
            continue
        if q_lower and q_lower not in d.name.lower():
            continue

        eta = compute_eta_minutes(user.lat, user.lng, restaurant.lat, restaurant.lng, d.prep_minutes)
        dishes_out.append(_dish_to_schema(d, eta))

    dishes_out.sort(key=lambda x: (-x.rating, x.price))
    return MenuResponse(
        restaurant=_restaurant_to_summary(restaurant, user),
        dishes=dishes_out,
    )


async def view_cart(db: AsyncSession, user: User) -> CartResponse:
    cart = await _get_or_create_cart(db, user)
    restaurant_name = None
    if cart.restaurant_id:
        rest = await db.get(Restaurant, cart.restaurant_id)
        restaurant_name = rest.name if rest else None
    return _build_cart_response(cart, restaurant_name)


async def add_to_cart(
    db: AsyncSession,
    user: User,
    dish_id: str,
    quantity: int = 1,
    special_instructions: str | None = None,
) -> CartResponse:
    dish = await db.get(Dish, dish_id.strip())
    if dish is None:
        raise CommerceError(f"Dish '{dish_id}' not found.", status_code=404)

    restaurant = await db.get(Restaurant, dish.restaurant_id)
    if restaurant is None:
        raise CommerceError("Restaurant for dish not found.", status_code=404)

    ok, err = validate_dish_for_user(user, restaurant, dish)
    if not ok:
        raise CommerceError(err or "Dish blocked by safety guardrails.", status_code=400)

    cart = await _get_or_create_cart(db, user)
    if cart.restaurant_id and cart.restaurant_id != restaurant.id and cart.items:
        await db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
        cart.items.clear()

    cart.restaurant_id = restaurant.id
    existing_item = next((i for i in cart.items if i.dish_id == dish.id), None)
    if existing_item:
        existing_item.quantity += quantity
        if special_instructions is not None:
            existing_item.special_instructions = special_instructions
    else:
        db.add(
            CartItem(
                cart_id=cart.id,
                dish_id=dish.id,
                quantity=quantity,
                special_instructions=special_instructions,
            )
        )

    await db.commit()
    return await view_cart(db, user)


async def update_cart_item(
    db: AsyncSession,
    user: User,
    dish_id: str,
    quantity: int,
) -> CartResponse:
    if quantity > 50:
        raise CommerceError("Quantity cannot exceed 50 per item.", status_code=400)
    cart = await _get_or_create_cart(db, user)
    item = next((i for i in cart.items if i.dish_id == dish_id.strip()), None)
    if item is None:
        raise CommerceError(f"Dish '{dish_id}' is not in your cart.", status_code=404)

    if quantity <= 0:
        await db.delete(item)
        if len(cart.items) <= 1:
            cart.restaurant_id = None
    else:
        item.quantity = quantity

    await db.commit()
    return await view_cart(db, user)


async def clear_cart(db: AsyncSession, user: User) -> CartResponse:
    cart = await _get_or_create_cart(db, user)
    await db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    cart.restaurant_id = None
    await db.commit()
    return await view_cart(db, user)


async def preview_order(db: AsyncSession, user: User) -> PreviewOrderResponse:
    cart = await _get_or_create_cart(db, user)
    if not cart.items or not cart.restaurant_id:
        raise CommerceError("Your cart is empty. Add items before previewing an order.", status_code=400)

    restaurant = await db.get(Restaurant, cart.restaurant_id)
    if restaurant is None:
        raise CommerceError("Cart restaurant not found.", status_code=404)

    ok, err = check_restaurant_open(restaurant)
    if not ok:
        raise CommerceError(err or "Restaurant is closed.", status_code=400)

    max_prep = 15
    for item in cart.items:
        ok, err = validate_dish_for_user(user, restaurant, item.dish)
        if not ok:
            raise CommerceError(err or "Cart contains a restricted dish.", status_code=400)
        max_prep = max(max_prep, item.dish.prep_minutes)

    cart_view = _build_cart_response(cart, restaurant.name)
    total_amount = cart_view.subtotal
    eta_minutes = compute_eta_minutes(user.lat, user.lng, restaurant.lat, restaurant.lng, max_prep)
    high_value = requires_high_value_confirmation(total_amount)
    expires_at = _utcnow() + timedelta(minutes=CONFIRMATION_TTL_MINUTES)

    confirmation = OrderConfirmation(
        user_id=user.id,
        cart_hash=_cart_hash(restaurant.id, cart.items),
        total_amount=total_amount,
        requires_high_value_confirm=high_value,
        expires_at=expires_at,
        used=False,
    )
    db.add(confirmation)
    await db.commit()
    await db.refresh(confirmation)

    return PreviewOrderResponse(
        confirmation_id=confirmation.id,
        expires_at=confirmation.expires_at,
        restaurant_id=restaurant.id,
        restaurant_name=restaurant.name,
        items=cart_view.items,
        subtotal=cart_view.subtotal,
        total_amount=total_amount,
        eta_minutes=eta_minutes,
        delivery_address=user.address,
        requires_high_value_confirm=high_value,
        high_value_message=(
            f"This order totals ₹{total_amount} (above ₹2,000). Please explicitly confirm before placing."
            if high_value
            else None
        ),
    )


async def place_order(
    db: AsyncSession,
    user: User,
    confirmation_id: str,
    high_value_confirmed: bool = False,
    delivery_address: str | None = None,
) -> OrderResponse:
    conf = await db.get(OrderConfirmation, confirmation_id.strip())
    if conf is None or conf.user_id != user.id:
        raise CommerceError("Invalid confirmation_id. Call preview_order first.", status_code=400)
    if conf.used:
        raise CommerceError("This confirmation_id has already been used.", status_code=400)
    if _ensure_aware(conf.expires_at) <= _utcnow():
        raise CommerceError("This confirmation_id has expired. Call preview_order again.", status_code=400)

    cart = await _get_or_create_cart(db, user)
    if not cart.items or not cart.restaurant_id:
        raise CommerceError("Your cart is empty.", status_code=400)

    if _cart_hash(cart.restaurant_id, cart.items) != conf.cart_hash:
        raise CommerceError("Cart changed since preview_order. Call preview_order again.", status_code=400)

    restaurant = await db.get(Restaurant, cart.restaurant_id)
    if restaurant is None:
        raise CommerceError("Restaurant not found.", status_code=404)

    ok, err = check_restaurant_open(restaurant)
    if not ok:
        raise CommerceError(err or "Restaurant is closed.", status_code=400)

    max_prep = 15
    items_snapshot: list[dict] = []
    total_amount = 0
    for item in cart.items:
        ok, err = validate_dish_for_user(user, restaurant, item.dish)
        if not ok:
            raise CommerceError(err or "Cart item violates safety guardrails.", status_code=400)
        line_total = item.dish.price * item.quantity
        total_amount += line_total
        max_prep = max(max_prep, item.dish.prep_minutes)
        items_snapshot.append(
            {
                "dish_id": item.dish_id,
                "name": item.dish.name,
                "price": item.dish.price,
                "quantity": item.quantity,
                "veg_type": item.dish.veg_type,
                "allergens": item.dish.allergens or [],
            }
        )

    if requires_high_value_confirmation(total_amount) and not high_value_confirmed:
        raise CommerceError(
            f"Order total ₹{total_amount} exceeds ₹2,000. Explicit high_value_confirmed=true is required.",
            status_code=400,
        )

    eta_minutes = compute_eta_minutes(user.lat, user.lng, restaurant.lat, restaurant.lng, max_prep)
    order_id = f"ORD-{uuid.uuid4().hex[:8].upper()}"

    # Atomically claim the confirmation_id to prevent concurrent double-order race conditions
    claim_stmt = (
        update(OrderConfirmation)
        .where(
            OrderConfirmation.id == conf.id,
            OrderConfirmation.user_id == user.id,
            OrderConfirmation.used.is_(False),
        )
        .values(used=True)
    )
    claim_res = await db.execute(claim_stmt)
    if claim_res.rowcount != 1:
        raise CommerceError("This confirmation_id has already been used.", status_code=400)

    order = Order(
        id=order_id,
        user_id=user.id,
        restaurant_id=restaurant.id,
        status="PLACED",
        total_amount=total_amount,
        eta_minutes=eta_minutes,
        delivery_address=(delivery_address or user.address).strip(),
        items_json=items_snapshot,
        placed_at=_utcnow(),
    )
    db.add(order)
    await db.execute(delete(CartItem).where(CartItem.cart_id == cart.id))
    cart.restaurant_id = None
    await db.commit()
    await db.refresh(order)

    return OrderResponse(
        id=order.id,
        restaurant_id=order.restaurant_id,
        restaurant_name=restaurant.name,
        status=order.status,
        total_amount=order.total_amount,
        eta_minutes=order.eta_minutes,
        delivery_address=order.delivery_address,
        items=order.items_json,
        placed_at=order.placed_at,
        cancelled_at=order.cancelled_at,
    )


def compute_simulated_status(order: Order) -> str:
    """Deterministic order lifecycle simulator driven by elapsed time since placed_at."""
    if order.status == "CANCELLED":
        return "CANCELLED"
    elapsed = (_utcnow() - _ensure_aware(order.placed_at)).total_seconds()
    current = "PLACED"
    for threshold_sec, stage in ORDER_STAGES:
        if elapsed >= threshold_sec:
            current = stage
    return current


async def track_order(db: AsyncSession, user: User, order_id: str) -> OrderResponse:
    order = await db.get(Order, order_id.strip())
    if order is None or order.user_id != user.id:
        raise CommerceError(f"Order '{order_id}' not found.", status_code=404)

    sim_status = compute_simulated_status(order)
    if sim_status != order.status:
        order.status = sim_status
        await db.commit()
        await db.refresh(order)

    rest = await db.get(Restaurant, order.restaurant_id)
    return OrderResponse(
        id=order.id,
        restaurant_id=order.restaurant_id,
        restaurant_name=rest.name if rest else None,
        status=order.status,
        total_amount=order.total_amount,
        eta_minutes=order.eta_minutes,
        delivery_address=order.delivery_address,
        items=order.items_json,
        placed_at=order.placed_at,
        cancelled_at=order.cancelled_at,
    )


async def list_orders(db: AsyncSession, user: User, limit: int = 10) -> list[OrderResponse]:
    stmt = (
        select(Order)
        .where(Order.user_id == user.id)
        .order_by(Order.placed_at.desc())
        .limit(limit)
    )
    orders = (await db.scalars(stmt)).all()
    results: list[OrderResponse] = []
    dirty = False
    for order in orders:
        sim_status = compute_simulated_status(order)
        if sim_status != order.status:
            order.status = sim_status
            dirty = True
        rest = await db.get(Restaurant, order.restaurant_id)
        results.append(
            OrderResponse(
                id=order.id,
                restaurant_id=order.restaurant_id,
                restaurant_name=rest.name if rest else None,
                status=order.status,
                total_amount=order.total_amount,
                eta_minutes=order.eta_minutes,
                delivery_address=order.delivery_address,
                items=order.items_json,
                placed_at=order.placed_at,
                cancelled_at=order.cancelled_at,
            )
        )
    if dirty:
        await db.commit()
    return results


async def cancel_order(db: AsyncSession, user: User, order_id: str) -> OrderResponse:
    order = await db.get(Order, order_id.strip())
    if order is None or order.user_id != user.id:
        raise CommerceError(f"Order '{order_id}' not found.", status_code=404)

    current = compute_simulated_status(order)
    if current == "CANCELLED":
        raise CommerceError("Order is already cancelled.", status_code=400)
    if current in ("OUT_FOR_DELIVERY", "DELIVERED"):
        raise CommerceError(f"Cannot cancel order once it is {current}.", status_code=400)

    order.status = "CANCELLED"
    order.cancelled_at = _utcnow()
    await db.commit()
    await db.refresh(order)

    rest = await db.get(Restaurant, order.restaurant_id)
    return OrderResponse(
        id=order.id,
        restaurant_id=order.restaurant_id,
        restaurant_name=rest.name if rest else None,
        status=order.status,
        total_amount=order.total_amount,
        eta_minutes=order.eta_minutes,
        delivery_address=order.delivery_address,
        items=order.items_json,
        placed_at=order.placed_at,
        cancelled_at=order.cancelled_at,
    )
