from contextvars import ContextVar
from typing import Any
from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.core.database import get_session_factory
from app.core.security import decode_access_token, get_user_from_token
from app.services import commerce

_current_bearer_token: ContextVar[str] = ContextVar("mcp_bearer_token", default="")

mcp_server = MCPServer(
    name="Twiggy MCP Server",
    instructions=(
        "Twiggy food delivery MCP tools. Every tool enforces the authenticated user's "
        "dietary restrictions, allergen safety, open-restaurant rules, and two-step "
        "order confirmation (preview_order -> place_order) in code."
    ),
)


async def _get_authenticated_user(db) -> Any:
    token = _current_bearer_token.get()
    if not token:
        raise ValueError("Missing Bearer token.")
    return await get_user_from_token(token, db)


@mcp_server.tool()
async def search_restaurants(
    query: str | None = None,
    city: str | None = None,
    cuisine: str | None = None,
    max_price: int | None = None,
    min_rating: float | None = None,
    max_eta_minutes: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    only_open: bool = True,
    limit: int = 10,
) -> list[dict[str, Any]]:
    """Search Twiggy restaurants and matching dishes filtered by city, cuisine, price, rating, spice level, and delivery ETA."""
    session_factory = get_session_factory()
    async with session_factory() as db:
        user = await _get_authenticated_user(db)
        results = await commerce.search_restaurants(
            db=db,
            user=user,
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
        return [r.model_dump(mode="json") for r in results]


@mcp_server.tool()
async def get_menu(
    restaurant_id: str,
    query: str | None = None,
    max_price: int | None = None,
    min_spice: int | None = None,
    max_spice: int | None = None,
    safe_only: bool = True,
) -> dict[str, Any]:
    """Get a restaurant's menu by restaurant_id (e.g. R001), with optional dish search, price, and spice filters."""
    session_factory = get_session_factory()
    async with session_factory() as db:
        user = await _get_authenticated_user(db)
        try:
            menu = await commerce.get_menu(
                db=db,
                user=user,
                restaurant_id=restaurant_id,
                query=query,
                max_price=max_price,
                min_spice=min_spice,
                max_spice=max_spice,
                safe_only=safe_only,
            )
            return menu.model_dump(mode="json")
        except commerce.CommerceError as exc:
            return {"error": exc.message, "status_code": exc.status_code}


@mcp_server.tool()
async def add_to_cart(
    dish_id: str,
    quantity: int = 1,
    special_instructions: str | None = None,
) -> dict[str, Any]:
    """Add a dish (e.g. D0001) to the user's cart. Enforces allergen, diet, and open-restaurant guardrails in code."""
    if quantity < 1:
        return {"error": "Quantity must be at least 1."}
    session_factory = get_session_factory()
    async with session_factory() as db:
        user = await _get_authenticated_user(db)
        try:
            cart = await commerce.add_to_cart(
                db=db,
                user=user,
                dish_id=dish_id,
                quantity=quantity,
                special_instructions=special_instructions,
            )
            return cart.model_dump(mode="json")
        except commerce.CommerceError as exc:
            return {"error": exc.message, "status_code": exc.status_code}


@mcp_server.tool()
async def view_cart() -> dict[str, Any]:
    """View the authenticated user's current cart items, quantities, and subtotal."""
    session_factory = get_session_factory()
    async with session_factory() as db:
        user = await _get_authenticated_user(db)
        cart = await commerce.view_cart(db=db, user=user)
        return cart.model_dump(mode="json")


@mcp_server.tool()
async def preview_order() -> dict[str, Any]:
    """Preview the current cart order, validate all items, calculate ETA and total, and return a confirmation_id required by place_order."""
    session_factory = get_session_factory()
    async with session_factory() as db:
        user = await _get_authenticated_user(db)
        try:
            preview = await commerce.preview_order(db=db, user=user)
            return preview.model_dump(mode="json")
        except commerce.CommerceError as exc:
            return {"error": exc.message, "status_code": exc.status_code}


@mcp_server.tool()
async def place_order(
    confirmation_id: str,
    high_value_confirmed: bool = False,
    delivery_address: str | None = None,
) -> dict[str, Any]:
    """Place an order using a valid, unexpired confirmation_id from preview_order. Orders above ₹2,000 require high_value_confirmed=True."""
    session_factory = get_session_factory()
    async with session_factory() as db:
        user = await _get_authenticated_user(db)
        try:
            order = await commerce.place_order(
                db=db,
                user=user,
                confirmation_id=confirmation_id,
                high_value_confirmed=high_value_confirmed,
                delivery_address=delivery_address,
            )
            return order.model_dump(mode="json")
        except commerce.CommerceError as exc:
            return {"error": exc.message, "status_code": exc.status_code}


@mcp_server.tool()
async def track_order(order_id: str) -> dict[str, Any]:
    """Track an order's live status (PLACED, ACCEPTED, PREPARING, OUT_FOR_DELIVERY, DELIVERED, or CANCELLED)."""
    session_factory = get_session_factory()
    async with session_factory() as db:
        user = await _get_authenticated_user(db)
        try:
            order = await commerce.track_order(db=db, user=user, order_id=order_id)
            return order.model_dump(mode="json")
        except commerce.CommerceError as exc:
            return {"error": exc.message, "status_code": exc.status_code}


@mcp_server.tool()
async def cancel_order(order_id: str) -> dict[str, Any]:
    """Cancel an order before it goes out for delivery."""
    session_factory = get_session_factory()
    async with session_factory() as db:
        user = await _get_authenticated_user(db)
        try:
            order = await commerce.cancel_order(db=db, user=user, order_id=order_id)
            return order.model_dump(mode="json")
        except commerce.CommerceError as exc:
            return {"error": exc.message, "status_code": exc.status_code}


class MCPBearerAuthMiddleware:
    """ASGI middleware enforcing per-user Bearer token authentication on /mcp."""

    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http":
            headers = {k.decode("latin-1").lower(): v.decode("latin-1") for k, v in scope.get("headers", [])}
            auth_header = headers.get("authorization", "")
            if not auth_header.lower().startswith("bearer "):
                resp = JSONResponse(
                    {"detail": "Missing Bearer token for /mcp"},
                    status_code=401,
                    headers={"WWW-Authenticate": "Bearer"},
                )
                await resp(scope, receive, send)
                return

            token = auth_header.split(" ", 1)[1].strip()
            try:
                decode_access_token(token)
            except Exception:
                resp = JSONResponse(
                    {"detail": "Invalid or expired Bearer token for /mcp"},
                    status_code=401,
                    headers={"WWW-Authenticate": "Bearer"},
                )
                await resp(scope, receive, send)
                return

            ctx_token = _current_bearer_token.set(token)
            try:
                await self.app(scope, receive, send)
            finally:
                _current_bearer_token.reset(ctx_token)
            return

        await self.app(scope, receive, send)


def create_mcp_asgi_app() -> ASGIApp:
    starlette_app = mcp_server.streamable_http_app(
        streamable_http_path="/",
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
    )
    return MCPBearerAuthMiddleware(starlette_app)
