
"""Conservative checks for a few explicit grocery attributes."""

import re
from typing import Literal

from pydantic import BaseModel


class ConstraintResult(BaseModel):
    status: Literal["pass", "reject", "review"]
    reasons: list[str]


def contains(text: str, phrase: str) -> bool:
    # Handles both spaces and hyphens in phrases.
    pattern = r"\b" + re.escape(phrase).replace(
        r"\ ", r"[\s-]+"
    ) + r"\b"

    return re.search(pattern, text, re.IGNORECASE) is not None


def check_constraints(
    requested_item: str,
    product: dict,
) -> ConstraintResult:
    query = requested_item.lower()
    description = str(
        product.get("description") or ""
    ).lower()

    reasons = []
    needs_review = False

    # Explicit gluten-free requirement
    if contains(query, "gluten free"):
        if not contains(description, "gluten free"):
            needs_review = True
            reasons.append(
                "Gluten-free claim not established by title"
            )

    # Explicit unsweetened requirement
    if contains(query, "unsweetened"):
        if (
            contains(description, "sweetened")
            and not contains(description, "unsweetened")
        ):
            reasons.append(
                "Product explicitly says sweetened"
            )
            return ConstraintResult(
                status="reject", reasons=reasons
            )

        if not (
            contains(description, "unsweetened")
            or contains(description, "unsweet")
        ):
            needs_review = True
            reasons.append(
                "Unsweetened claim not established by title"
            )

    # Plain yogurt: detect obvious flavored alternatives.
    if contains(query, "plain") and contains(query, "yogurt"):
        flavors = ["vanilla", "honey", "strawberry", "blueberry"]

        if any(contains(description, f) for f in flavors):
            reasons.append(
                "Product title indicates a flavored yogurt"
            )
            return ConstraintResult(
                status="reject", reasons=reasons
            )

        if not contains(description, "plain"):
            needs_review = True
            reasons.append(
                "Plain yogurt not established by title"
            )

    # Large eggs are not the same as extra-large eggs.
    if contains(query, "large eggs") or contains(query, "large egg"):
        if contains(description, "extra large"):
            return ConstraintResult(
                status="reject",
                reasons=["Extra-large eggs do not match large eggs"],
            )

        if not contains(description, "large"):
            needs_review = True
            reasons.append(
                "Egg size cannot be confirmed from title"
            )

    return ConstraintResult(
        status="review" if needs_review else "pass",
        reasons=reasons,
    )
