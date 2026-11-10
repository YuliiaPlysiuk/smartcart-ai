"""Backward-compatible schemas for SmartCart AI grocery planning."""
from typing import Literal
from pydantic import BaseModel, Field


class ShoppingContext(BaseModel):
    purpose: str | None = None
    adults: int | None = Field(default=None, ge=0)
    children: int | None = Field(default=None, ge=0)
    days: int | None = Field(default=None, ge=1)
    meals_per_day: int | None = Field(default=None, ge=1)
    refrigeration_available: bool | None = None
    cooking_equipment: list[str] = Field(default_factory=list)
    notes: list[str] = Field(default_factory=list)


class PlannedMeal(BaseModel):
    day: int | None = Field(default=None, ge=1)
    meal_type: str
    dish: str
    servings: int | None = Field(default=None, ge=1)


class ShoppingItem(BaseModel):
    name: str
    quantity: float | None = Field(default=None, gt=0)
    unit: str | None = None
    source: Literal["explicit", "inferred"]
    search_queries: list[str] = Field(default_factory=list)
    intent: str | None = None
    required_attributes: list[str] = Field(default_factory=list)
    usage_notes: str | None = None


class ShoppingPlan(BaseModel):
    goal: str
    servings: int | None = Field(default=None, ge=1)
    assumed_servings: int | None = Field(default=None, ge=1)
    ingredients_inferred: bool = False
    budget: float | None = Field(default=None, ge=0)
    exclude_items: list[str] = Field(default_factory=list)
    preferences: list[str] = Field(default_factory=list)
    items: list[ShoppingItem]
    context: ShoppingContext = Field(default_factory=ShoppingContext)
    meals: list[PlannedMeal] = Field(default_factory=list)
    assumptions: list[str] = Field(default_factory=list)
