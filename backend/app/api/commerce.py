import asyncio
import json
from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db, get_session_factory
from app.core.security import get_current_user
from app.models.entities import User
from app.schemas.commerce import (
    AddToCartRequest,
    CartResponse,
    MenuResponse,
    OrderResponse,
    PlaceOrderRequest,
    PreviewOrderResponse,
    RestaurantSummary,
    UpdateCartItemRequest,
)
from app.services import commerce

router = APIRouter(prefix="/api", tags=["commerce"])


def _handle_commerce_error(exc: commerce.CommerceError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.message)


@router.get("/restaurants", response_model=list[RestaurantSummary])
async def search_restaurants_endpoint(
    query: str | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    max_price: int | None = Query(default=None, ge=1),
    min_rating: float | None = Query(default=None, ge=0, le=5),
    max_eta_minutes: int | None = Query(default=None, ge=1),
    min_spice: int | None = Query(default=None, ge=1, le=5),
    max_spice: int | None = Query(default=None, ge=1, le=5),
    only_open: bool = True,
    limit: int = Query(default=10, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await commerce.search_restaurants(
        db=db,
        user=current_user,
        query=query,
        city=city,
        cuisine=cuisine,
        max_price=max_price,
        min_rating=min_rating,
        max_eta_minutes=max_eta_minutes,
        min_spice=min_spice,
        max_spice=max_spice,
        only_open=only_open,
        limit=limit,
    )


@router.get("/restaurants/{restaurant_id}/menu", response_model=MenuResponse)
async def get_menu_endpoint(
    restaurant_id: str,
    query: str | None = None,
    max_price: int | None = Query(default=None, ge=1),
    min_spice: int | None = Query(default=None, ge=1, le=5),
    max_spice: int | None = Query(default=None, ge=1, le=5),
    safe_only: bool = True,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await commerce.get_menu(
            db=db,
            user=current_user,
            restaurant_id=restaurant_id,
            query=query,
            max_price=max_price,
            min_spice=min_spice,
            max_spice=max_spice,
            safe_only=safe_only,
        )
    except commerce.CommerceError as exc:
        raise _handle_commerce_error(exc) from exc


@router.get("/cart", response_model=CartResponse)
async def view_cart_endpoint(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await commerce.view_cart(db=db, user=current_user)


@router.post("/cart/items", response_model=CartResponse)
async def add_to_cart_endpoint(
    payload: AddToCartRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await commerce.add_to_cart(
            db=db,
            user=current_user,
            dish_id=payload.dish_id,
            quantity=payload.quantity,
            special_instructions=payload.special_instructions,
        )
    except commerce.CommerceError as exc:
        raise _handle_commerce_error(exc) from exc


@router.patch("/cart/items/{dish_id}", response_model=CartResponse)
async def update_cart_item_endpoint(
    dish_id: str,
    payload: UpdateCartItemRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await commerce.update_cart_item(
            db=db,
            user=current_user,
            dish_id=dish_id,
            quantity=payload.quantity,
        )
    except commerce.CommerceError as exc:
        raise _handle_commerce_error(exc) from exc


@router.delete("/cart", response_model=CartResponse)
async def clear_cart_endpoint(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await commerce.clear_cart(db=db, user=current_user)


@router.post("/orders/preview", response_model=PreviewOrderResponse)
async def preview_order_endpoint(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await commerce.preview_order(db=db, user=current_user)
    except commerce.CommerceError as exc:
        raise _handle_commerce_error(exc) from exc


@router.post("/orders", response_model=OrderResponse)
async def place_order_endpoint(
    payload: PlaceOrderRequest,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await commerce.place_order(
            db=db,
            user=current_user,
            confirmation_id=payload.confirmation_id,
            high_value_confirmed=payload.high_value_confirmed,
            delivery_address=payload.delivery_address,
        )
    except commerce.CommerceError as exc:
        raise _handle_commerce_error(exc) from exc


@router.get("/orders", response_model=list[OrderResponse])
async def list_orders_endpoint(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await commerce.list_orders(db=db, user=current_user)


@router.get("/orders/{order_id}", response_model=OrderResponse)
async def track_order_endpoint(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await commerce.track_order(db=db, user=current_user, order_id=order_id)
    except commerce.CommerceError as exc:
        raise _handle_commerce_error(exc) from exc


@router.post("/orders/{order_id}/cancel", response_model=OrderResponse)
async def cancel_order_endpoint(
    order_id: str,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        return await commerce.cancel_order(db=db, user=current_user, order_id=order_id)
    except commerce.CommerceError as exc:
        raise _handle_commerce_error(exc) from exc


@router.get("/orders/{order_id}/stream")
async def stream_order_status(
    order_id: str,
    current_user: User = Depends(get_current_user),
):
    """SSE stream pushing live order status transitions to the client."""
    try:
        async with get_session_factory()() as db:
            initial = await commerce.track_order(db=db, user=current_user, order_id=order_id)
    except commerce.CommerceError as exc:
        raise _handle_commerce_error(exc) from exc

    async def event_generator():
        last_status = None
        current_order = initial
        while True:
            if current_order.status != last_status:
                last_status = current_order.status
                yield f"data: {json.dumps(current_order.model_dump(mode='json'))}\n\n"
            if current_order.status in ("DELIVERED", "CANCELLED"):
                break
            await asyncio.sleep(5)
            async with get_session_factory()() as poll_db:
                current_order = await commerce.track_order(db=poll_db, user=current_user, order_id=order_id)

    return StreamingResponse(event_generator(), media_type="text/event-stream")
