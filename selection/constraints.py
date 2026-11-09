"""Preliminary product checks using Kroger titles and reported allergen fields.

A ``pass`` means no conflict was detected from the data provided, NOT that a
product is certified free of allergens. Missing allergen fields are treated
as having no *reported* conflict, per this project's chosen policy.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal

from agent.schemas import ShoppingItem, ShoppingPlan

Status = Literal['pass', 'review', 'reject']


@dataclass(frozen=True)
class Decision:
    status: Status
    reasons: tuple[str, ...] = ()


def has(text: str, pattern: str) -> bool:
    return re.search(pattern, text, flags=re.IGNORECASE) is not None



_NUT_NAMES = (
    'peanut', 'peanuts', 'tree nut', 'tree nuts', 'almond', 'almonds',
    'cashew', 'cashews', 'walnut', 'walnuts', 'pecan', 'pecans',
    'pistachio', 'pistachios', 'hazelnut', 'hazelnuts',
    'macadamia', 'brazil nut', 'brazil nuts', 'pine nut', 'pine nuts',
)


def _nut_conflict(allergens: object, description: object) -> bool:
    """Best-effort detection of *reported* nut allergens.

    Handles structured Kroger-style allergens and free-text disclosures.
    A negative/free-from statement is not considered an allergen conflict.
    Positive, contains, and may-contain disclosures are treated as conflicts.
    This intentionally does not certify safety when fields are absent.
    """
    nut_pattern = r'\b(?:' + '|'.join(
        re.escape(term).replace(r'\ ', r'\s+')
        for term in _NUT_NAMES
    ) + r')\b'

    def mentions_nuts(value: object) -> bool:
        return bool(has(str(value or ''), nut_pattern))

    def is_free_statement(text: str) -> bool:
        return bool(has(text,
            r'\b(?:free\s+from|free\s+of|without|no)\s+(?:any\s+)?(?:peanuts?|tree\s+nuts?|nuts?)\b'
            r'|\b(?:peanut|tree\s+nut|nut)[-\s]?free\b'
        ))

    def positive_record(value: object) -> bool:
        if isinstance(value, dict):
            # Recognize common shapes such as
            # {"name":"Peanuts", "contains":false} or
            # {"allergen":"Tree Nuts", "value":"No"}.
            name = ' '.join(str(value.get(key) or '') for key in (
                'name', 'allergen', 'allergenName', 'description', 'type'
            ))
            if mentions_nuts(name):
                for key in ('contains', 'present', 'isPresent', 'value', 'status'):
                    if key in value:
                        answer = str(value[key]).strip().lower()
                        if answer in ('false', 'no', 'none', 'absent', 'free', 'not present', '0'):
                            return False
                        if answer in ('true', 'yes', 'contains', 'present', 'may contain', '1'):
                            return True
                return not is_free_statement(name)
            return any(
                positive_record({'name': k, 'value': v})
                if mentions_nuts(k) else positive_record(v)
                for k, v in value.items()
            )
        if isinstance(value, (list, tuple, set)):
            return any(positive_record(v) for v in value)
        if value is None:
            return False
        t = str(value)
        if not mentions_nuts(t):
            return False
        # Avoid interpreting 'peanut-free' as 'contains peanuts'.
        return not is_free_statement(t)

    return positive_record(allergens) or positive_record(description)

def check_product(item: ShoppingItem, product: dict, plan: ShoppingPlan) -> Decision:
    """Flag known conflicts; missing allergen data alone does not trigger review.

    Pass means no known conflict, not independently verified allergen safety.
    """
    title = str(product.get('description') or '')
    request = f"{item.name} {item.intent or ''}".lower()
    preferences = ' '.join(plan.preferences).lower()
    rejects: list[str] = []
    reviews: list[str] = []

    if not title:
        reviews.append('Product has no description')

    # Detect exclusion words in product title (not in complete ingredients).
    for excluded in plan.exclude_items:
        term = excluded.strip().lower()
        if term and has(title, r'(?<!\w)' + re.escape(term) + r'(?!\w)'):
            rejects.append(f"Product title contains excluded item: {excluded}")
    if plan.exclude_items:
        non_allergen_exclusions = [
            value for value in plan.exclude_items
            if not has(value, r'\b(?:nuts?|peanuts?|tree[ -]?nuts?)\b')
        ]
        if non_allergen_exclusions:
            reviews.append('Some exclusions have not been checked against full ingredients')
        if any(has(value, r'\b(?:nuts?|peanuts?|tree[ -]?nuts?)\b')
               for value in plan.exclude_items):
            if _nut_conflict(product.get('allergens'), product.get('allergens_description')):
                rejects.append('Kroger reports nuts or possible nut contact')
            if _nut_conflict(None, title):
                rejects.append('Product title mentions nuts')

    if has(request, r'\blarge eggs?\b'):
        if has(title, r'\b(extra[ -]?large|jumbo|medium|small)\b'):
            rejects.append('Egg size conflicts with large eggs')
        elif not has(title, r'\blarge\b'):
            reviews.append('Large egg size not confirmed in title')

    if has(request, r'\bplain\b') and has(request, r'\byogurt\b'):
        if has(title, r'\b(vanilla|strawberry|blueberry|honey|cherry|peach|lemon|berry|coconut flavored)\b'):
            rejects.append('Flavored yogurt does not match plain yogurt')
        elif not has(title, r'\bplain\b'):
            reviews.append('Plain yogurt not confirmed in title')

    if has(request, r'\bunsweetened\b') or has(request, r'\bno[ -]?added[ -]?sugar\b'):
        if has(title, r'\b(sweetened|added sugar)\b') and not has(title, r'\b(unsweetened|no[ -]?added[ -]?sugar)\b'):
            rejects.append('Title explicitly conflicts with sugar requirement')
        elif not has(title, r'\b(unsweet(?:ened)?|no[ -]?sugar[ -]?added|no[ -]?added[ -]?sugar|sugar[ -]?free)\b'):
            reviews.append('Sugar requirement not confirmed from title')

    dietary = request + ' ' + preferences
    needs_gluten_free = has(dietary, r'\bgluten[ -]?free\b')
    needs_dairy_free = has(dietary, r'\b(dairy[ -]?free|non[ -]?dairy|without dairy|no dairy|vegan)\b')
    needs_vegan = has(dietary, r'\bvegan\b')
    needs_nut_free = has(dietary, r'\b(nut[ -]?free|without nuts|no nuts|peanut[ -]?free|tree nut[ -]?free)\b')

    if needs_gluten_free:
        if not has(title, r'\bgluten[ -]?free\b'):
            reviews.append('Gluten-free claim requires label verification')
        # When Kroger explicitly names the item gluten-free, treat this as a
        # TITLE MATCH only. This is not a certified ingredient/allergen check.

    if needs_dairy_free:
        # Milk/yogurt/cheese terms are not proof of dairy when plant alternatives
        # exist. Reject only when the title explicitly establishes dairy origin.
        if has(title, r'\b(whole milk|cow[’\']?s? milk|real butter|milkfat|dairy cheese|cream cheese)\b') and not has(title, r'\b(dairy[ -]?free|non[ -]?dairy|vegan|plant[ -]?based|lactose[ -]?free)\b'):
            rejects.append('Title indicates dairy in a dairy-free request')
        if not has(title, r'\b(dairy[ -]?free|non[ -]?dairy|vegan|plant[ -]?based)\b'):
            reviews.append('Dairy-free claim not found in product title')
    if needs_vegan and not has(title, r'\bvegan\b'):
        reviews.append('Vegan claim not found in product title')
    if needs_nut_free:
        # Requested behavior: no allergen info OR other allergens only => pass
        # the *preliminary* nut check. Neither proves nut-free certification.
        if _nut_conflict(product.get('allergens'), product.get('allergens_description')):
            rejects.append('Kroger reports peanuts/tree nuts or possible nut contact')
        if _nut_conflict(None, title):
            rejects.append('Product title mentions nuts')

    if has(dietary, r'\blow[ -]?sodium\b'):
        if not has(title, r'\b(low|reduced|less)[ -]?sodium\b|\b(no salt added|unsalted)\b'):
            reviews.append('Sodium content requires nutrition label verification')
    if has(dietary, r'\bwhole[ -]?wheat\b') and not has(title, r'\bwhole[ -]?wheat\b|\b100% whole grain\b'):
        reviews.append('Whole-wheat requirement not confirmed')

    if not product.get('upc'):
        rejects.append('Missing UPC required for Kroger cart')
    price = product.get('price')
    if price is None or isinstance(price, bool) or not isinstance(price, (int, float)) or price <= 0:
        reviews.append('No reliable positive store price available')

    # A known inventory status can warn, but unknown is never treated as stocked.
    stock = str(product.get('stock_level') or '').upper()
    if stock in {'OUT_OF_STOCK', 'OUT OF STOCK', 'NONE'}:
        rejects.append('Reported out of stock')
    # Missing inventory is not evidence of being out of stock. The API/cart
    # may reject unavailable items; UI describes this limitation separately.

    if rejects:
        return Decision('reject', tuple(dict.fromkeys(rejects + reviews)))
    if reviews:
        return Decision('review', tuple(dict.fromkeys(reviews)))
    return Decision('pass')
