"""Keyword-based candidate retrieval using the Kroger Products API.

This is the baseline retrieval stage. It deliberately does not rank or
filter candidates: those responsibilities belong to later pipeline stages.
"""

from typing import Any

from pydantic import BaseModel, Field

from agent.schemas import ShoppingItem, ShoppingPlan
from app.kroger_client import KrogerClient
from app.product_utils import normalize_product


class CandidateSet(BaseModel):
    """The candidate pool found for one requested shopping item."""

    requested_item: str
    retrieval_query: str
    candidates: list[dict[str, Any]] = Field(default_factory=list)


def retrieve_item_candidates(
    item: ShoppingItem,
    kroger: KrogerClient,
    location_id: str,
    limit: int = 20,
) -> CandidateSet:
    """Search Kroger for one item, normalize results, and remove duplicates."""
    if not 1 <= limit <= 50:
        raise ValueError("limit must be between 1 and 50")
    if not location_id.strip():
        raise ValueError("location_id must not be empty")

    # Name-only keyword retrieval is our baseline. We can later compare
    # it against LLM-generated search_queries using Recall@K.
    query = item.name.strip()
    if not query:
        raise ValueError("Shopping item name must not be empty")

    response = kroger.search_products(
        term=query,
        location_id=location_id,
        limit=limit,
    )
    products = response.get("data") or []
    candidates = []
    seen_ids = set()

    for product in products:
        normalized = normalize_product(product)
        # Prefer the stable Kroger product ID; fall back to UPC if needed.
        key = normalized.get("product_id") or normalized.get("upc")
        if key and key in seen_ids:
            continue
        if key:
            seen_ids.add(key)
        candidates.append(normalized)

    return CandidateSet(
        requested_item=item.name,
        retrieval_query=query,
        candidates=candidates,
    )


def retrieve_candidates(
    plan: ShoppingPlan,
    kroger: KrogerClient,
    location_id: str,
    limit_per_item: int = 20,
) -> list[CandidateSet]:
    """Collect an independent candidate pool for each ShoppingPlan item."""
    return [
        retrieve_item_candidates(
            item=item,
            kroger=kroger,
            location_id=location_id,
            limit=limit_per_item,
        )
        for item in plan.items
    ]
