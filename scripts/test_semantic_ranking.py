"""Inspect keyword retrieval versus semantic ranking on real Kroger data.

Run from the project root:
    python -m scripts.test_semantic_ranking

Requires Kroger credentials. Optionally set KROGER_LOCATION_ID in .env.
"""

import json
import os
from pathlib import Path

from dotenv import load_dotenv

from agent.schemas import ShoppingItem, ShoppingPlan
from app.kroger_client import KrogerClient
from ranking.semantic_ranker import SemanticRanker
from retrieval.candidate_retriever import retrieve_candidates


load_dotenv()

LOCATION_ID = os.getenv("KROGER_LOCATION_ID", "01400513")
RETRIEVAL_LIMIT = 20
TOP_K = 10


def main() -> None:
    # A hardcoded plan isolates retrieval + ranking from parser/LLM errors.
    plan = ShoppingPlan(
        goal="grocery shopping",
        items=[
            ShoppingItem(name="unsweetened almond milk", source="explicit"),
            ShoppingItem(name="gluten free bread", source="explicit"),
            ShoppingItem(name="plain Greek yogurt", source="explicit"),
            ShoppingItem(name="large eggs", source="explicit"),
        ],
    )

    print(f"Retrieving Kroger products from location {LOCATION_ID}...")
    candidate_sets = retrieve_candidates(
        plan=plan,
        kroger=KrogerClient(),
        location_id=LOCATION_ID,
        limit_per_item=RETRIEVAL_LIMIT,
    )

    print("Loading embedding model...")
    ranker = SemanticRanker()
    ranked_sets = ranker.rank_all(candidate_sets, top_k=TOP_K)

    for original, ranked in zip(candidate_sets, ranked_sets):
        print("\n" + "=" * 75)
        print(f"REQUEST: {original.requested_item}")
        print(f"RETRIEVED: {len(original.candidates)}")
        print("=" * 75)

        print("\nBEFORE (Kroger keyword-search order)")
        for i, product in enumerate(original.candidates, 1):
            print(
                f"{i:2}. {product.get('description')} "
                f"| {product.get('size')}"
            )

        print("\nAFTER (embedding cosine-similarity order)")
        for result in ranked.ranked_products:
            product = result.product
            print(
                f"{result.rank:2}. score={result.score:.4f} "
                f"| {product.get('description')} "
                f"| {product.get('size')}"
            )

    # Save only normalized product fields, not each original raw API record.
    output = []
    for ranked in ranked_sets:
        data = ranked.model_dump()
        for entry in data["ranked_products"]:
            entry["product"].pop("raw", None)
        output.append(data)

    path = Path("semantic_ranking_results.json")
    path.write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"\nSaved results to {path.resolve()}")


if __name__ == "__main__":
    main()
