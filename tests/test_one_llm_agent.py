"""Mock-only tests: no network calls and no actual Kroger cart writes."""
import json
import sys
from types import SimpleNamespace, ModuleType

import pytest

from agentic.units import measure, parse_size, package_count
from agentic.validation import validate_proposal, detect_budget, needs_no_refrigeration
from agentic.agent import SmartCartAgent, AgentRun


def product(upc="123456789012", size="1 gal", price=4.0, temperature="Ambient", fulfillment=None, name="Whole Milk"):
    return {"upc": upc, "description": name, "size": size, "price": price,
            "temperature": temperature, "stock_level": "HIGH", "soldBy": "UNIT",
            "fulfillment": fulfillment if fulfillment is not None else {"curbside": True},
            "categories": ["Grocery"], "allergens": []}


def requirements(**overrides):
    req = {"explicit_items": ["milk"], "excluded_ingredients": [], "dietary": [], "budget": None,
           "no_refrigeration": False, "notes": ""}
    req.update(overrides)
    return req


def line(upc="123456789012", **overrides):
    d = {"upc": upc, "ingredient": "milk", "quantity": 1.0, "unit": "gallon", "packages": 1,
         "source": "explicit", "covers_explicit": ["milk"], "reason": "Real milk for drinking"}
    d.update(overrides)
    return d


def verdict(request="Buy one gallon of milk", req=None, products=None, item=None):
    if req is None:
        req = requirements()
    if products is None:
        products = {"123456789012": product()}
    return validate_proposal({"items": [item or line()], "meals": [], "notes": ""}, req, products, request)


def test_unit_conversions_and_fractions():
    assert round(measure(1, "gallon").amount) == 3785
    assert parse_size("1/2 gal").amount == pytest.approx(1892.705892)
    assert parse_size("2 x 8 fl oz").amount == pytest.approx(473.176473)
    assert package_count(1, "gallon", product(size="1/2 gal"))["packages"] == 2
    assert package_count(1, "dozen", product(size="12 ct"))["packages"] == 1
    assert package_count(3, "lb", product(size="2 lb"))["packages"] == 2


def test_no_invented_unit_conversion():
    assert not package_count(3, "count", product(size="2 lb"))["ok"]
    assert not package_count(1, "cup", product(size="16 oz"))["ok"]
    assert not package_count(2, "lb", product(size="Family Size"))["ok"]
    assert package_count(1, "package", product(size="unknown"))["packages"] == 1


def test_valid_basket():
    r = verdict()
    assert r["status"] == "ready" and r["subtotal"] == 4.0
    assert r["blocks"] == []


def test_reject_invented_upc():
    r = verdict(item=line(upc="999999999999"))
    assert r["status"] == "blocked" and any("not returned" in x for x in r["blocks"])


def test_reject_wrong_package_quantity():
    r = verdict(item=line(packages=2))
    assert any("package count" in x for x in r["blocks"])


def test_reject_missing_explicit_item():
    r = verdict(item=line(covers_explicit=[]))
    assert any("Explicit items missing" in x for x in r["blocks"])


def test_hard_budget_from_request_even_if_model_misses_it():
    r = verdict(request="Buy one gallon of milk under $3", req=requirements(budget=None))
    assert r["status"] == "blocked" and any("exceeds budget" in x for x in r["blocks"])
    assert detect_budget("under $3.50") == 3.5


def test_no_fridge_blocks_refrigerated_goods():
    p = product(temperature="Refrigerated")
    r = verdict(request="Buy milk, no refrigerator", products={p["upc"]: p})
    assert any("no-fridge" in x for x in r["blocks"])
    assert needs_no_refrigeration("No refrigerator available")


def test_no_fridge_rejects_obviously_perishable_milk_even_if_temperature_field_says_ambient():
    r = verdict(request="Buy milk, no refrigerator")
    assert r["status"] == "blocked"
    assert any("perishable" in x for x in r["blocks"])


def test_reject_cat_food_and_alcohol_word_matches():
    p = product(name="Cat Food with Tuna")
    r = verdict(products={p["upc"]: p})
    assert any("unrelated" in x for x in r["blocks"])
    p2 = product(name="Banana Liqueur")
    r2 = verdict(products={p2["upc"]: p2})
    assert any("alcoholic" in x for x in r2["blocks"])


def test_known_false_fulfillment_rejected():
    p = product(fulfillment={"curbside": False, "delivery": True})
    r = verdict(products={p["upc"]: p})
    assert any("fulfillment" in x for x in r["blocks"])


def test_unverified_gluten_free_diet_blocks_automatic_cart():
    r = verdict(req=requirements(dietary=["gluten-free"]))
    assert r["status"] == "blocked"


def test_ambiguous_unknown_price_rejected():
    p = product(price=None)
    r = verdict(products={p["upc"]: p})
    assert any("price" in x for x in r["blocks"])


def test_cart_lines_aggregate_duplicate_upc():
    one = {"upc": "123", "packages": 2}
    run = AgentRun(status="ready", request="x", modality="PICKUP", lines=[one, one])
    assert run.cart_items() == [{"upc": "123", "quantity": 4, "modality": "PICKUP"}]
    with pytest.raises(ValueError):
        AgentRun(status="incomplete", request="x", modality="PICKUP").cart_items()


class FakeResponse:
    def __init__(self, name, args, callid):
        self.output = [SimpleNamespace(type="function_call", name=name, arguments=json.dumps(args), call_id=callid)]


class FakeResponses:
    def __init__(self, events):
        self.events = iter(events)
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        name, args = next(self.events)
        return FakeResponse(name, args, f"c{len(self.calls)}")


