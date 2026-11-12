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
    """Extract ingredient statements without confusing other metadata with ingredients."""
    raw = product.get("raw") if isinstance(product.get("raw"), dict) else {}
    fields = ("ingredients", "ingredientStatement", "ingredientStatements", "ingredientsDescription")
    parents = [raw]
    for key in ("nutritionInformation", "nutrition", "productInformation"):
        if isinstance(raw.get(key), dict):
            parents.append(raw[key])
    for item in raw.get("items") or []:
        if not isinstance(item, dict):
            continue
        parents.append(item)
        if isinstance(item.get("nutritionInformation"), dict):
            parents.append(item["nutritionInformation"])
    return [text for parent in parents for key in fields for text in _texts(parent.get(key))]


def _allergen_text_evidence(text: str, pattern: str) -> tuple[bool, bool]:
    """Return (positive/conflict, explicit-negative) allergen mentions.

    Context applies to lists: "Free From: Milk, Peanuts, Soy" is negative
    for all three; "May Contain: Peanuts" is positive. Separate statements
    can disagree: the caller always gives a positive warning precedence.
    """
    value = str(text or "")
    positive = negative = False
    # The last *cue* in the current clause determines how a name is used.
    cues = re.compile(
        r"\b(?:"
        r"(?P<negative>free\s+from|free\s+of|does\s+not\s+contain|"
        r"not\s+contain|contains\s+no|without|no)"
        r"|(?P<positive>may\s+(?:also\s+)?contain|contains?|"
        r"traces\s+of|processed\s+(?:on|in|with)|"
        r"shared\s+equipment|cross[ -]?contact|"
        r"manufactured\s+in\s+a\s+facility|could\s+contain)"
        r")\b",
        re.I,
    )
    for match in re.finditer(pattern, value, flags=re.I):
        # A semicolon, full stop, or new line ends the scope of a declaration.
        segment_start = max(value.rfind(char, 0, match.start()) for char in ";.\n!?" ) + 1
        before = value[segment_start:match.start()].lower()
        after = value[match.end():match.end() + 35].lower()
        negated_free = bool(re.search(r"\bnot\s+(?:free\s+from|free\s+of)\b", before))
        suffix_free = bool(re.match(r"[-\s]*free\b", after))
        if suffix_free and re.search(r"\bnot\s+$", before):
            positive = True
            continue
        if suffix_free:
            negative = True
            continue
        explicit_status = re.match(
            r"\s*[:=]\s*(free\s+from|free\s+of|not\s+present|"
            r"absent|false|no|none|0|does\s+not\s+contain)\b", after,
        )
        if explicit_status:
            negative = True
            continue
        found_cues = list(cues.finditer(before))
        if found_cues:
            last = found_cues[-1]
            if last.lastgroup == "negative" and not negated_free:
                negative = True
            else:
                positive = True
        else:
            # Bare product/ingredient mentions are not negative evidence.
            positive = True
    return positive, negative


def _affirmative_mention(text: str, pattern: str) -> bool:
    """Backward-compatible predicate: free-from text is not a conflict."""
    return _allergen_text_evidence(text, pattern)[0]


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


# Common formats for Kroger / supplier allergen status values.
_NEGATIVE_STATUSES = {
    "false", "no", "none", "absent", "free", "free from", "free of",
    "not present", "not detected", "does not contain", "contains no",
    "negative", "0", "allergen free", "allergen-free",
}
_POSITIVE_STATUSES = {
    "true", "yes", "present", "contains", "contain", "may contain",
    "may also contain", "possible", "positive", "1", "traces",
}
_NAME_KEYS = {"name", "allergen", "allergenname", "allergen_name", "type", "description"}
_STATUS_KEYS = {"contains", "present", "ispresent", "value", "status", "allergenstatus", "allergen_status"}


def _status_evidence(value: Any) -> tuple[bool, bool] | None:
    """Interpret an allergen boolean/status, not an arbitrary ingredient string."""
    if isinstance(value, bool):
        return (value, not value)
    if isinstance(value, (int, float)) and value in (0, 1):
        return (bool(value), not bool(value))
    if not isinstance(value, str):
        return None
    status = re.sub(r"[\s_-]+", " ", value.strip().casefold())
    if status in _NEGATIVE_STATUSES:
        return False, True
    if status in _POSITIVE_STATUSES:
        return True, False
    return None


