from types import SimpleNamespace
from selection.quantity_utils import packages_needed, parse_package_size
from selection.optimizer import adjusted_rating, optimize_basket, to_cart_items


def item(name, quantity, unit):
    return SimpleNamespace(name=name, quantity=quantity, unit=unit,
                           intent=name, required_attributes=[])


def plan(items, budget=None):
    return SimpleNamespace(items=items, budget=budget, exclude_items=[],
                           preferences=[], context=SimpleNamespace(refrigeration_available=None))


def prod(upc, size, price, stars, reviews):
    return dict(description="Strawberries", upc=upc, size=size, price=price,
                average_rating=stars, review_count=reviews)


def test_package_conversions():
    assert packages_needed(2, "lb", {"size": "1 lb"}) == 2
    assert packages_needed(2, "lb", {"size": "2 lb"}) == 1
    assert packages_needed(1, "dozen", {"size": "12 ct"}) == 1
    assert packages_needed(16, "fl oz", {"size": "1 qt"}) == 1
    assert parse_package_size("2 x 8 fl oz").amount > 470
    assert packages_needed(2, "lb", {"size": "Family Pack"}) is None
    assert packages_needed(2, "lb", {"size": "1 gal"}) is None


def test_review_smoothing():
    reliable = prod("111111111111", "1 lb", 3.49, 4.6, 850)
    sparse = prod("222222222222", "2 lb", 6.49, 4.4, 18)
    assert adjusted_rating(reliable) > adjusted_rating(sparse)


def test_quality_can_beat_small_price_gap(monkeypatch):
    import selection.optimizer as mod
    monkeypatch.setattr(mod, "check_product", lambda item, product, plan:
                        SimpleNamespace(status="pass", reasons=[]))
    products = [prod("111111111111", "1 lb", 3.49, 4.6, 850),
                prod("222222222222", "2 lb", 6.49, 4.4, 18)]
    basket = optimize_basket(plan([item("strawberries", 2, "lb")]),
                             [SimpleNamespace(candidates=products)])
    assert basket.complete
    assert basket.options[0].packages == 2
    assert str(basket.subtotal) == "6.98"
    assert to_cart_items(basket)[0]["quantity"] == 2


def test_budget_can_force_cheaper_option(monkeypatch):
    import selection.optimizer as mod
    monkeypatch.setattr(mod, "check_product", lambda item, product, plan:
                        SimpleNamespace(status="pass", reasons=[]))
    products = [prod("111111111111", "1 lb", 3.49, 4.6, 850),
                prod("222222222222", "2 lb", 6.49, 4.4, 18)]
    basket = optimize_basket(plan([item("strawberries", 2, "lb")], budget=6.50),
                             [SimpleNamespace(candidates=products)])
    assert basket.complete and str(basket.subtotal) == "6.49"


def test_unknown_size_not_auto_selected(monkeypatch):
    import selection.optimizer as mod
    monkeypatch.setattr(mod, "check_product", lambda item, product, plan:
                        SimpleNamespace(status="pass", reasons=[]))
    basket = optimize_basket(plan([item("strawberries", 2, "lb")]),
                             [SimpleNamespace(candidates=[prod("123456789012", "Unknown", 2, 5, 5)])])
    assert not basket.complete