class FakeKroger:
    def __init__(self):
        self.add_calls = 0
        self.searches = []

    def search_products(self, term, location_id, limit):
        self.searches.append(term)
        return {"data": [{"upc": "123456789012", "description": "Whole Milk",
                          "items": [{"size": "1 gal", "price": {"regular": 4.00},
                                     "inventory": {"stockLevel": "HIGH"},
                                     "fulfillment": {"curbside": True}}],
                          "temperature": {"indicator": "Ambient"}}]}

    def add_to_cart(self, items):
        self.add_calls += 1
        raise AssertionError("LLM must not be able to write cart")


def test_single_llm_tool_loop_and_no_cart_write(monkeypatch):
    # Standalone zip test harness; when copied into the repo the application has
    # its real normalizer (the same interface).
    fake_app = ModuleType("app")
    fake_utils = ModuleType("app.product_utils")
    def normalizer(raw):
        i = raw["items"][0]
        return {"upc": raw["upc"], "description": raw["description"],
                "size": i["size"], "price": i["price"]["regular"],
                "stock_level": i["inventory"]["stockLevel"],
                "fulfillment": i["fulfillment"], "soldBy": "UNIT",
                "temperature": raw["temperature"]["indicator"], "categories": []}
    fake_utils.normalize_product = normalizer
    monkeypatch.setitem(sys.modules, "app", fake_app)
    monkeypatch.setitem(sys.modules, "app.product_utils", fake_utils)
    events = [
        ("record_requirements", requirements()),
        ("search_kroger", {"query": "whole milk 1 gallon", "limit": 10}),
        ("calculate_packages", {"upc": "123456789012", "quantity": 1, "unit": "gallon"}),
        ("submit_basket", {"meals": [], "notes": "", "items": [line()]}),
    ]
    fake_responses = FakeResponses(events)
    kroger = FakeKroger()
    agent = SmartCartAgent(kroger=kroger, client=SimpleNamespace(responses=fake_responses))
    result = agent.run("Buy one gallon of milk", "01400513")
    assert result.status == "ready"
    assert result.subtotal == 4.0
    assert len(fake_responses.calls) == 4
    assert kroger.searches == ["whole milk 1 gallon"]
    assert kroger.add_calls == 0
    assert len(result.trace) >= 3
    assert len(fake_responses.calls[1]["input"]) >= 3  # previous tool call and result replayed


def test_rejected_proposal_can_recover_without_cart_write(monkeypatch):
    fake_app = ModuleType("app")
    fake_utils = ModuleType("app.product_utils")
    fake_utils.normalize_product = lambda raw: {
        "upc": raw["upc"], "description": raw["description"], "size": "1 gal",
        "price": 4.0, "stock_level": "HIGH", "fulfillment": {"curbside": True},
        "temperature": "Ambient", "soldBy": "UNIT", "categories": []}
    monkeypatch.setitem(sys.modules, "app", fake_app)
    monkeypatch.setitem(sys.modules, "app.product_utils", fake_utils)
    bad = line(packages=2)
    events = [
        ("record_requirements", requirements()),
        ("search_kroger", {"query": "whole milk", "limit": 10}),
        ("submit_basket", {"meals": [], "notes": "", "items": [bad]}),
        ("calculate_packages", {"upc": "123456789012", "quantity": 1, "unit": "gallon"}),
        ("submit_basket", {"meals": [], "notes": "", "items": [line()]}),
    ]
    responses = FakeResponses(events)
    kroger = FakeKroger()
    result = SmartCartAgent(kroger=kroger, client=SimpleNamespace(responses=responses)).run(
        "Buy one gallon of milk", "01400513")
    assert result.status == "ready"
    assert kroger.add_calls == 0
    verdicts = [t["details"]["status"] for t in result.trace if t["tool"] == "submit_basket"]
    assert verdicts == ["blocked", "ready"]


def test_budget_can_trigger_more_searches_and_selection_changes(monkeypatch):
    fake_app = ModuleType("app")
    fake_utils = ModuleType("app.product_utils")
    def normalizer(raw):
        i = raw["items"][0]
        return {"upc": raw["upc"], "description": raw["description"], "size": i["size"],
                "price": i["price"]["regular"], "stock_level": "HIGH", "soldBy": "UNIT",
                "temperature": "Ambient", "fulfillment": {"curbside": True}, "categories": []}
    fake_utils.normalize_product = normalizer
    monkeypatch.setitem(sys.modules, "app", fake_app)
    monkeypatch.setitem(sys.modules, "app.product_utils", fake_utils)

    class PriceKroger(FakeKroger):
        def search_products(self, term, location_id, limit):
            self.searches.append(term)
            cheap = "discount" in term
            return {"data": [{"upc": "456456456456" if cheap else "123456789012",
                              "description": "Whole Milk", "items": [{"size": "1 gal",
                              "price": {"regular": 3.0 if cheap else 7.0}}]}]}

    cheap_line = line(upc="456456456456")
    events = [
        ("record_requirements", requirements(budget=5)),
        ("search_kroger", {"query": "expensive milk", "limit": 10}),
        ("submit_basket", {"meals": [], "items": [line()], "notes": ""}),
        ("search_kroger", {"query": "discount milk", "limit": 10}),
        ("calculate_packages", {"upc": "456456456456", "quantity": 1, "unit": "gallon"}),
        ("submit_basket", {"meals": [], "items": [cheap_line], "notes": ""}),
    ]
    kroger = PriceKroger()
    result = SmartCartAgent(kroger=kroger, client=SimpleNamespace(responses=FakeResponses(events))).run(
        "Buy milk under $5", "01400513")
    assert result.status == "ready"
    assert result.subtotal == 3.0
    assert len(kroger.searches) == 2
    assert kroger.add_calls == 0
