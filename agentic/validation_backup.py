"""Final basket checks independent of the LLM's judgment.

Known conflicts and unverifiable safety-critical requirements block auto-add.
Missing optional metadata and inferred quantity estimates are disclosed as
nonblocking notes, not reasons for a second approval step.
"""
from __future__ import annotations

from decimal import Decimal, InvalidOperation
import re
from typing import Any

from .units import package_count


def detect_budget(request: str) -> Decimal | None:
    matches = re.findall(
        r"\b(?:under|below|within|budget(?:\s+of)?|maximum|max|less\s+than|up\s+to)\s*\$\s*(\d+(?:\.\d{1,2})?)",
        request.lower(),
    )
    return Decimal(matches[0]) if matches else None


def needs_no_refrigeration(request: str) -> bool:
    return bool(re.search(
        r"\b(?:no\s+(?:refrigerator|refrigeration|fridge)|without\s+(?:a\s+)?"
        r"(?:fridge|refrigerator|refrigeration)|shelf[ -]stable\s+(?:food|meals|snacks))\b",
        request.lower(),
    ))


def _words(value: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(value).lower()).strip()


def _texts(value: Any) -> list[str]:
    """Unpack possible API ingredient/allergen formats without assuming schema."""
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, (list, tuple)):
        return [text for part in value for text in _texts(part)]
    if isinstance(value, dict):
        return [text for part in value.values() for text in _texts(part)]
    return [str(value)]


def _ingredient_texts(product: dict) -> list[str]:
    raw = product.get("raw") if isinstance(product.get("raw"), dict) else {}
    fields = ("ingredients", "ingredientStatement", "ingredientStatements", "ingredientsDescription")
    found = [text for key in fields for text in _texts(raw.get(key))]
    for item in raw.get("items") or []:
        if isinstance(item, dict):
            found.extend(text for key in fields for text in _texts(item.get(key)))
    return found


def _affirmative_mention(text: str, pattern: str) -> bool:
    """Exclude plain negative/free-from statements, but not may-contain warnings."""
    for match in re.finditer(pattern, text.lower(), flags=re.I):
        before = text[max(0, match.start() - 50):match.start()].lower()
        after = text[match.end():match.end() + 14].lower()
        if re.search(r"(?:\b(?:no|without|free\s+from|free\s+of|does\s+not\s+contain|not\s+contain|contains\s+no)\s+)$", before):
            continue
        if re.match(r"[-\s]*free\b", after):
            continue
        if re.match(r"\s*[:=]\s*(?:false|no|absent|0|does not contain|not present)\b", after):
            continue
        return True
    return False


# Recognized target vocabulary; don't mistake missing metadata for proof of safety.
ALLERGENS = {
    "peanut": r"\bpeanuts?\b",
    "tree nut": r"\b(?:tree[ -]nuts?|almonds?|cashews?|walnuts?|pecans?|pistachios?|hazelnuts?|macadamias?)\b",
    "milk": r"\b(?:milk|dairy|casein|whey)\b",
    "egg": r"\beggs?\b",
    "wheat": r"\bwheat\b",
    "soy": r"\b(?:soy|soya|soybean)\b",
    "sesame": r"\bsesame\b",
    "fish": r"\b(?:fish|salmon|tuna|cod)\b",
    "shellfish": r"\b(?:shellfish|shrimp|prawn|crab|lobster)\b",
}


def _target_pattern(term: str) -> str:
    term = _words(term)
    if term in {"nuts", "nut", "nut free", "no nuts"}:
        return r"\b(?:nuts?|peanuts?|tree[ -]nuts?|almonds?|cashews?|walnuts?|pecans?|pistachios?|hazelnuts?|macadamias?)\b"
    if term in {"dairy", "dairy products"}:
        return ALLERGENS["milk"]
    for name, rx in ALLERGENS.items():
        if term in {name, name + "s"}:
            return rx
    if term in {"onion", "onions"}:
        return r"\bonions?\b"
    return r"\b" + re.escape(term).replace(r"\ ", r"\s+") + r"\b"


