"""Quality-aware grocery basket optimization using Kroger's normalized products.

Uses existing selection.constraints.check_product(item, product, plan).
No LLM or embedding model is called here. One SKU per requested item;
multiple units of that SKU are allowed. Budget search is bounded beam DP,
so it is an approximation rather than a proof of global optimality.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal, ROUND_HALF_UP
import math

from selection.constraints import check_product
from selection.quantity_utils import packages_needed


def price_of(value) -> Decimal | None:
    try:
        value = Decimal(str(value))
        if value.is_finite() and value > 0:
            return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except (TypeError, ValueError, ArithmeticError):
        pass
    return None


def adjusted_rating(product: dict, baseline: float = 4.1, prior_reviews: int = 40) -> float:
    """Bayesian-smoothed stars. Unknown ratings receive a neutral baseline."""
    try:
        rating = float(product.get("average_rating"))
        count = int(product.get("review_count") or 0)
        if not (1 <= rating <= 5 and count > 0):
            return baseline
        return (count * rating + prior_reviews * baseline) / (count + prior_reviews)
    except (TypeError, ValueError):
        return baseline


@dataclass(frozen=True)
class Option:
    item_index: int
    requested_item: str
    product: dict
    packages: int
    price_each: Decimal
    total_price: Decimal
    quality: float
    score: float
    reason: str


@dataclass
class OptimizedBasket:
    options: list[Option] = field(default_factory=list)
    unresolved: list[str] = field(default_factory=list)
    budget: Decimal | None = None

    @property
    def subtotal(self) -> Decimal:
        return sum((o.total_price for o in self.options), Decimal("0"))

    @property
    def complete(self) -> bool:
        return bool(self.options) and not self.unresolved and (self.budget is None or self.subtotal <= self.budget)


def candidate_options(plan, item_index: int, pool, top_n: int = 12) -> list[Option]:
    """Produce valid, priced, appropriately sized candidates for one item."""
    item = plan.items[item_index]
    interim = []
    for rank, product in enumerate(pool.candidates):
        decision = check_product(item, product, plan)
        if decision.status != "pass":
            continue
        # Items explicitly unavailable should not be suggested.
        stock = str(product.get("stock_level") or "").upper()
        if stock in {"TEMPORARILY_OUT_OF_STOCK", "OUT_OF_STOCK"}:
            continue
        # Weight-priced goods cannot safely be treated as package-priced.
        if str(product.get("soldBy") or "").upper() in {"WEIGHT", "POUND"}:
            continue
        upc = str(product.get("upc") or "")
        if not upc.isdigit():
            continue
        price = price_of(product.get("price"))
        if price is None:
            continue
        count = packages_needed(item.quantity, item.unit, product)
        if count is None or count < 1 or count > 100:
            continue
        total = price * count
        quality = adjusted_rating(product)
        interim.append((rank, product, count, price, total, quality))
    if not interim:
        return []
    cheapest = min(entry[4] for entry in interim)
    options = []
    for rank, product, count, price, total, quality in interim:
        # Pay proportionally for quality; avoid rewarding a $0.49 discount as
        # if it were vastly more important than a $10 discount.
        premium = max(0.0, float(total / cheapest) - 1.0)
        quality_score = max(0.0, min(1.0, (quality - 3.0) / 2.0))
        position = 1 / (rank + 1)
        # Rank is a modest tie breaker only. Hard constraints precede scores.
        score = 2.2 * quality_score - 0.75 * math.log1p(premium) + 0.05 * position
        options.append(Option(item_index, item.name, product, count, price, total,
                              quality, score, f"{count} package(s); adjusted rating {quality:.2f}/5; total ${total:.2f}"))
    options.sort(key=lambda o: (-o.score, o.total_price, str(o.product.get("upc"))))
    # Keep the cheapest candidate even when not in the top_n options.
    cheapest_option = min(options, key=lambda o: o.total_price)
    selected = options[:top_n]
    if cheapest_option not in selected:
        selected[-1] = cheapest_option
    return selected


def optimize_basket(plan, pools, per_item: int = 12, beam_width: int = 500) -> OptimizedBasket:
    """Select one suitable SKU per item while balancing quality and budget.

    If a complete basket isn't feasible, return incomplete rather than silently
    deleting items or exceeding a stated budget.
    """
    if len(plan.items) != len(pools):
        raise ValueError("One candidate pool per shopping-plan item is required")
    budget = price_of(plan.budget) if plan.budget is not None else None
    if plan.budget is not None and budget is None:
        return OptimizedBasket(unresolved=["Budget must be positive"], budget=Decimal("0"))
    all_options = [candidate_options(plan, i, pool, per_item) for i, pool in enumerate(pools)]
    unresolved = [f"{item.name}: no verified quantity-compatible product at a known price"
                  for item, opts in zip(plan.items, all_options) if not opts]
    if unresolved:
        return OptimizedBasket(unresolved=unresolved, budget=budget)

    if budget is None:
        return OptimizedBasket(options=[opts[0] for opts in all_options])

    # Beam search retains higher-quality and inexpensive alternatives per stage.
    # It is bounded and deterministic, but not guaranteed to find the global optimum.
    states = [(Decimal("0"), 0.0, [])]
    for options in all_options:
        expanded = []
        for cost, score, selected in states:
            for option in options:
                next_cost = cost + option.total_price
                if next_cost <= budget:
                    expanded.append((next_cost, score + option.score, selected + [option]))
        if not expanded:
            return OptimizedBasket(
                unresolved=["No complete basket fits the budget with the available matched products"],
                budget=budget,
            )
        # Preserve a diversity of costs instead of pruning to quality alone.
        expanded.sort(key=lambda s: (-s[1], s[0]))
        best_by_dollar = {}
        for state in expanded:
            bucket = int(state[0] * 2)  # $0.50 buckets
            if bucket not in best_by_dollar:
                best_by_dollar[bucket] = state
        states = sorted(best_by_dollar.values(), key=lambda s: (-s[1], s[0]))[:beam_width]
    best = max(states, key=lambda s: (s[1], -s[0]))
    return OptimizedBasket(options=best[2], budget=budget)


def to_cart_items(basket: OptimizedBasket, modality: str = "PICKUP") -> list[dict]:
    if not basket.complete:
        raise ValueError("Incomplete basket; do not submit to Kroger")
    if modality not in {"PICKUP", "DELIVERY"}:
        raise ValueError("Invalid cart modality")
    return [{"upc": str(o.product["upc"]), "quantity": o.packages, "modality": modality}
            for o in basket.options]
