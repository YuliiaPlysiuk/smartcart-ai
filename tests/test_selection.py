"""Run from the repository root: python -m pytest tests/test_selection.py -v"""
import pytest

from agent.schemas import ShoppingItem, ShoppingPlan
from retrieval.candidate_retriever import CandidateSet
from selection.constraints import check_product
from selection.basket import construct_basket, to_kroger_cart_items, package_quantity


def make_product(upc, description, price=3.0, stock_level='HIGH'):
    return {'product_id': upc, 'upc': upc, 'description': description,
            'price': price, 'stock_level': stock_level}


def make_plan(item, budget=None, exclude_items=None):
    return ShoppingPlan(goal='shopping', items=[item], budget=budget,
                        exclude_items=exclude_items or [])


def test_reject_extra_large_eggs():
    item = ShoppingItem(name='large eggs', source='explicit')
    result = check_product(item, make_product('123', 'Extra Large Eggs'), make_plan(item))
    assert result.status == 'reject'


def test_plain_yogurt_reject_flavored():
    item = ShoppingItem(name='plain Greek yogurt', source='explicit')
    assert check_product(item, make_product('123', 'Vanilla Greek Yogurt'), make_plan(item)).status == 'reject'


def test_nut_free_is_not_automatically_approved():
    item = ShoppingItem(name='nut-free granola bars', source='explicit')
    assert check_product(item, make_product('123', 'Oat Snack Bars'), make_plan(item)).status == 'review'


def test_missing_stock_is_review_not_pass():
    item = ShoppingItem(name='bread', source='explicit')
    p = make_product('123', 'White Bread')
    p.pop('stock_level')
    assert check_product(item, p, make_plan(item)).status == 'review'


def test_exclusion_in_title_rejected():
    item = ShoppingItem(name='pasta', source='explicit')
    assert check_product(item, make_product('123', 'Mushroom Pasta'),
                         make_plan(item, exclude_items=['mushroom'])).status == 'reject'


def test_basket_picks_cheapest_passing_item():
    item = ShoppingItem(name='bread', quantity=2, unit='loaves', source='explicit')
    plan = make_plan(item, budget=8)
    candidates = [make_product('111', 'White Bread', 3.50),
                  make_product('222', 'Wheat Bread', 2.75)]
    pool = CandidateSet(requested_item='bread', retrieval_query='bread', candidates=candidates)
    draft = construct_basket(plan, [pool])
    assert draft.complete
    assert draft.subtotal == 5.50
    assert draft.lines[0].product['upc'] == '222'
    assert to_kroger_cart_items(draft, 'PICKUP') == [
        {'upc': '222', 'quantity': 2, 'modality': 'PICKUP'}]


def test_missing_quantity_stays_unresolved():
    item = ShoppingItem(name='bread', source='explicit')
    plan = make_plan(item)
    pool = CandidateSet(requested_item='bread', retrieval_query='bread',
                        candidates=[make_product('111', 'Bread', 3)])
    draft = construct_basket(plan, [pool])
    assert not draft.complete
    with pytest.raises(ValueError):
        to_kroger_cart_items(draft, 'PICKUP')


def test_gallons_are_not_assumed_to_be_packages():
    item = ShoppingItem(name='milk', quantity=2, unit='gallons', source='explicit')
    assert package_quantity(item) is None


def test_budget_block():
    item = ShoppingItem(name='bread', quantity=3, unit='loaves', source='explicit')
    plan = make_plan(item, budget=5)
    pool = CandidateSet(requested_item='bread', retrieval_query='bread',
                        candidates=[make_product('111', 'Bread', 3)])
    draft = construct_basket(plan, [pool])
    assert not draft.complete
