"""Offline candidate-retrieval unit tests; no Kroger credentials needed."""

import pytest

from agent.schemas import ShoppingItem, ShoppingPlan
from retrieval.candidate_retriever import (
    retrieve_candidates,
    retrieve_item_candidates,
)


class FakeKroger:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def search_products(self, term, location_id=None, limit=10):
        self.calls.append((term, location_id, limit))
        return {"data": self.responses.get(term, [])}


def product(id, description):
    return {
        "productId": id,
        "upc": id,
        "description": description,
        "items": [{"size": "1 gal", "price": {"regular": 3.49}}],
    }


def test_retrieval_normalizes_and_deduplicates():
    kroger = FakeKroger({
        "milk": [
            product("101", "Whole Milk"),
            product("101", "Whole Milk"),
            product("102", "2% Milk"),
        ]
    })
    result = retrieve_item_candidates(
        ShoppingItem(name="milk", source="explicit"), kroger, "12345678", limit=10
    )

    assert result.requested_item == "milk"
    assert result.retrieval_query == "milk"
    assert [p["product_id"] for p in result.candidates] == ["101", "102"]
    assert result.candidates[0]["price"] == 3.49
    assert kroger.calls == [("milk", "12345678", 10)]


def test_retrieval_keeps_separate_pools_per_item():
    kroger = FakeKroger({
        "milk": [product("101", "Whole Milk")],
        "eggs": [product("201", "Large Eggs")],
    })
    plan = ShoppingPlan(
        goal="shopping",
        items=[ShoppingItem(name="milk", source="explicit"), ShoppingItem(name="eggs", source="explicit")],
    )
    results = retrieve_candidates(plan, kroger, "12345678")

    assert [r.requested_item for r in results] == ["milk", "eggs"]
    assert results[0].candidates[0]["description"] == "Whole Milk"
    assert results[1].candidates[0]["description"] == "Large Eggs"
    assert len(kroger.calls) == 2


def test_empty_search_returns_empty_candidate_set():
    kroger = FakeKroger({})
    result = retrieve_item_candidates(
        ShoppingItem(name="bread", source="explicit"), kroger, "12345678"
    )
    assert result.candidates == []


def test_search_queries_are_used_in_multi_query_retrieval():
    kroger = FakeKroger({"milk": [], "whole milk": [], "dairy milk": []})
    item = ShoppingItem(name="milk", source="explicit", search_queries=["whole milk", "dairy milk"])
    retrieve_item_candidates(item, kroger, "12345678")
    assert [call[0] for call in kroger.calls] == ["milk", "whole milk", "dairy milk"]


@pytest.mark.parametrize("limit", [0, 51])
def test_invalid_limit_is_rejected(limit):
    with pytest.raises(ValueError):
        retrieve_item_candidates(
            ShoppingItem(name="milk", source="explicit"), FakeKroger({}), "12345678", limit
        )


def test_blank_location_is_rejected():
    with pytest.raises(ValueError):
        retrieve_item_candidates(
            ShoppingItem(name="milk", source="explicit"), FakeKroger({}), " "
        )
