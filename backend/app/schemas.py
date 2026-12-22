import re
from datetime import datetime
from decimal import Decimal
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints, model_validator

Money = Annotated[Decimal, Field(gt=0, max_digits=12, decimal_places=2)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]
ListingType = Literal["fixed", "auction", "auction_buy_now"]
Sort = Literal["newest", "price_asc", "price_desc", "ending_soon", "relevance"]


class Input(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Login(Input):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class Signup(Login):
    name: Text = Field(max_length=80)
    password: str = Field(min_length=10, max_length=128)


class ProductInput(Input):
    title: Text
    description: str = Field(min_length=1, max_length=4000)
    category: Text
    tags: list[Text] = Field(default_factory=list, max_length=12)
    specs: dict[Text, Text] = Field(default_factory=dict, max_length=20)
    images: list[str] = Field(default_factory=list, max_length=6)
    listing_type: ListingType
    price: Money | None = None
    buy_now_price: Money | None = None
    starting_price: Money | None = None
    reserve_price: Money | None = None
    minimum_increment: Money | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    stock: int = Field(default=1, ge=0, le=10_000)

    @model_validator(mode="after")
    def validate_listing(self):
        if any(not re.fullmatch(r"/products/[a-zA-Z0-9_-]+\.(png|jpg|webp|jpeg)", path) for path in self.images):
            raise ValueError("Use local image paths such as /products/12-0.png.")
        timing = (self.starts_at, self.ends_at)
        auction_terms = (*timing, self.starting_price, self.reserve_price, self.minimum_increment)
        if self.listing_type == "fixed":
            if not self.price or self.buy_now_price or any(value is not None for value in auction_terms):
                raise ValueError("Fixed-price listings need a price and no auction terms.")
            return self
        if self.price or self.stock != 1 or not all((*timing, self.starting_price, self.minimum_increment)):
            raise ValueError("Auctions need start/end times, a starting price, increment and one unit.")
        if any(value.utcoffset() is None for value in timing) or self.ends_at <= self.starts_at:
            raise ValueError("Auction times must include a time zone and end after the start.")
        if self.reserve_price is not None and self.reserve_price < self.starting_price:
            raise ValueError("Reserve must be at least the starting price.")
        if self.listing_type == "auction_buy_now":
            if self.buy_now_price is None or self.buy_now_price < (self.reserve_price or self.starting_price):
                raise ValueError("Buy-now price must be at least the reserve or starting price.")
        elif self.buy_now_price:
            raise ValueError("Choose the Auction + Buy Now listing type.")
        return self


class BidInput(Input):
    amount: Money
    request_id: UUID


class CartInput(Input):
    product_id: int = Field(gt=0)
    quantity: int = Field(ge=1, le=99)


class Quantity(Input):
    quantity: int = Field(ge=1, le=99)


class PaymentInput(Input):
    request_id: UUID
    confirmed: Literal[True]
    expected_total: Annotated[Decimal, Field(gt=0, max_digits=16, decimal_places=2)]


class SearchInput(Input):
    query: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=300)]


class SearchFilters(Input):
    keywords: str = Field(default="", max_length=200)
    category: Text | None = None
    brand: Text | None = None
    min_price: Money | None = None
    max_price: Money | None = None
    listing_types: list[ListingType] = Field(default_factory=list, max_length=3)
    sort: Sort = "relevance"

    @model_validator(mode="after")
    def validate_range(self):
        if self.min_price and self.max_price and self.min_price > self.max_price:
            raise ValueError("Minimum price exceeds maximum price.")
        return self


class DraftInput(Input):
    notes: Annotated[str, StringConstraints(strip_whitespace=True, min_length=5, max_length=2500)]


class ListingDraft(Input):
    title: Text
    description: str = Field(min_length=1, max_length=4000)
    category: Text
    tags: list[Text] = Field(max_length=12)
    specs: dict[Text, Text] = Field(max_length=20)
