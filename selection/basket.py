"""Automatic, round-robin-order-first basket construction.

Does not use MiniLM. Unknown dietary/allergen exclusions cannot be auto-verified.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP

from agent.schemas import ShoppingPlan
from retrieval.candidate_retriever import CandidateSet
from selection.constraints import check_product


def money(value):
    return Decimal(str(value)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


@dataclass
class BasketLine:
    item_index: int
    requested_item: str
    product: dict
    quantity: int
    price_each: Decimal
    status: str
    warnings: list[str] = field(default_factory=list)

    @property
    def line_total(self):
        return self.price_each * self.quantity


@dataclass
class BasketDraft:
    lines: list[BasketLine] = field(default_factory=list)
    unresolved: list[str] = field(default_factory=list)
    budget: Decimal | None = None

    @property
    def subtotal(self):
        return sum((line.line_total for line in self.lines), Decimal("0.00"))

    @property
    def within_budget(self):
        return self.budget is None or self.subtotal <= self.budget

    @property
    def complete(self):
        return bool(self.lines) and not self.unresolved and self.within_budget


def package_quantity(item, product=None):
    """Conservative package count. For unspecified quantity, assume one pack.

    Do not convert pounds/ounces to packs. For gallons/dozens, only match a
    product explicitly showing the requested size in Kroger's size field.
    """
    if item.quantity is None:
        return 1
    amount = float(item.quantity)
    if amount <= 0 or not amount.is_integer():
        return None
    units = (item.unit or "").lower().strip()
    count_units = {"", "unit", "units", "item", "items", "package", "packages",
                   "pack", "packs", "box", "boxes", "carton", "cartons",
                   "bottle", "bottles", "loaf", "loaves"}
    if units in count_units:
        return int(amount)
    if product is None:
        return None
    size = str(product.get("size") or "").lower()
    if units in {"dozen", "dozens"}:
        if re.search(r"\b(12\s*(ct|count|ea|pk)|1\s*dozen)\b", size):
            return int(amount)
        return None
    if units in {"gallon", "gallons", "gal"}:
        if re.search(r"\b1\s*(gal|gallon)\b", size):
            return int(amount)
        return None
    return None


def construct_basket(plan: ShoppingPlan, pools: list[CandidateSet]):
    """Pick the first acceptable Kroger-round-robin candidate per item.

    Keep ordering. If the first acceptable product exceeds the remaining budget,
    try later candidates. Never silently omit an item; block cart submission
    if any item cannot be matched.
    """
    if len(plan.items) != len(pools):
        raise ValueError("Exactly one candidate pool is required per item")
    draft = BasketDraft(budget=money(plan.budget) if plan.budget is not None else None)
    for index, (item, pool) in enumerate(zip(plan.items, pools)):
        selected = None
        for product in pool.candidates:
            decision = check_product(item, product, plan)
            if decision.status != "pass":
                continue
            try:
                price = money(product.get("price"))
            except (TypeError, ValueError, ArithmeticError):
                continue
            if not price.is_finite() or price <= 0:
                continue
            qty = package_quantity(item, product)
            if qty is None:
                continue
            upc = str(product.get("upc") or "")
            if not upc.isdigit():
                continue
            if draft.budget is not None and draft.subtotal + price * qty > draft.budget:
                continue
            selected = BasketLine(index, item.name, product, qty, price,
                                  decision.status, list(decision.reasons))
            break
        if selected is None:
            draft.unresolved.append(
                f"{item.name}: no confidently matched product with verified package size, positive price and sufficient budget"
            )
        else:
            draft.lines.append(selected)
    return draft


def to_kroger_cart_items(draft: BasketDraft, modality: str):
    if modality not in {"PICKUP", "DELIVERY"}:
        raise ValueError("modality must be PICKUP or DELIVERY")
    if not draft.complete:
        raise ValueError("Cannot submit incomplete or over-budget basket")
    result = []
    for line in draft.lines:
        if line.status != "pass" or line.warnings:
            raise ValueError("Basket contains products needing additional review")
        upc = str(line.product.get("upc") or "")
        if not upc.isdigit():
            raise ValueError("Invalid UPC")
        result.append({"upc": upc, "quantity": line.quantity, "modality": modality})
    return result
