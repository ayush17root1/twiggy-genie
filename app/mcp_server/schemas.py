"""Typed Pydantic output models for the 8 Twiggy MCP tools."""

from pydantic import BaseModel, Field


class DishOut(BaseModel):
    dish_id: str
    restaurant_id: str
    name: str
    veg_type: str
    jain_friendly: bool
    spice_level: int = Field(..., ge=0, le=5)
    allergens: list[str] | None = None
    price: int = Field(..., ge=0)
    prep_minutes: int = Field(..., ge=0)
    rating: float = Field(..., ge=0.0, le=5.0)
    eta_minutes: int | None = None


class RestaurantInfoOut(BaseModel):
    id: str
    name: str
    city: str
    cuisine: str
    lat: float | None = None
    lng: float | None = None
    rating: float
    open_hours: str
    is_open: bool
    price_band: int = Field(..., ge=1, le=3)
    distance_km: float | None = None
    eta_minutes: int | None = None


class RestaurantSummaryOut(RestaurantInfoOut):
    dishes: list[DishOut] = Field(default_factory=list)
    matching_safe_dish_count: int = 0


class SearchRestaurantsOut(BaseModel):
    restaurants: list[RestaurantSummaryOut]
    total_found: int
    effective_diet: str
    excluded_allergens: list[str]
    untracked_warning: str | None = None
    disclaimer: str


class MenuOut(BaseModel):
    restaurant: RestaurantInfoOut
    dishes: list[DishOut]
    hidden_count: int
    effective_diet: str
    excluded_allergens: list[str]
    untracked_warning: str | None = None
    disclaimer: str


class CartItemOut(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int
    veg_type: str
    jain_friendly: bool
    spice_level: int
    prep_minutes: int
    allergens: list[str] | None = None


class EffectiveConstraintsOut(BaseModel):
    diet: str
    allergens: list[str]
    untracked_allergens: list[str]
    budget: int | None = None
    max_eta_min: int | None = None


class CartOut(BaseModel):
    cart_id: str
    version: int
    restaurant: RestaurantInfoOut | None = None
    items: list[CartItemOut]
    item_count: int
    subtotal: int
    delivery_fee: int
    total: int
    eta_minutes: int
    is_open: bool | None = None
    effective_constraints: EffectiveConstraintsOut
    untracked_warning: str | None = None
    disclaimer: str


class PreviewOrderOut(BaseModel):
    confirmation_id: str
    expires_at: str
    cart: CartOut
    subtotal: int
    delivery_fee: int
    total: int
    eta_minutes: int
    requires_high_value_confirmation: bool
    high_value_threshold: int
    within_preferences: bool
    budget_warning: str | None = None
    preference_warnings: list[str]
    untracked_warning: str | None = None
    disclaimer: str
    note: str


class PlaceOrderOut(BaseModel):
    order_id: str
    status: str
    restaurant_id: str
    restaurant_name: str
    subtotal: int
    delivery_fee: int
    total: int
    eta_minutes: int
    placed_at: str


class TimelineStepOut(BaseModel):
    status: str
    at: str
    completed: bool


class OrderItemOut(BaseModel):
    dish_id: str
    name: str
    quantity: int
    unit_price: int
    line_total: int
    veg_type: str
    jain_friendly: bool
    allergens: list[str] | None = None


class TrackOrderOut(BaseModel):
    order_id: str
    restaurant_id: str
    restaurant_name: str
    status: str
    subtotal: int
    delivery_fee: int
    total: int
    eta_minutes: int
    eta_remaining_minutes: int
    delivery_address: str
    placed_at: str
    cancelled_at: str | None = None
    timeline: list[TimelineStepOut]
    items: list[OrderItemOut]


class CancelOrderOut(TrackOrderOut):
    pass
