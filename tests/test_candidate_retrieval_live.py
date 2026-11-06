
from agent.schemas import ShoppingItem, ShoppingPlan
from app.kroger_client import KrogerClient
from retrieval.candidate_retriever import retrieve_candidates

import json


# Kroger store used for retrieval
LOCATION_ID = "01400513"

# Maximum number of products per requested item
LIMIT_PER_ITEM = 10


def main():

    # 1. Create a shopping plan manually
    # We are testing retrieval, not the LLM parser.

    plan = ShoppingPlan(
        goal="grocery shopping",
        items=[
            ShoppingItem(
                name="whole milk",
                source="explicit",
            ),
            ShoppingItem(
                name="large eggs",
                source="explicit",
            ),
            ShoppingItem(
                name="gluten free bread",
                source="explicit",
            ),
            ShoppingItem(
                name="Greek yogurt",
                source="explicit",
            ),
            ShoppingItem(
                name="bananas",
                source="explicit",
            ),
        ],
    )

    # 2. Initialize the REAL Kroger client
    kroger = KrogerClient()

    # 3. Run your CURRENT candidate retrieval pipeline
    results = retrieve_candidates(
        plan=plan,
        kroger=kroger,
        location_id=LOCATION_ID,
        limit_per_item=LIMIT_PER_ITEM,
    )

    # 4. Display what the pipeline returned
    for candidate_set in results:

        print("\n" + "=" * 75)
        print(f"USER REQUEST: {candidate_set.requested_item}")
        print(f"SEARCH QUERY: {candidate_set.retrieval_query}")
        print(f"PRODUCTS FOUND: {len(candidate_set.candidates)}")
        print("=" * 75)

        for i, product in enumerate(
            candidate_set.candidates,
            start=1,
        ):

            print(f"\n{i}. {product.get('description')}")
            print(f"   Brand: {product.get('brand')}")
            print(f"   Size: {product.get('size')}")
            print(f"   Price: {product.get('price')}")
            print(f"   Stock: {product.get('stock_level')}")
            print(f"   Product ID: {product.get('product_id')}")

    # 5. Save results so we can inspect them later

    output = []

    for result in results:
        candidate_set = result.model_dump()

        for product in candidate_set["candidates"]:
            product.pop("raw", None)

        output.append(candidate_set)
        
    with open(
        "candidate_results.json",
        "w",
        encoding="utf-8",
    ) as file:
        json.dump(output, file, indent=2)

    print("\nResults saved to candidate_results.json")


if __name__ == "__main__":
    main()