def _known_allergen_conflict(allergens: Any, pattern: str) -> bool:
    """Handle Kroger-style named allergen records including explicit negatives."""
    if isinstance(allergens, (list, tuple)):
        return any(_known_allergen_conflict(x, pattern) for x in allergens)
    if isinstance(allergens, dict):
        label = " ".join(str(allergens.get(key) or "") for key in
                         ("name", "allergen", "allergenName", "type", "description"))
        if label and _affirmative_mention(label, pattern):
            for key in ("contains", "present", "isPresent", "value", "status"):
                if key in allergens:
                    value = str(allergens[key]).strip().lower()
                    if value in {"false", "no", "none", "absent", "free", "not present", "0"}:
                        return False
                    if value in {"true", "yes", "contains", "present", "may contain", "1"}:
                        return True
            return True  # Named as present without an explicit negative.
        for key, value in allergens.items():
            if _affirmative_mention(str(key), pattern):
                if str(value).strip().lower() in {"false", "no", "none", "absent", "0"}:
                    continue
                return True
            if _known_allergen_conflict(value, pattern):
                return True
        return False
    if isinstance(allergens, str):
        return _affirmative_mention(allergens, pattern)
    return False


def _reported_conflict(product: dict, pattern: str) -> bool:
    title = str(product.get("description") or "")
    # A plant milk's title is not itself proof of dairy. Still inspect its
    # ingredients, reported allergen fields, and any remaining dairy wording.
    if pattern == ALLERGENS["milk"]:
        title = re.sub(r"\b(?:almond|oat|soy|coconut|rice|cashew|pea|plant[ -]?based)\s+milk\b", "", title, flags=re.I)
    evidence = [title, *_ingredient_texts(product),
                *_texts(product.get("allergens_description"))]
    return (any(_affirmative_mention(t, pattern) for t in evidence)
            or _known_allergen_conflict(product.get("allergens"), pattern))


def _free_from_claim(product: dict, pattern: str) -> bool:
    # Supplier/catalog claims are evidence, but still not independent certification.
    texts = [str(product.get("description") or ""),
             * _texts(product.get("allergens_description"))]
    for text in texts:
        for match in re.finditer(pattern, text.lower(), flags=re.I):
            pre = text[max(0, match.start() - 35):match.start()].lower()
            post = text[match.end():match.end() + 8].lower()
            if re.search(r"(?:\b(?:no|without|free\s+from|free\s+of|does\s+not\s+contain)\s+)$", pre):
                return True
            if re.match(r"[-\s]*free\b", post):
                return True
    return False


def _allergy_targets(requirements: dict, request: str) -> set[str]:
    # A declared allergy cannot be inferred from an ordinary dislike/exclusion.
    context = " ".join(map(str, requirements.get("dietary") or [])) + " " + request
    if not re.search(r"\b(?:allerg\w*|anaphyla\w*|celiac)\b", context, re.I):
        # Explicit *-free diet labels may also be safety-critical, but are
        # handled separately by the specific dietary checks below.
        return set()
    terms = set()
    for name, pattern in ALLERGENS.items():
        if re.search(pattern, context, re.I):
            terms.add(name)
    # If the allergy is declared separately from the excluded ingredient list.
    for excluded in requirements.get("excluded_ingredients") or []:
        for name, pattern in ALLERGENS.items():
            if re.search(pattern, str(excluded), re.I):
                terms.add(name)
    if re.search(r"\bnuts?\b", context, re.I):
        terms.update({"peanut", "tree nut"})
    return terms


