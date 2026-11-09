from agent.schemas import ShoppingItem, ShoppingPlan
from retrieval.candidate_retriever import CandidateSet
from selection.basket import construct_basket, to_kroger_cart_items
from selection.constraints import check_product
from app.product_utils import normalize_product


def product(upc, title, price=3.0, size="1 each", stock="HIGH"):
    return {"product_id": upc, "upc": upc, "description": title,
            "price": price, "size": size, "stock_level": stock}


def basket(item, products, budget=None):
    plan = ShoppingPlan(goal="grocery shopping", items=[item], budget=budget)
    pool = CandidateSet(requested_item=item.name, retrieval_query=item.name,
                        candidates=products)
    return plan, construct_basket(plan, [pool])


def test_kroger_order_preserved_not_cheapest():
    item = ShoppingItem(name="bread", source="explicit")
    plan, draft = basket(item, [product("111", "White Bread", 4),
                                product("222", "White Bread", 2)])
    assert draft.complete
    assert draft.lines[0].product["upc"] == "111"
    assert to_kroger_cart_items(draft, "PICKUP")[0]["upc"] == "111"


def test_budget_falls_back_to_next_candidate():
    item = ShoppingItem(name="bread", source="explicit")
    _, draft = basket(item, [product("111", "Bread", 10),
                             product("222", "Bread", 2)], budget=5)
    assert draft.complete
    assert draft.lines[0].product["upc"] == "222"


def test_extra_large_eggs_rejected():
    item = ShoppingItem(name="large eggs", source="explicit")
    _, draft = basket(item, [product("111", "Extra Large Eggs"),
                             product("222", "Large Eggs")])
    assert draft.complete
    assert draft.lines[0].product["upc"] == "222"


def test_gluten_free_title_claim_is_not_called_verified():
    item = ShoppingItem(name="gluten-free bread", source="explicit")
    plan, draft = basket(item, [product("111", "Gluten Free White Bread")])
    assert draft.complete
    assert check_product(item, draft.lines[0].product, plan).status == "pass"


def test_nut_free_uncertain_blocks_auto_add():
    item = ShoppingItem(name="nut-free granola bars", source="explicit")
    _, draft = basket(item, [product("111", "Oat Bars")])
    assert not draft.complete


def test_gallon_requires_matching_package_size():
    item = ShoppingItem(name="milk", source="explicit", quantity=1, unit="gallon")
    _, draft = basket(item, [product("111", "Milk", 2, "1/2 gal"),
                             product("222", "Milk", 4, "1 gal")])
    assert draft.complete
    assert draft.lines[0].product["upc"] == "222"


def test_normalized_image_url():
    raw = {"productId": "123", "upc": "123", "description": "Milk",
           "items": [{"size": "1 gal", "price": {"regular": 5}}],
           "images": [{"default": True, "perspective": "front",
                       "sizes": [{"size": "medium", "url": "https://example.com/milk.png"}]}]}
    assert normalize_product(raw)["image_url"] == "https://example.com/milk.png"
