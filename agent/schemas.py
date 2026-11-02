from pydantic import BaseModel, Field
from typing import Optional


class ShoppingItem(BaseModel):
    name: str
    quantity: int = Field(default=1, ge=1)
    search_queries: list[str] = Field(default_factory=list)


class ShoppingPlan(BaseModel):
    goal: str
    servings: Optional[int] = Field(default=None, ge=1)
    budget: Optional[float] = Field(default=None, ge=0)

    exclude_items: list[str] = Field(default_factory=list)
    preferences: list[str] = Field(default_factory=list)

    items: list[ShoppingItem]