def _allergen_record_evidence(value: Any, pattern: str) -> tuple[bool, bool]:
    """Read structured allergen records without losing a Free From status.

    Both values are accumulated, so a 'may contain' warning can never be
    overridden by a separate free-from claim.
    """
    if isinstance(value, str):
        return _allergen_text_evidence(value, pattern)
    if isinstance(value, (list, tuple)):
        outcomes = [_allergen_record_evidence(part, pattern) for part in value]
        return any(p for p, n in outcomes), any(n for p, n in outcomes)
    if not isinstance(value, dict):
        return False, False

    positive = negative = False
    fields = {str(key).casefold(): part for key, part in value.items()}
    labels = [str(v) for k, v in fields.items() if k in _NAME_KEYS and isinstance(v, str)]
    label = "; ".join(labels)
    if label and re.search(pattern, label, re.I):
        # Named record such as {name: Peanuts, status: Free From}.
        statuses = [_status_evidence(v) for k, v in fields.items() if k in _STATUS_KEYS]
        statuses = [s for s in statuses if s is not None]
        if statuses:
            positive |= any(p for p, n in statuses)
            negative |= any(n for p, n in statuses)
            # A contradictory warning in the same record must override its
            # negative status. Do not treat its bare allergen name as positive.
            for text_key in ("description", "details", "statement", "warning"):
                statement = fields.get(text_key)
                if isinstance(statement, str):
                    p, n = _allergen_text_evidence(statement, pattern)
                    positive |= p
                    negative |= n
        else:
            p, n = _allergen_text_evidence(label, pattern)
            positive |= p
            negative |= n
        # Do not recurse over the bare 'Peanuts' name as if it means present.
        for k, v in fields.items():
            if k not in _NAME_KEYS and k not in _STATUS_KEYS:
                p, n = _allergen_record_evidence(v, pattern)
                positive |= p
                negative |= n
        return positive, negative

    for key, part in fields.items():
        # Structured list categories: {freeFrom: [Peanuts, Milk]},
        # {mayContain: [Peanuts]}; keep category meaning attached to entries.
        normalized_key = re.sub(r"[^a-z]+", "", key)
        if normalized_key in {"freefrom", "freeof", "doesnotcontain", "without", "absent"}:
            if any(re.search(pattern, t, re.I) for t in _texts(part)):
                negative = True
            continue
        if normalized_key in {"maycontain", "tracesof", "crosscontact"}:
            if any(re.search(pattern, t, re.I) for t in _texts(part)):
                positive = True
            continue
        if re.search(pattern, key, re.I):
            state = _status_evidence(part)
            if state is not None:
                p, n = state
            elif isinstance(part, dict):
                nested_states = [_status_evidence(v) for k, v in part.items()
                                 if str(k).casefold() in _STATUS_KEYS]
                nested_states = [x for x in nested_states if x is not None]
                if nested_states:
                    p = any(x[0] for x in nested_states)
                    n = any(x[1] for x in nested_states)
                else:
                    p, n = _allergen_record_evidence(part, pattern)
                    if not (p or n):
                        p = True  # Named without a status: don't assert safety.
            else:
                p, n = _allergen_record_evidence(part, pattern)
                if not (p or n):
                    p = True
            positive |= p
            negative |= n
            continue
        p, n = _allergen_record_evidence(part, pattern)
        positive |= p
        negative |= n
    return positive, negative


def _known_allergen_conflict(allergens: Any, pattern: str) -> bool:
    return _allergen_record_evidence(allergens, pattern)[0]


def _product_allergen_evidence(product: dict, pattern: str) -> tuple[bool, bool]:
    title = str(product.get("description") or "")
    # A plant milk's title alone does not prove dairy content.
    if pattern == ALLERGENS["milk"]:
        title = re.sub(
            r"\b(?:almond|oat|soy|coconut|rice|cashew|pea|plant[ -]?based)\s+milk\b",
            "", title, flags=re.I,
        )
    positive = negative = False
    for text in [title, *_ingredient_texts(product)]:
        p, n = _allergen_text_evidence(text, pattern)
        positive |= p
        # Only product-label declarations, not ingredient strings, establish
        # a positive free-from claim for auto-submit.
        if text == title:
            negative |= n
    for key in ("allergens_description", "allergens"):
        p, n = _allergen_record_evidence(product.get(key), pattern)
        positive |= p
        negative |= n
    return positive, negative


