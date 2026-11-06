"""Live Kroger candidate-retrieval smoke test.

From the project root:
    python -m scripts.test_candidate_retrieval

Requires valid KROGER_CLIENT_ID and KROGER_CLIENT_SECRET in .env.
"""

import os

from agent.schemas import ShoppingItem, ShoppingPlan
from app.kroger_client import KrogerClient
from retrieval.candidate_retriever import retrieve_candidates


def main() -> None:
    kroger = KrogerClient()
    location_id = os.getenv("KROGER_LOCATION_ID")

    if not location_id:
        zip_code = os.getenv("KROGER_TEST_ZIP", "45202")
        locations = kroger.find_locations(zip_code, limit=5).get("data") or []
        if not locations:
            raise RuntimeError(f"No Kroger locations found near {zip_code}")
        location_id = locations[0]["locationId"]

    print(f"Searching Kroger location: {location_id}")

    plan = ShoppingPlan(
        goal="grocery shopping",
        items=[
        ShoppingItem(name="milk", source="explicit"),
        #ShoppingItem(name="eggs", source="explicit"),
        #ShoppingItem(name="bread", source="explicit"),
        ],
    )

    for result in retrieve_candidates(plan, kroger, location_id, limit_per_item=50):
        print(f"\n{result.requested_item.upper()} — {len(result.candidates)} candidates")
        print(f"Search query: {result.retrieval_query}")
        for i, product in enumerate(result.candidates, 1):
            print(
                f"{i:2}. {product['description']} "
                f"| {product.get('size')} "
                f"| ${product.get('price')} "
                f"| ID {product.get('product_id')}"
            )


if __name__ == "__main__":
    main()
