
import time
from agent.parser import parse_request


def main():
    test_requests = [
        # 1. Simple shopping lists
        "Buy milk, eggs, and bread.",
        "I need 2 gallons of milk, 12 eggs, and 1 loaf of bread.",
        "Get me 3 bananas, 2 pounds of chicken breast, and half a gallon of milk.",
        "Add apples, oranges, and strawberries to my shopping list.",

        # 2. Meal planning with explicit servings
        "I want to make chicken tacos for 4 people.",
        "Get ingredients for spaghetti bolognese for 6 people.",
        "I need everything to make pancakes for 3 people.",
        "Plan groceries for homemade burgers for 8 people.",

        # 3. Meal planning without servings
        "I want to make chicken Alfredo pasta.",
        "Get everything I need for vegetable soup.",
        "I feel like making homemade pizza tonight.",

        # 4. Budget constraints
        "Buy milk, eggs, and bread. Keep it under $15.",
        "I need ingredients for chicken fajitas for 4 people under $25.",
        "Get me healthy breakfast groceries for the week with a $40 budget.",

        # 5. Dietary restrictions and exclusions
        "I want to make tacos for 4 people, but no dairy.",
        "Get ingredients for vegetarian lasagna for 5 people.",
        "Buy snacks without peanuts or tree nuts.",
        "I need gluten-free pasta, dairy-free milk, and vegan cheese.",

        # 6. Preferences
        "Buy organic bananas, free-range eggs, and whole wheat bread.",
        "I prefer low-sodium and low-sugar products. Get me some snacks.",
        "Get the cheapest available milk, eggs, and bread.",

        # 7. Mixed explicit and inferred ingredients
        "I want to make chicken tacos for 4 people. I already have tortillas and salsa, so get everything else.",
        "I need 2 pounds of ground beef for burgers for 6 people. Figure out the other ingredients.",
        "Get ingredients for pancakes for 4 people, but I already have flour, eggs, and milk.",

        # 8. Ambiguous or incomplete requests
        "I need something for dinner tonight.",
        "Get me a few healthy snacks.",
        "Buy some fruit for the week.",

        # 9. Complex combined requests
        "I want to make vegetarian tacos for 5 people under $35. No mushrooms, and I prefer organic vegetables.",
        "Get ingredients for chicken stir-fry for 4 people. I already have rice and soy sauce. Keep it under $30.",
        "I need groceries for breakfast and lunch for 3 people for 5 days. Budget $75, no pork, and prefer high-protein foods."
    ]


    for i, request in enumerate(test_requests, start=1):
        print(f"\n{'=' * 60}")
        print(f"TEST {i}")
        print(f"{'=' * 60}")

        print(f"\nUser request: {request}")

        start = time.perf_counter()

        try:
            # Full pipeline:
            # parser -> llm -> Pydantic validation
            plan = parse_request(request)

            elapsed = time.perf_counter() - start

            print("\nVALIDATED SHOPPING PLAN:")
            print(plan.model_dump_json(indent=4))

            print("\nStatus: PASSED (schema validation)")
            print(f"Execution time: {elapsed:.2f} seconds")

        except Exception as e:
            elapsed = time.perf_counter() - start

            print(f"\nStatus: FAILED")
            print(f"Error: {type(e).__name__}: {e}")
            print(f"Execution time: {elapsed:.2f} seconds")


if __name__ == "__main__":
    main()