def _reported_conflict(product: dict, pattern: str) -> bool:
    return _product_allergen_evidence(product, pattern)[0]


def _free_from_claim(product: dict, pattern: str) -> bool:
    positive, negative = _product_allergen_evidence(product, pattern)
    return negative and not positive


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



# Dietary checks operate on the *food*, not a blanket label requirement.
# A plain apple is inherently plant food; an unlabeled packaged sauce is not
# independently verified vegan/dairy-free/gluten-free merely by its title.
_PLAIN_PLANTS = re.compile(
    r"\b(?:bananas?|apples?|pears?|oranges?|lemons?|limes?|grapes?|"
    r"strawberries|blueberries|raspberries|tomatoes|tomato|cucumbers?|"
    r"carrots?|celery|lettuce|romaine|spinach|broccoli|cauliflower|"
    r"potatoes|avocados?|peppers?|zucchini|onions?|garlic|cilantro|"
    r"parsley|cabbage|mushrooms?)\b", re.I
)
_NOT_PLAIN = re.compile(
    r"\b(?:flavored|flavour|seasoned|marinated|breaded|stuffed|dipped|"
    r"coated|candied|frosted|filled|sauce|soup|meal|kit|dip|candy|"
    r"pie|cake|cookies?|snacks?|chips|smoothie|juice|ice cream|"
    r"yogurt|pudding|salad dressing|mix|with|chocolate)\b", re.I
)
_ANIMAL_INGREDIENTS = re.compile(
    r"\b(?:milk|dairy|whey|casein|lactose|butter|cream|cheese|eggs?|"
    r"honey|gelatin|lard|beef|pork|chicken|turkey|fish|shrimp|"
    r"anchovy|anchovies|carmine|shellac|tallow)\b", re.I
)
_GLUTEN_INGREDIENTS = re.compile(
    r"\b(?:wheat|barley|rye|semolina|spelt|triticale|malt extract|"
    r"malt flour)\b", re.I
)


def _plain_whole_produce(product: dict) -> bool:
    title = str(product.get("description") or "")
    if _NOT_PLAIN.search(title) or not _PLAIN_PLANTS.search(title):
        return False
    categories = " ".join(map(str, product.get("categories") or [])).lower()
    # Where available, department must agree; otherwise require simple title.
    if categories and not any(x in categories for x in ("produce", "fruit", "vegetable")):
        return False
    # Avoid interpreting an unknown compound name as unprocessed produce.
    return len(title.split()) <= 8


def _plain_dry_rice(product: dict) -> bool:
    title = str(product.get("description") or "")
    return (bool(re.search(r"\b(?:plain|white|brown|jasmine|basmati|long grain|short grain)\s+rice\b", title, re.I))
            and not _NOT_PLAIN.search(title)
            and not re.search(r"\b(?:rice cakes?|rice crackers?|rice pudding|rice cereal|ready[- ]to[- ]eat)\b", title, re.I)
            and len(title.split()) <= 9)


def _plain_plant_staple(product: dict) -> bool:
    """Recognize a short list of minimally processed plant staples.

    A title heuristic is not a certification. This is for ordinary dietary
    preferences; declared medical allergies still use independent checks.
    """
    title = str(product.get("description") or "")
    if _NOT_PLAIN.search(title) or re.search(
            r"\b(?:chicken|beef|bacon|ham|pork|fish|cheese|butter|yogurt|cream)\b",
            title, re.I):
        return False
    if len(title.split()) > 10:
        return False
    return bool(re.search(
        r"\b(?:extra virgin olive oil|pure olive oil|olive oil|"
        r"canola oil|vegetable oil|"
        r"(?:dry|dried|uncooked) (?:red |green |brown )?lentils|"
        r"(?:dry|dried|uncooked) (?:black |pinto |kidney |navy |garbanzo )?beans)\b",
        title, re.I,
    ))


