"""Offline tests: no Kroger credentials or downloaded embedding model required.

Run:
    python -m pytest tests/test_semantic_ranker.py -v
"""

import numpy as np
import pytest

from ranking.semantic_ranker import SemanticRanker, product_to_text
from retrieval.candidate_retriever import CandidateSet


class FakeEmbeddingModel:
    def encode(
        self,
        texts,
        convert_to_numpy=True,
        normalize_embeddings=True,
        show_progress_bar=False,
    ):
        embeddings = []
        for text in texts:
            text = text.lower()
            if "almond milk" in text:
                vector = [1.0, 0.0]
            elif "whole milk" in text:
                vector = [0.8, 0.6]
            elif "bread" in text:
                vector = [0.0, 1.0]
            else:
                vector = [0.5, 0.5]
            embeddings.append(vector)

        embeddings = np.asarray(embeddings, dtype=np.float32)
        if normalize_embeddings:
            norms = np.linalg.norm(embeddings, axis=1, keepdims=True)
            embeddings /= np.maximum(norms, 1e-12)
        return embeddings


@pytest.fixture
def candidate_set():
    return CandidateSet(
        requested_item="almond milk",
        retrieval_query="almond milk",
        candidates=[
            {"product_id": "1", "description": "White Bread", "size": "20 oz"},
            {"product_id": "2", "description": "Whole Milk", "size": "1 gal"},
            {
                "product_id": "3",
                "description": "Unsweetened Almond Milk",
                "size": "64 fl oz",
            },
        ],
    )


@pytest.fixture
def ranker():
    return SemanticRanker(model=FakeEmbeddingModel())


def test_product_to_text_uses_semantic_fields_only():
    product = {
        "description": "Whole Milk",
        "brand": "Kroger",
        "categories": ["Dairy"],
        "size": "1 gal",
        "price": 3.99,
        "raw": {"unneeded": True},
    }
    text = product_to_text(product)
    assert all(token in text for token in ("Whole Milk", "Kroger", "Dairy", "1 gal"))
    assert "3.99" not in text
    assert "unneeded" not in text


def test_rank_orders_candidates_by_similarity(ranker, candidate_set):
    ranked = ranker.rank_candidates(candidate_set)
    assert [entry.product["product_id"] for entry in ranked.ranked_products] == [
        "3", "2", "1"
    ]


def test_scores_descend(ranker, candidate_set):
    scores = [x.score for x in ranker.rank_candidates(candidate_set).ranked_products]
    assert scores == sorted(scores, reverse=True)


def test_top_k(ranker, candidate_set):
    ranked = ranker.rank_candidates(candidate_set, top_k=2)
    assert len(ranked.ranked_products) == 2
    assert [x.rank for x in ranked.ranked_products] == [1, 2]


def test_empty_pool(ranker):
    ranked = ranker.rank_candidates(
        CandidateSet(requested_item="milk", retrieval_query="milk", candidates=[])
    )
    assert ranked.ranked_products == []


@pytest.mark.parametrize("top_k", [0, -1])
def test_invalid_top_k(ranker, candidate_set, top_k):
    with pytest.raises(ValueError):
        ranker.rank_candidates(candidate_set, top_k=top_k)


def test_rank_all(ranker, candidate_set):
    result = ranker.rank_all([candidate_set, candidate_set], top_k=2)
    assert len(result) == 2
    assert all(len(x.ranked_products) == 2 for x in result)
