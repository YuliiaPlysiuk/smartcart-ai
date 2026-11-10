"""Conservative retail package sizing. No guessed weight-to-volume conversions.

Supports comparable mass, volume, and item counts. A Kroger size is typically
one retail package, not a recipe serving. Unknown sizes return None.
"""
import math
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Measure:
    amount: float
    dimension: str  # g, ml, count


MASS = {"mg": 0.001, "g": 1, "gram": 1, "grams": 1, "kg": 1000,
        "oz": 28.349523125, "ounce": 28.349523125, "ounces": 28.349523125,
        "lb": 453.59237, "lbs": 453.59237, "pound": 453.59237, "pounds": 453.59237}
VOLUME = {"ml": 1, "milliliter": 1, "milliliters": 1, "l": 1000, "liter": 1000,
          "liters": 1000, "fl oz": 29.5735295625, "floz": 29.5735295625,
          "fluid ounce": 29.5735295625, "fluid ounces": 29.5735295625,
          "cup": 236.5882365, "cups": 236.5882365,
          "pt": 473.176473, "pint": 473.176473, "pints": 473.176473,
          "qt": 946.352946, "quart": 946.352946, "quarts": 946.352946,
          "gal": 3785.411784, "gallon": 3785.411784, "gallons": 3785.411784,
          "tbsp": 14.786764781, "tablespoon": 14.786764781, "tablespoons": 14.786764781,
          "tsp": 4.928921594, "teaspoon": 4.928921594, "teaspoons": 4.928921594}
COUNT = {"ct", "count", "counts", "ea", "each", "piece", "pieces", "unit", "units",
         "egg", "eggs", "dozen", "dozens", "pack", "packs", "package", "packages",
         "bottle", "bottles", "can", "cans", "jar", "jars", "box", "boxes",
         "loaf", "loaves", "bulb", "bulbs", "carton", "cartons"}


def unit_measure(amount: float, unit: str | None) -> Measure | None:
    if amount is None or not math.isfinite(float(amount)) or float(amount) <= 0:
        return None
    unit = (unit or "").strip().lower().replace(".", "")
    if unit in MASS:
        return Measure(float(amount) * MASS[unit], "g")
    if unit in VOLUME:
        return Measure(float(amount) * VOLUME[unit], "ml")
    if unit in COUNT:
        return Measure(float(amount) * (12 if unit in {"dozen", "dozens"} else 1), "count")
    return None


def parse_package_size(text: str | None) -> Measure | None:
    """Parse simple sizes: '1 lb', '16 oz', '12 ct', '2 x 8 fl oz'.

    Ambiguous sizes such as 'Family size' deliberately return None.
    """
    if not text:
        return None
    value = str(text).lower().replace("fluid ounces", "fl oz").replace("fluid ounce", "fl oz")
    value = value.replace("fl. oz.", "fl oz").replace("fl. oz", "fl oz")
    unit_pat = (r"fl\s*oz|floz|fluid ounces?|milliliters?|grams?|ounces?|pounds?|"
                r"gallons?|quarts?|pints?|liters?|dozens?|count|packs?|ct|ea|"
                r"kg|mg|ml|lbs?|oz|lb|qt|pt|gal|g|l")
    multipack = re.search(rf"(?<!\w)(\d+)\s*[x×]\s*(\d+(?:\.\d+)?)\s*({unit_pat})\b", value)
    if multipack:
        measure = unit_measure(float(multipack.group(2)), multipack.group(3))
        return Measure(measure.amount * int(multipack.group(1)), measure.dimension) if measure else None
    match = re.search(rf"(?<!\w)(\d+(?:\.\d+)?)\s*({unit_pat})\b", value)
    return unit_measure(float(match.group(1)), match.group(2)) if match else None


def packages_needed(quantity: float | None, unit: str | None, product: dict) -> int | None:
    """Return retail packages needed, or None if safe conversion isn't possible."""
    if quantity is None:
        return 1
    requested = unit_measure(quantity, unit)
    if requested is None:
        return None
    package = parse_package_size(product.get("size"))
    u = (unit or "").strip().lower()
    # For package counts, a normal SKU without a known multipack means one pack.
    if u in {"package", "packages", "pack", "packs", "box", "boxes", "bottle", "bottles",
             "can", "cans", "jar", "jars", "loaf", "loaves", "bulb", "bulbs", "carton", "cartons"}:
        if not float(quantity).is_integer():
            return None
        return int(quantity)
    if package is None or package.dimension != requested.dimension:
        return None
    return math.ceil((requested.amount - 1e-9) / package.amount)