def _dietary_problem(product: dict, label: str, *, medical_gluten: bool = False) -> str | None:
    """Return a reason if a product cannot meet a stated dietary requirement.

    Strict where evidence is necessary, but don't require every whole fruit or
    vegetable to advertise a dietary label. The return value is evidence-based,
    not a certification that a packaged product is allergen-safe.
    """
    title = str(product.get("description") or "")
    ingredients = " ".join(_ingredient_texts(product))
    claimed = " ".join([title, " ".join(map(str, product.get("categories") or [])),
                        str(product.get("allergens_description") or "")]).lower()
    plain_produce = _plain_whole_produce(product)
    plain_rice = _plain_dry_rice(product)
    plain_staple = _plain_plant_staple(product)

    if label == "vegan":
        # Titles can reveal animal ingredients even when full ingredients are absent.
        explicit_vegan = bool(re.search(r"\b(?:vegan|certified vegan)\b", claimed))
        if _ANIMAL_INGREDIENTS.search(ingredients):
            return "ingredient statement reports animal-derived ingredients"
        if (re.search(r"\b(?:beef|pork|chicken|turkey|fish|shrimp|egg|honey|"
                      r"cheese|butter|yogurt|gelatin|lard)\b", title, re.I)
                and not explicit_vegan):
            return "product title indicates animal-derived food"
        if explicit_vegan:
            return None
        if plain_produce or plain_rice or plain_staple:
            return None
        if ingredients and not re.search(r"\b(?:natural flavors?|enzymes?|mono(?:-| )?diglycerides?)\b", ingredients, re.I):
            # Available ingredients provide evidence, though not certification.
            return None
        return "vegan suitability lacks adequate product evidence"

    if label == "dairy-free":
        dairy_claim = bool(re.search(r"\b(?:dairy[ -]?free|non[ -]?dairy|milk[ -]?free|vegan)\b", claimed))
        if _reported_conflict(product, ALLERGENS["milk"]) or re.search(
                r"\b(?:cheese|butter|ghee|yogurt|lactose|milkfat|cream cheese)\b", ingredients, re.I):
            return "product reports milk/dairy ingredients"
        if (re.search(r"\b(?:cheese|butter|yogurt|cream cheese)\b", title, re.I)
                and not dairy_claim):
            return "product title indicates dairy"
        if re.search(r"\b(?:dairy[ -]?free|non[ -]?dairy|milk[ -]?free|vegan)\b", claimed):
            return None
        if _free_from_claim(product, ALLERGENS["milk"]) or plain_produce or plain_rice or plain_staple:
            return None
        if ingredients:
            return None
        return "dairy-free suitability lacks ingredient or label evidence"

    if label == "gluten-free":
        if _GLUTEN_INGREDIENTS.search(ingredients):
            return "ingredient statement reports a gluten-source grain"
        if re.search(r"\bgluten[ -]?free\b", claimed):
            return None
        if plain_produce or re.search(r"\b(?:pure |extra virgin )?olive oil\b", title, re.I):
            return None
        if not medical_gluten and (plain_rice or plain_staple):
            return None
        return "gluten-free status not established for this packaged product"
    return None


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
            else:
                # Informational only; not a second approval step.
                notes.append(
                    f"Line {index}: catalog reports {allergen}-free; "
                    "not independently verified for allergy safety"
                )

        # Whole produce need not carry a marketing claim such as "vegan".
        # Processed items still need adequate ingredient/label evidence.
        requested_text = dietary + " " + request.lower()
        dietary_checks = {
            "gluten-free": r"\bgluten[ -]?free\b",
            "dairy-free": r"\b(?:dairy[ -]?free|non[ -]?dairy|no dairy|without dairy)\b",
            "vegan": r"\bvegan\b",
        }
        for label, requested_rx in dietary_checks.items():
            if re.search(requested_rx, requested_text):
                if (_plain_whole_produce(product) or _plain_dry_rice(product)
                        or _plain_plant_staple(product)):
                    notes.append(f"Line {index}: plain plant food inferred from title; product ingredients/certifications not independently verified")
                problem = _dietary_problem(
                    product, label,
                    medical_gluten=bool(re.search(r"\bceliac\b", requested_text)),
                )
                if problem:
                    blocks.append(f"Line {index}: {label}: {problem}")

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
