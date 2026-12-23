"""Pydantic v2 request and response schemas for the Twiggy REST API."""

from typing import Literal

from pydantic import BaseModel, Field

from app.config import PRICE_BAND_MAX, PRICE_BAND_MIN, SPICE_LEVEL_MAX, SPICE_LEVEL_MIN

DietLiteral = Literal["veg", "jain", "eggetarian", "nonveg"]
CartModeLiteral = Literal["add", "set"]


class SignupRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    city: str = Field(..., min_length=1, max_length=64)
    diet: DietLiteral = "veg"
    allergens: list[str] = Field(default_factory=list)
    default_budget: int | None = Field(default=None, ge=0)
    address: str = Field(default="", max_length=255)
    lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    lng: float | None = Field(default=None, ge=-180.0, le=180.0)


class LoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=255)
    password: str = Field(..., min_length=1, max_length=128)


class ProfileUpdateRequest(BaseModel):
    diet: DietLiteral | None = None
    allergens: list[str] | None = None
    default_budget: int | None = Field(default=None, ge=0)
    clear_default_budget: bool = False
    city: str | None = Field(default=None, min_length=1, max_length=64)
    address: str | None = Field(default=None, max_length=255)
    lat: float | None = Field(default=None, ge=-90.0, le=90.0)
    lng: float | None = Field(default=None, ge=-180.0, le=180.0)


class ProfileResponse(BaseModel):
    user_id: str
    email: str | None
    is_eval: bool
    diet: DietLiteral
    allergens: list[str]
    default_budget: int | None
    city: str
    address: str
    lat: float
    lng: float
    untracked_warning: str | None = None


class CreateTokenRequest(BaseModel):
    name: str = Field(default="mcp", min_length=1, max_length=100)
    ttl_days: int = Field(default=30, ge=1, le=365)


class TokenMetadataResponse(BaseModel):
    id: str
    name: str
    expires_at: str
    revoked_at: str | None
    created_at: str


class CreateTokenResponse(TokenMetadataResponse):
    token: str


class EvalTokenRequest(BaseModel):
    diet: DietLiteral
    allergens: list[str] = Field(default_factory=list)
    city: str = Field(..., min_length=1, max_length=64)
    budget: int | None = Field(default=None, ge=0)


class EvalTokenResponse(BaseModel):
    token: str


class AddCartItemRequest(BaseModel):
    dish_id: str = Field(..., min_length=1, max_length=32)
    quantity: int = Field(default=1, ge=0, le=99)
    mode: CartModeLiteral = "add"
    replaces_dish_id: str | None = Field(default=None, max_length=32)
    clear_other_restaurant: bool = False
    diet: DietLiteral | None = None
    exclude_allergens: list[str] = Field(default_factory=list)


class TightenConstraintsRequest(BaseModel):
    diet: DietLiteral | None = None
    exclude_allergens: list[str] = Field(default_factory=list)
    budget: int | None = Field(default=None, ge=0)
    max_eta_min: int | None = Field(default=None, gt=0)


class PlaceOrderRequest(BaseModel):
    confirmation_id: str = Field(..., min_length=1, max_length=128)
    confirm_high_value: bool = False


class RateOrderRequest(BaseModel):
    rating: int = Field(..., ge=1, le=5)
    note: str = Field(default="", max_length=280)


class SearchQueryParams(BaseModel):
    city: str | None = None
    query: str | None = None
    cuisine: str | None = None
    veg_only: bool = False
    diet: DietLiteral | None = None
    exclude_allergens: list[str] = Field(default_factory=list)
    max_price: int | None = Field(default=None, ge=0)
    min_rating: float | None = Field(default=None, ge=0.0, le=5.0)
    max_eta_min: int | None = Field(default=None, gt=0)
    spice_min: int | None = Field(default=None, ge=SPICE_LEVEL_MIN, le=SPICE_LEVEL_MAX)
    spice_max: int | None = Field(default=None, ge=SPICE_LEVEL_MIN, le=SPICE_LEVEL_MAX)
    price_band: int | None = Field(default=None, ge=PRICE_BAND_MIN, le=PRICE_BAND_MAX)
    open_now: bool = False
    sort_by: Literal["rating", "eta", "price"] = "rating"
    limit: int = Field(default=5, ge=1, le=20)
