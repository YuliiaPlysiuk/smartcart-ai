from pydantic import BaseModel, Field
from typing import Optional
from typing import Literal


class ShoppingItem(BaseModel):
    name: str
    quantity: float | None = Field(default=None, gt=0)
    unit: str | None = None
    source: Literal["explicit", "inferred"]
    search_queries: list[str] = Field(default_factory=list)


class ShoppingPlan(BaseModel):
    goal: str
    servings: Optional[int] = Field(default=None, ge=1)
    assumed_servings: Optional[int] = Field(default=None, ge=1)
    
    ingredients_inferred: bool = False
    
    budget: Optional[float] = Field(default=None, ge=0)

    exclude_items: list[str] = Field(default_factory=list)
    preferences: list[str] = Field(default_factory=list)

    items: list[ShoppingItem]