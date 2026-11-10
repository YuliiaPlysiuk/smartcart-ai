"""Run local Qwen vs OpenAI planning comparison, no Kroger/cart calls.

Examples:
    python -m scripts.test_planning_models --provider openai --max-cases 3
    python -m scripts.test_planning_models --provider ollama --max-cases 3
    python -m scripts.test_planning_models --provider openai --max-cases 18
"""
import argparse
import json
import os
from pathlib import Path

from agent.parser import parse_request

CASES = [
    ("simple", "Buy milk, bread, and eggs."),
    ("simple", "Buy 2 lb strawberries and one dozen large eggs."),
    ("simple", "Get unsweetened almond milk and plain Greek yogurt."),
    ("simple", "Buy pasta, tomatoes, and bread, under $20."),
    ("recipe", "Get ingredients for lasagna for 8 people."),
    ("recipe", "Plan chicken tacos for 6 people, excluding onions."),
    ("recipe", "Plan a vegetarian chili dinner for 10 people."),
    ("recipe", "What groceries do I need for pancakes and fruit for 4?"),
    ("family", "Plan three simple dinners for two adults and two children."),
    ("family", "Buy lunch supplies for 2 adults and 3 kids for five school days."),
    ("family", "Plan affordable breakfasts for a family of five for a week."),
    ("family", "Plan a birthday picnic for 12 people under $100."),
    ("trip", "Plan food for a 3-day camping trip for 2 adults and 3 children, no refrigerator, portable stove, $120 budget."),
    ("trip", "Give me car snacks for 4 people on an 8-hour road trip without refrigeration."),
    ("trip", "Plan simple shelf-stable breakfasts and lunches for a 2-day hiking trip for 3 people."),
    ("trip", "Find food for a hotel stay for 2 adults for 3 days with only a kettle, no fridge."),
    ("constraints", "Plan vegan dinners for 4 with no peanuts, under $45."),
    ("constraints", "Get ingredients for gluten-free pasta salad for six, no dairy."),
]


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--provider", choices=["openai", "ollama"], default="openai")
    p.add_argument("--max-cases", type=int, default=3)
    p.add_argument("--output", default=None)
    args = p.parse_args()
    if not 1 <= args.max_cases <= len(CASES):
        p.error(f"--max-cases must be 1..{len(CASES)}")
    os.environ["LLM_PROVIDER"] = args.provider
    path = Path(args.output or f"planning_{args.provider}_{args.max_cases}.json")
    if path.exists():
        p.error(f"{path} already exists. Provide a different --output.")
    records = []
    for index, (category, user_request) in enumerate(CASES[:args.max_cases], start=1):
        print(f"\n[{index}/{args.max_cases}] {category}: {user_request}", flush=True)
        try:
            plan = parse_request(user_request)
            record = {"case_id": index, "category": category,
                      "user_request": user_request, "plan": plan.model_dump(), "error": None}
            print(f"  {len(plan.items)} items, {len(plan.meals)} planned meals")
            print(plan.model_dump_json(indent=2))
        except Exception as exc:
            record = {"case_id": index, "category": category,
                      "user_request": user_request, "plan": None,
                      "error": f"{type(exc).__name__}: {exc}"}
            print(f"  ERROR: {record['error']}")
        records.append(record)
        path.write_text(json.dumps(records, indent=2), encoding="utf-8")
    print(f"\nSaved {path}. Review quantities and meal completeness manually.")


if __name__ == "__main__":
    main()
