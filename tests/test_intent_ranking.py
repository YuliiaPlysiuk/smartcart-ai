"""Ensure semantic ranking uses intended use, not just broad catalog name."""
import numpy as np

from ranking.semantic_ranker import SemanticRanker
from retrieval.candidate_retriever import CandidateSet


class SpyEmbeddingModel:
    def __init__(self):
        self.last_texts = None

    def encode(self, texts, **kwargs):
        self.last_texts = texts
        # Return valid normalized vectors for a tiny deterministic test.
        return np.array([[1., 0.]] + [[0., 1.] for _ in texts[1:]])


def test_ranker_encodes_intent():
    model = SpyEmbeddingModel()
    ranker = SemanticRanker(model=model)
    pool = CandidateSet(
        requested_item="plant-based milk",
        retrieval_query="plant-based milk",
        search_queries_used=["plant-based milk", "barista oat milk"],
        ranking_text="plant-based milk suitable for frothing in cappuccinos",
        candidates=[{"product_id": "x", "description": "Barista Oat Milk"}],
    )
    ranker.rank_candidates(pool)
    assert model.last_texts[0] == pool.ranking_text
