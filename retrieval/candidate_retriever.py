"""Multi-query Kroger retrieval with deduplication and fair candidate merging.

The LLM generates searches; Kroger is still the sole product data source.
No inferred user requirement is treated as a verified product constraint.
"""
from typing import Any

from pydantic import BaseModel, Field

from agent.schemas import ShoppingItem, ShoppingPlan
from app.kroger_client import KrogerClient
from app.product_utils import normalize_product

MAX_QUERIES = 4  # item name plus up to three LLM-generated alternatives


class CandidateSet(BaseModel):
    requested_item: str
    retrieval_query: str  # primary query; backward-compatible with older callers
    search_queries_used: list[str] = Field(default_factory=list)
    ranking_text: str | None = None
    candidates: list[dict[str, Any]] = Field(default_factory=list)


def build_search_queries(item: ShoppingItem) -> list[str]:
    """Use the item name plus up to 3 unique, safe, concise query alternatives."""
    seen: set[str] = set()
    result: list[str] = []
    for candidate in [item.name, *item.search_queries]:
        query = " ".join(candidate.split())
        if not query or len(query) > 100:
            continue
        key = query.casefold()
        if key not in seen:
            seen.add(key)
            result.append(query)
        if len(result) == MAX_QUERIES:
            break
    if not result:
        raise ValueError("Shopping item needs a non-empty name or search query")
    return result


def retrieve_item_candidates(
    item: ShoppingItem,
    kroger: KrogerClient,
    location_id: str,
    limit: int = 50,
    preferences: list[str] | None = None,
) -> CandidateSet:
    """Retrieve up to limit UNIQUE products, round-robin across Kroger searches.

    Each query fetches up to limit products, but the merged pool never exceeds
    limit. Round-robin prevents the first query from monopolizing the pool.
    """
    if not 1 <= limit <= 50:
        raise ValueError("limit must be between 1 and 50")
    if not location_id.strip():
        raise ValueError("location_id must not be empty")

    queries = build_search_queries(item)
    pools: list[list[dict[str, Any]]] = []
    for query in queries:
        response = kroger.search_products(
            term=query, location_id=location_id, limit=limit
        )
        pools.append(response.get("data") or [])

    candidates: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    max_depth = max((len(pool) for pool in pools), default=0)
    for depth in range(max_depth):
        for pool in pools:
            if depth >= len(pool):
                continue
            normalized = normalize_product(pool[depth])
            key = normalized.get("product_id") or normalized.get("upc")
            if key and str(key) in seen_ids:
                continue
            if key:
                seen_ids.add(str(key))
            candidates.append(normalized)
            if len(candidates) >= limit:
                break
        if len(candidates) >= limit:
            break

    # Use the intended use case in semantic ranking, not just a generic
    # catalog item name. Global preferences supplement the item-specific intent.
    ranking_parts = [item.intent or item.name]
    if preferences:
        ranking_parts.append("Preferences: " + ", ".join(preferences))
    ranking_text = ". ".join(p for p in ranking_parts if p)

    return CandidateSet(
        requested_item=item.name,
        retrieval_query=queries[0],
        search_queries_used=queries,
        ranking_text=ranking_text,
        candidates=candidates,
    )


def retrieve_candidates(
    plan: ShoppingPlan,
    kroger: KrogerClient,
    location_id: str,
    limit_per_item: int = 50,
) -> list[CandidateSet]:
    return [
        retrieve_item_candidates(
            item=item,
            kroger=kroger,
            location_id=location_id,
            limit=limit_per_item,
            preferences=plan.preferences,
        )
        for item in plan.items
    ]