def validate_proposal(proposal: dict, requirements: dict | None, registry: dict,
                      request: str, modality="PICKUP") -> dict:
    blocks: list[str] = []
    notes: list[str] = []  # Informational; not an additional approval gate.
    lines: list[dict] = []
    if requirements is None:
        return {"ok": False, "status": "blocked", "blocks": ["Requirements not recorded"],
                "reviews": [], "lines": [], "subtotal": 0.0}
    if modality not in {"PICKUP", "DELIVERY"}:
        return {"ok": False, "status": "blocked", "blocks": ["Invalid delivery modality"],
                "reviews": [], "lines": [], "subtotal": 0.0}

    budget = detect_budget(request)
    captured = requirements.get("budget")
    if budget is None and captured is not None:
        try:
            budget = Decimal(str(captured))
            if not budget.is_finite() or budget < 0:
                raise InvalidOperation
        except (InvalidOperation, TypeError):
            blocks.append("Invalid recorded budget")
            budget = None
    elif budget is not None and captured is not None:
        try:
            if Decimal(str(captured)) != budget:
                blocks.append("Recorded budget differs from original request")
        except (InvalidOperation, TypeError):
            blocks.append("Invalid recorded budget")

    no_fridge = needs_no_refrigeration(request) or bool(requirements.get("no_refrigeration"))
    if not isinstance(proposal, dict) or not isinstance(proposal.get("items"), list) or not proposal["items"]:
        blocks.append("Basket has no product lines")
        return {"ok": False, "status": "blocked", "blocks": blocks,
                "reviews": [], "lines": [], "subtotal": 0.0}

    explicit = {_words(s) for s in requirements.get("explicit_items", []) if str(s).strip()}
    covered: set[str] = set()
    total = Decimal("0")
    excluded = [str(s).strip() for s in requirements.get("excluded_ingredients") or [] if str(s).strip()]
    dietary = " ".join(map(str, requirements.get("dietary") or [])).lower()
    allergy_targets = _allergy_targets(requirements, request)
    if re.search(r"\bnut[ -]?free\b", dietary + " " + request.lower()):
        allergy_targets.update({"peanut", "tree nut"})
    if re.search(r"\bpeanut[ -]?free\b", dietary + " " + request.lower()):
        allergy_targets.add("peanut")
    if re.search(r"\btree[ -]?nut[ -]?free\b", dietary + " " + request.lower()):
        allergy_targets.add("tree nut")
    if re.search(r"\b(?:allerg\w*|anaphyla\w*)\b", request + " " + dietary, re.I) and not allergy_targets:
        blocks.append("Allergy is mentioned but the prohibited allergen was not clearly identified")

    for index, entry in enumerate(proposal["items"], start=1):
        if not isinstance(entry, dict):
            blocks.append(f"Line {index}: invalid proposal entry")
            continue
        upc = str(entry.get("upc") or "").strip()
        product = registry.get(upc)
        if product is None:
            blocks.append(f"Line {index}: UPC {upc!r} was not returned by Kroger searches")
            continue
        name = str(product.get("description") or "")
        if not name:
            blocks.append(f"Line {index}: missing product description")
        if not upc.isdigit():
            blocks.append(f"Line {index}: invalid UPC")
        if str(product.get("stock_level") or "").upper() in {"OUT_OF_STOCK", "TEMPORARILY_OUT_OF_STOCK", "NONE"}:
            blocks.append(f"Line {index}: out of stock")
        if str(product.get("soldBy") or "").upper() in {"WEIGHT", "POUND"}:
            blocks.append(f"Line {index}: price per weight is not a known package price")
        try:
            cost = Decimal(str(product.get("price")))
            if not cost.is_finite() or cost <= 0:
                raise InvalidOperation
        except (InvalidOperation, TypeError):
            blocks.append(f"Line {index}: no reliable positive price")
            continue
        fulfillment = product.get("fulfillment") or {}
        if isinstance(fulfillment, dict):
            fields = ("curbside", "pickup") if modality == "PICKUP" else ("delivery",)
            found = [fulfillment[k] for k in fields if k in fulfillment]
            if found and not any(x is True for x in found):
                blocks.append(f"Line {index}: selected {modality.lower()} fulfillment is unavailable")
            elif not found:
                notes.append(f"Line {index}: {modality.lower()} fulfillment not confirmed")
        else:
            notes.append(f"Line {index}: fulfillment metadata incomplete")

        source = entry.get("source")
        if source not in {"explicit", "inferred"}:
            blocks.append(f"Line {index}: source must be explicit or inferred")
        chosen = entry.get("packages")
        if isinstance(chosen, bool) or not isinstance(chosen, int) or not 1 <= chosen <= 100:
            blocks.append(f"Line {index}: packages must be a positive integer up to 100")
            continue
        quantity = package_count(
            entry.get("quantity"), entry.get("unit"), product,
            allow_estimate=(source == "inferred"),
            estimated_packages=chosen,
        )
        if not quantity["ok"]:
            blocks.append(f"Line {index}: {quantity['error']}")
            continue
        if chosen != quantity["packages"]:
            blocks.append(f"Line {index}: package count must equal verified value {quantity['packages']}")
            continue
        if quantity.get("assumption"):
            notes.append(f"Line {index}: {quantity['assumption']}")
        if quantity.get("estimated") and source == "inferred":
            notes.append(f"Line {index}: agent-estimated purchase: {chosen} package(s)")

        if any(tag in _words(name) for tag in ("cat food", "dog food", "pet treat", "liqueur", "vodka", "whiskey")):
            blocks.append(f"Line {index}: unrelated product or alcoholic beverage")
        categories = " ".join(map(str, product.get("categories") or [])).lower()
        if any(tag in categories for tag in ("pet food", "pet supplies", "alcoholic beverages")):
            blocks.append(f"Line {index}: excluded product category")

        for forbidden in excluded:
            token = re.sub(r"^(?:no|without|exclude|excluding)\s+", "", _words(forbidden))
            if token and _reported_conflict(product, _target_pattern(token)):
                blocks.append(f"Line {index}: product reports excluded ingredient {token!r}")
        # Require positive evidence for auto-submitting items for declared allergies.
        for allergen in allergy_targets:
            pattern = ALLERGENS[allergen]
            if _reported_conflict(product, pattern):
                blocks.append(f"Line {index}: reported {allergen} conflicts with allergy")
            elif not _free_from_claim(product, pattern):
                blocks.append(f"Line {index}: insufficient evidence of {allergen}-free status for automatic cart addition")

        # A dietary requirement cannot be satisfied by silence in catalog data.
        searchable = " ".join([name, categories, str(product.get("allergens_description") or "")]).lower()
        dietary_checks = {
            "gluten-free": (r"\bgluten[ -]?free\b", r"\bgluten[ -]?free\b"),
            "dairy-free": (r"\b(?:dairy[ -]?free|non[ -]?dairy)\b", r"\b(?:dairy[ -]?free|non[ -]?dairy|vegan)\b"),
            "vegan": (r"\bvegan\b", r"\b(?:vegan|certified vegan)\b"),
        }
        for label, (requested_rx, claim_rx) in dietary_checks.items():
            if re.search(requested_rx, dietary + " " + request.lower()) and not re.search(claim_rx, searchable):
                blocks.append(f"Line {index}: {label} requirement not supported by available product label")

        if no_fridge:
            temperature = str(product.get("temperature") or "").lower()
            if any(term in temperature for term in ("refrigerat", "frozen", "freezer", "chilled")):
                blocks.append(f"Line {index}: refrigerated/frozen product conflicts with no-fridge request")
            elif re.search(r"\b(?:raw chicken|fresh chicken|raw beef|fresh meat|fresh fish|yogurt|fresh milk|whole milk|fresh cheese|ice cream|shell eggs|raw eggs|fresh eggs)\b", name.lower()) and not re.search(r"\b(?:shelf[ -]stable|uht|aseptic|powdered|dry)\b", name.lower()):
                blocks.append(f"Line {index}: potentially perishable product not appropriate for no-fridge trip")
            else:
                notes.append(f"Line {index}: shelf stability after opening not independently confirmed")

        for covered_item in entry.get("covers_explicit") or []:
            label = _words(covered_item)
            if label not in explicit:
                blocks.append(f"Line {index}: unknown explicit item reference {covered_item!r}")
            else:
                covered.add(label)
                if source != "explicit":
                    blocks.append(f"Line {index}: item covering explicit requirement cannot use inferred-quantity fallback")

        total += cost * quantity["packages"]
        lines.append({
            "upc": upc, "ingredient": str(entry.get("ingredient") or ""),
            "description": name, "size": product.get("size"), "price": float(cost),
            "packages": quantity["packages"], "total": float(cost * quantity["packages"]),
            "source": source, "reason": str(entry.get("reason") or ""),
            "image_url": product.get("image_url"), "quantity": entry.get("quantity"),
            "unit": entry.get("unit"), "estimated": bool(quantity.get("estimated")),
            "assumption": quantity.get("assumption"),
        })

    missing = sorted(explicit - covered)
    if missing:
        blocks.append("Explicit items missing from proposed basket: " + ", ".join(missing))
    if budget is not None and total > budget:
        blocks.append(f"Basket ${total:.2f} exceeds budget ${budget:.2f}")
    if not lines:
        blocks.append("No usable grocery lines")
    status = "blocked" if blocks else "ready"
    return {"ok": not blocks, "status": status,
            "blocks": list(dict.fromkeys(blocks)), "reviews": list(dict.fromkeys(notes)),
            "lines": lines, "subtotal": float(total),
            "budget": float(budget) if budget is not None else None}
