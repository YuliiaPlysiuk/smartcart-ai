
"""Compare Kroger, full-text, description-only, and hybrid ranking."""

import csv
import json
import os
from pathlib import Path

from dotenv import load_dotenv
from sentence_transformers import SentenceTransformer

from agent.schemas import ShoppingItem, ShoppingPlan
from app.kroger_client import KrogerClient
from retrieval.candidate_retriever import retrieve_candidates
from ranking.semantic_ranker import SemanticRanker
from ranking.hybrid_ranker import (
    reciprocal_rank_fusion,
    product_key,
)
from ranking.constraint_filter import check_constraints


load_dotenv()

LOCATION_ID = os.getenv("KROGER_LOCATION_ID", "01400513")
OUTPUT = Path("ranking_experiment.json")
LABELS = Path("ranking_labels.csv")


def ids(products):
    return [product_key(p) for p in products]


def ranked_ids(ranked_set):
    return [
        product_key(entry.product)
        for entry in ranked_set.ranked_products
    ]


def main():
    plan = ShoppingPlan(
        goal="grocery shopping",
        items=[
            ShoppingItem(
                name="unsweetened almond milk",
                source="explicit",
            ),
            ShoppingItem(
                name="gluten free bread",
                source="explicit",
            ),
            ShoppingItem(
                name="plain Greek yogurt",
                source="explicit",
            ),
            ShoppingItem(
                name="large eggs",
                source="explicit",
            ),
        ],
    )

    print("Retrieving Kroger candidates...")

    candidate_sets = retrieve_candidates(
        plan=plan,
        kroger=KrogerClient(),
        location_id=LOCATION_ID,
        limit_per_item=20,
    )

    print("Loading semantic model...")

    model = SentenceTransformer(
        "sentence-transformers/all-MiniLM-L6-v2"
    )

    full_ranker = SemanticRanker(
        model=model, text_mode="full"
    )

    description_ranker = SemanticRanker(
        model=model, text_mode="description"
    )

    experiment = []
    label_rows = []

    for candidate_set in candidate_sets:
        query = candidate_set.requested_item
        candidates = candidate_set.candidates

        # Rank all 20, not just the top 10.
        full = full_ranker.rank_candidates(candidate_set)
        description = description_ranker.rank_candidates(
            candidate_set
        )

        hybrid = reciprocal_rank_fusion(
            candidate_set, description
        )

        rankings = {
            "kroger": ids(candidates),
            "semantic_full": ranked_ids(full),
            "semantic_description": ranked_ids(description),
            "hybrid": ranked_ids(hybrid),
        }

        product_records = []

        for product in candidates:
            key = product_key(product)

            constraint = check_constraints(
                query, product
            )

            product_records.append({
                "product_id": key,
                "description": product.get("description"),
                "size": product.get("size"),
                "constraint_status": constraint.status,
                "constraint_reasons": constraint.reasons,
            })

            label_rows.append({
                "query": query,
                "product_id": key,
                "description": product.get("description"),
                "relevance": "",
            })

        experiment.append({
            "query": query,
            "products": product_records,
            "rankings": rankings,
        })

        lookup = {
            p["product_id"]: p for p in product_records
        }

        print("\n" + "=" * 75)
        print("QUERY:", query)
        print("=" * 75)

        for method, ordered_ids in rankings.items():
            print(f"\n{method.upper()}")

            for position, key in enumerate(
                ordered_ids[:10], start=1
            ):
                product = lookup[key]

                print(
                    f"{position:2}. "
                    f"[{product['constraint_status']}] "
                    f"{product['description']}"
                )

    OUTPUT.write_text(
        json.dumps(experiment, indent=2),
        encoding="utf-8",
    )

    # Don't accidentally erase manual labels from a prior run.
    if not LABELS.exists():
        with LABELS.open(
            "w", newline="", encoding="utf-8"
        ) as file:
            writer = csv.DictWriter(
                file,
                fieldnames=[
                    "query",
                    "product_id",
                    "description",
                    "relevance",
                ],
            )

            writer.writeheader()
            writer.writerows(label_rows)

        print(f"\nCreated label template: {LABELS}")
    else:
        print(
            f"\nExisting {LABELS} preserved. "
            "Verify its IDs match this experiment."
        )

    print(f"Saved experiment: {OUTPUT}")


if __name__ == "__main__":
    main()
