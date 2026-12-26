from datetime import datetime
from pydantic import BaseModel, Field


class DishItem(BaseModel):
    id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    price: int
    prep_minutes: int
    rating: float
    estimated_eta_minutes: int


class RestaurantSummary(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    description: str
    rating: float
    open_hours: str
    is_open: bool
    price_band: int
    distance_km: float
    estimated_eta_minutes: int
    matching_dishes: list[DishItem] = Field(default_factory=list)


class MenuResponse(BaseModel):
    restaurant: RestaurantSummary
    dishes: list[DishItem]


class AddToCartRequest(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=50)
    special_instructions: str | None = Field(default=None, max_length=255)


class UpdateCartItemRequest(BaseModel):
    quantity: int = Field(..., ge=0, le=50)


class CartItemView(BaseModel):
    dish_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int
    allergens: list[str]
    unit_price: int
    quantity: int
    line_total: int
    special_instructions: str | None = None


class CartResponse(BaseModel):
    restaurant_id: str | None
    restaurant_name: str | None
    items: list[CartItemView]
    subtotal: int
    item_count: int


class PreviewOrderResponse(BaseModel):
    confirmation_id: str
    expires_at: datetime
    restaurant_id: str
    restaurant_name: str
    items: list[CartItemView]
    subtotal: int
    total_amount: int
    eta_minutes: int
    delivery_address: str
    requires_high_value_confirm: bool
    high_value_message: str | None = None


class PlaceOrderRequest(BaseModel):
    confirmation_id: str
    high_value_confirmed: bool = False
    delivery_address: str | None = Field(default=None, max_length=255)


class OrderResponse(BaseModel):
    id: str
    restaurant_id: str
    restaurant_name: str | None = None
    status: str
    total_amount: int
    eta_minutes: int
    delivery_address: str
    items: list[dict]
    placed_at: datetime
    cancelled_at: datetime | None = None
