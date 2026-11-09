"""Embedding-based semantic reranking of Kroger candidate pools.

Rank against the user's intended product use when available, rather than
just a normalized name. Ranking does NOT verify hard constraints.
"""
from typing import Any

import numpy as np
from pydantic import BaseModel, Field

from retrieval.candidate_retriever import CandidateSet


DEFAULT_MODEL = "sentence-transformers/all-MiniLM-L6-v2"


class RankedProduct(BaseModel):
    rank: int
    score: float
    product: dict[str, Any]


class RankedCandidateSet(BaseModel):
    requested_item: str
    retrieval_query: str
    ranked_products: list[RankedProduct] = Field(default_factory=list)


def product_to_text(
    product: dict[str, Any],
    mode: str = "full",
) -> str:
    if mode not in {"full", "description"}:
        raise ValueError("mode must be 'full' or 'description'")

    description = str(product.get("description") or "")

    if mode == "description":
        return description

    parts = [description] if description else []
    if brand := product.get("brand"):
        parts.append(f"Brand: {brand}")

    if categories := product.get("categories"):
        parts.append(
            "Categories: " + ", ".join(map(str, categories))
        )

    if size := product.get("size"):
        parts.append(f"Size: {size}")
    return ". ".join(parts)


class SemanticRanker:
    """Load the model once and reuse it for each shopping item."""
    def __init__(
        self,
        model_name: str = DEFAULT_MODEL,
        model=None,
        text_mode: str = "full",
    ):
        if text_mode not in {"full", "description"}:
            raise ValueError("Invalid text_mode")
        if model is None:
            from sentence_transformers import SentenceTransformer
            model = SentenceTransformer(model_name)

        self.model = model
        self.text_mode = text_mode

    def rank_candidates(
        self,
        candidate_set: CandidateSet,
        top_k: int | None = None,
    ) -> RankedCandidateSet:
        if top_k is not None and top_k < 1:
            raise ValueError("top_k must be positive")
        candidates = candidate_set.candidates
        if not candidates:
            return RankedCandidateSet(
                requested_item=candidate_set.requested_item,
                retrieval_query=candidate_set.retrieval_query,
            )
        query_text = candidate_set.ranking_text or candidate_set.requested_item
        texts = [query_text] + [
            product_to_text(product, mode=self.text_mode)
            for product in candidates
        ]
        embeddings = np.asarray(
            self.model.encode(
                texts,
                convert_to_numpy=True,
                normalize_embeddings=True,
                show_progress_bar=False,
            ),
            dtype=np.float32,
        )
        if embeddings.shape[0] != len(texts):
            raise ValueError("Embedding model returned an unexpected number of vectors")
        scores = embeddings[1:] @ embeddings[0]
        indices = np.argsort(-scores, kind="stable")
        if top_k is not None:
            indices = indices[:top_k]
        return RankedCandidateSet(
            requested_item=candidate_set.requested_item,
            retrieval_query=candidate_set.retrieval_query,
            ranked_products=[
                RankedProduct(
                    rank=rank,
                    score=float(scores[index]),
                    product=candidates[int(index)],
                )
                for rank, index in enumerate(indices, start=1)
            ],
        )

    def rank_all(
        self,
        candidate_sets: list[CandidateSet],
        top_k: int | None = None,
    ) -> list[RankedCandidateSet]:
        return [
            self.rank_candidates(candidate_set, top_k=top_k)
            for candidate_set in candidate_sets
        ]
