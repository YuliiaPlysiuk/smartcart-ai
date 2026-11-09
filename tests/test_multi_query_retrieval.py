"""Offline retrieval checks; no Kroger access or model download required."""
from agent.schemas import ShoppingItem, ShoppingPlan
from retrieval.candidate_retriever import (
    build_search_queries,
    retrieve_candidates,
    retrieve_item_candidates,
)


def product(id, description):
    return {
        "productId": id, "upc": id, "description": description,
        "items": [{"size": "1 qt", "price": {"regular": 3.99}}],
    }


class FakeKroger:
    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def search_products(self, term, location_id=None, limit=10):
        self.calls.append((term, location_id, limit))
        return {"data": self.responses.get(term, [])[:limit]}


def test_query_fallback_and_deduplication():
    assert build_search_queries(
        ShoppingItem(name=" Oat  Milk ", source="explicit",
                     search_queries=["oat milk", "barista oat milk", "ALMOND milk"])
    ) == ["Oat Milk", "barista oat milk", "ALMOND milk"]
    assert build_search_queries(
        ShoppingItem(name="eggs", source="explicit")
    ) == ["eggs"]


def test_round_robin_and_limit():
    kroger = FakeKroger({
        "plant-based milk": [product("1", "Generic plant milk"), product("2", "Plant Milk")],
        "oat milk": [product("2", "Plant Milk"), product("3", "Oat Milk")],
        "barista oat milk": [product("4", "Barista Oat Milk")],
    })
    item = ShoppingItem(
        name="plant-based milk", source="inferred",
        search_queries=["oat milk", "barista oat milk"],
        intent="milk substitute that froths well in coffee",
    )
    result = retrieve_item_candidates(item, kroger, "01400513", limit=4)
    assert result.search_queries_used == [
        "plant-based milk", "oat milk", "barista oat milk"
    ]
    assert [p["product_id"] for p in result.candidates] == ["1", "2", "4", "3"]
    assert result.ranking_text == "milk substitute that froths well in coffee"
    assert [c[0] for c in kroger.calls] == result.search_queries_used
    assert all(c[2] == 4 for c in kroger.calls)


def test_50_is_maximum_merged_pool():
    kroger = FakeKroger({
        "milk": [product(str(i), f"Milk {i}") for i in range(100)],
        "oat milk": [product(str(i+100), f"Oat {i}") for i in range(100)],
    })
    result = retrieve_item_candidates(
        ShoppingItem(name="milk", source="explicit", search_queries=["oat milk"]),
        kroger, "01400513", limit=50,
    )
    assert len(result.candidates) == 50
    assert len({p["product_id"] for p in result.candidates}) == 50


def test_preferences_added_to_ranking_context():
    kroger = FakeKroger({"milk": [product("1", "Milk")]})
    plan = ShoppingPlan(
        goal="shopping", preferences=["prefer organic"],
        items=[ShoppingItem(name="milk", source="explicit")],
    )
    result = retrieve_candidates(plan, kroger, "01400513")[0]
    assert result.ranking_text == "milk. Preferences: prefer organic"
