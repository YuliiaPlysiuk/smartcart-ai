"""Deterministic unit calculator with opt-in estimated purchases for inferred items.

Unknown package sizes and incompatible dimensions are never fabricated as conversions.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Measure:
    amount: float
    dimension: str


MASS = {
    "mg": .001, "g": 1, "gram": 1, "grams": 1, "kg": 1000,
    "oz": 28.349523125, "ounce": 28.349523125, "ounces": 28.349523125,
    "lb": 453.59237, "lbs": 453.59237, "pound": 453.59237, "pounds": 453.59237,
}
VOLUME = {
    "ml": 1, "milliliter": 1, "milliliters": 1, "l": 1000,
    "liter": 1000, "liters": 1000, "fl oz": 29.5735295625,
    "floz": 29.5735295625, "cup": 236.5882365, "cups": 236.5882365,
    "tsp": 4.92892159, "tbsp": 14.78676478,
    "pt": 473.176473, "pint": 473.176473, "pints": 473.176473,
    "qt": 946.352946, "quart": 946.352946, "quarts": 946.352946,
    "gal": 3785.411784, "gallon": 3785.411784, "gallons": 3785.411784,
}
COUNT = {"ct", "count", "counts", "ea", "each", "piece", "pieces", "egg", "eggs", "dozen", "dozens"}
PACKAGE = {"package", "packages", "pack", "packs", "bag", "bags", "box", "boxes",
           "can", "cans", "jar", "jars", "bottle", "bottles", "carton", "cartons",
           "loaf", "loaves", "tub", "tubs"}


def measure(amount: float, unit: str | None) -> Measure | None:
    try:
        n = float(amount)
    except (ValueError, TypeError):
        return None
    if not math.isfinite(n) or n <= 0:
        return None
    u = " ".join(str(unit or "").lower().replace(".", "").split())
    if u in MASS:
        return Measure(n * MASS[u], "mass")
    if u in VOLUME:
        return Measure(n * VOLUME[u], "volume")
    if u in COUNT:
        return Measure(n * (12 if u.startswith("dozen") else 1), "count")
    return None


_NUM = r"(?:\d+\s+\d+/\d+|\d+/\d+|\d+(?:\.\d+)?)"
_UNITS = sorted(set(MASS) | set(VOLUME) | set(COUNT), key=len, reverse=True)
_UNIT_RX = "|".join(re.escape(x) for x in _UNITS)


def _number(s: str) -> float:
    s = s.strip()
    if " " in s:
        a, b = s.split(" ", 1)
        return float(a) + _number(b)
    if "/" in s:
        a, b = s.split("/", 1)
        return int(a) / int(b)
    return float(s)


def parse_size(text: str | None) -> Measure | None:
    if not text:
        return None
    s = str(text).lower().replace("fluid ounces", "fl oz").replace("fluid ounce", "fl oz")
    s = s.replace("fl. oz.", "fl oz").replace("fl. oz", "fl oz")
    # e.g. 2 x 8 fl oz, 2x1/2 gal
    mul = re.search(rf"(?<!\w)(\d+)\s*[x×]\s*({_NUM})\s*({_UNIT_RX})\b", s)
    if mul:
        m = measure(_number(mul.group(2)), mul.group(3))
        return Measure(m.amount * int(mul.group(1)), m.dimension) if m else None
    match = re.search(rf"(?<!\w)({_NUM})\s*({_UNIT_RX})\b", s)
    return measure(_number(match.group(1)), match.group(2)) if match else None


def package_count(
    quantity: float | None,
    unit: str | None,
    product: dict,
    *,
    allow_estimate: bool = False,
    estimated_packages: int = 1,
) -> dict:
    """Calculate exact package count, or explicitly mark an inferred estimate.

    `allow_estimate` must only be used for ingredients inferred by the agent;
    never use it to override an explicit user quantity. `estimated_packages`
    comes from the agent's judgment, not from a fabricated unit conversion.
    """

    def estimate(reason: str) -> dict:
        if not allow_estimate:
            return {"ok": False, "error": reason}
        if (isinstance(estimated_packages, bool)
                or not isinstance(estimated_packages, int)
                or not 1 <= estimated_packages <= 100):
            return {"ok": False, "error": "Estimated packages must be an integer from 1 to 100"}
        return {"ok": True, "packages": estimated_packages,
                "estimated": True, "assumption": reason}

    if quantity is None:
        if allow_estimate:
            return estimate("No exact ingredient quantity; agent estimated retail packages")
        return {"ok": True, "packages": 1, "estimated": True,
                "assumption": "User did not specify a quantity; assumed one package"}

    try:
        n = float(quantity)
    except (TypeError, ValueError, OverflowError):
        return estimate("Ingredient quantity is not numeric")

    # Never turn zero, negative, or non-finite quantities into purchases.
    if not math.isfinite(n) or n <= 0:
        return {"ok": False, "error": "Quantity must be a positive finite number"}

    u = str(unit or "").strip().lower()
    if u in PACKAGE:
        if not n.is_integer():
            return estimate("Fractional retail-package quantity cannot be verified")
        count = int(n)
    else:
        requested = measure(n, u)
        available = parse_size(product.get("size"))
        if requested is None:
            return estimate(f"Unsupported requested unit: {unit!r}")
        if available is None:
            return estimate(f"Unknown package size: {product.get('size')!r}")
        if requested.dimension != available.dimension:
            return estimate("Requested quantity and package size are in incompatible dimensions")
        count = math.ceil((requested.amount - 1e-8) / available.amount)

    if not 1 <= count <= 100:
        return {"ok": False, "error": "Required retail quantity outside 1..100"}
    return {"ok": True, "packages": count, "estimated": False}
