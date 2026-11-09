from pydantic import BaseModel, Field
from typing import Optional, Literal


class ShoppingItem(BaseModel):
    name: str
    quantity: float | None = Field(default=None, gt=0)
    unit: str | None = None
    source: Literal["explicit", "inferred"]
    # Short store-search phrases; not product identifiers or verified facts.
    search_queries: list[str] = Field(default_factory=list)
    # Natural-language product purpose for semantic ranking (optional).
    # E.g. "plant-based milk that works well for frothing in coffee".
    intent: str | None = None


class ShoppingPlan(BaseModel):
    goal: str
    servings: Optional[int] = Field(default=None, ge=1)
    assumed_servings: Optional[int] = Field(default=None, ge=1)
    ingredients_inferred: bool = False
    budget: Optional[float] = Field(default=None, ge=0)
    exclude_items: list[str] = Field(default_factory=list)
    preferences: list[str] = Field(default_factory=list)
    items: list[ShoppingItem]
