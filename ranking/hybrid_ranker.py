
"""Reciprocal Rank Fusion of Kroger and semantic rankings."""

from ranking.semantic_ranker import (
    RankedCandidateSet,
    RankedProduct,
)
from retrieval.candidate_retriever import CandidateSet


def product_key(product: dict) -> str:
    key = product.get("product_id") or product.get("upc")

    if not key:
        raise ValueError(
            "Hybrid ranking requires a product ID or UPC"
        )

    return str(key)


def reciprocal_rank_fusion(
    candidate_set: CandidateSet,
    semantic_result: RankedCandidateSet,
    k: int = 60,
) -> RankedCandidateSet:
    if k <= 0:
        raise ValueError("k must be positive")

    # RRF must receive every semantic candidate, not only top 10.
    original = candidate_set.candidates

    original_keys = [
        product_key(product) for product in original
    ]

    semantic_keys = [
        product_key(item.product)
        for item in semantic_result.ranked_products
    ]

    if (
        len(set(original_keys)) != len(original_keys)
        or len(set(semantic_keys)) != len(semantic_keys)
        or set(original_keys) != set(semantic_keys)
    ):
        raise ValueError(
            "Kroger and semantic rankings must contain "
            "the same unique candidate products"
        )

    kroger_ranks = {
        key: rank
        for rank, key in enumerate(original_keys, start=1)
    }

    semantic_ranks = {
        key: rank
        for rank, key in enumerate(semantic_keys, start=1)
    }

    fused_scores = {}

    for key in original_keys:
        fused_scores[key] = (
            1.0 / (k + kroger_ranks[key])
            + 1.0 / (k + semantic_ranks[key])
        )

    # Stable sorting preserves Kroger's order for tied scores.
    fused_products = sorted(
        original,
        key=lambda p: -fused_scores[product_key(p)],
    )

    return RankedCandidateSet(
        requested_item=candidate_set.requested_item,
        retrieval_query=candidate_set.retrieval_query,
        ranked_products=[
            RankedProduct(
                rank=index,
                score=fused_scores[product_key(product)],
                product=product,
            )
            for index, product in enumerate(
                fused_products, start=1
            )
        ],
    )
