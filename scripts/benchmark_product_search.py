"""Run 24 real-product retrieval and ranking experiments.

By default runs 4 of 24 cases to avoid surprising LLM/API usage.
Use --max-requests 24 for the full benchmark.
--mode preset tests deterministic ShoppingPlans, independent of the LLM.
--mode llm sends each request to the real parser and displays its generated queries.

Run:
    python -m scripts.benchmark_product_search --max-requests 4
    python -m scripts.benchmark_product_search --max-requests 24
    python -m scripts.benchmark_product_search --mode llm --max-requests 4

Requires .env Kroger credentials and a valid Kroger location.
In LLM mode, the locally configured Ollama/Qwen model must also be running.
"""
import argparse
import csv
import json
import os
from pathlib import Path

from dotenv import load_dotenv

from agent.schemas import ShoppingItem, ShoppingPlan
from app.kroger_client import KrogerClient
from ranking.semantic_ranker import SemanticRanker
from retrieval.candidate_retriever import retrieve_candidates


# Four groups x six requests: explicit, ambiguous, substitution, dietary.
# Test intent/queries are deterministic here. --mode llm lets Qwen generate
# its own ShoppingPlan so you can compare the two stages separately.
CASES = [
    ("explicit", "Buy large eggs.",
     "large eggs", "large eggs", ["grade A large eggs", "large white eggs"]),
    ("explicit", "Buy plain Greek yogurt.",
     "plain Greek yogurt", "plain Greek yogurt", ["plain nonfat Greek yogurt", "plain Greek yogurt tub"]),
    ("explicit", "Buy unsweetened almond milk.",
     "unsweetened almond milk", "unsweetened almond milk", ["unsweetened original almond milk", "almondmilk unsweetened"]),
    ("explicit", "Buy gluten-free sandwich bread.",
     "gluten-free sandwich bread", "gluten-free sandwich bread loaf", ["gluten free bread", "gluten free white sandwich bread"]),
    ("explicit", "Buy low-sodium canned black beans.",
     "low-sodium black beans", "low-sodium canned black beans", ["no salt added black beans", "reduced sodium black beans"]),
    ("explicit", "Buy whole wheat spaghetti.",
     "whole wheat spaghetti", "whole wheat spaghetti pasta", ["whole grain spaghetti", "whole wheat pasta"]),

    ("ambiguous", "Find milk that froths well for cappuccinos.",
     "milk for cappuccinos", "milk suitable for frothing in cappuccinos", ["barista oat milk", "whole milk", "barista almond milk"]),
    ("ambiguous", "Find something crunchy for an afternoon snack.",
     "crunchy snack", "crunchy afternoon snack", ["pretzels", "rice crackers", "popcorn"]),
    ("ambiguous", "Find something for a quick high-protein breakfast.",
     "high-protein breakfast", "quick high-protein breakfast food", ["protein yogurt", "cottage cheese", "protein oatmeal"]),
    ("ambiguous", "Find a convenient lunch for a workday.",
     "convenient lunch", "ready-to-eat workday lunch", ["premade salad bowl", "wrap sandwich", "frozen lunch"]),
    ("ambiguous", "Find something sweet that isn't candy.",
     "sweet snack", "sweet snack that is not candy", ["fruit cups", "yogurt", "granola bars"]),
    ("ambiguous", "Find a filling snack for a road trip.",
     "road trip snack", "portable filling road trip snack", ["trail mix", "protein bars", "nuts"]),

    ("substitution", "I need something to replace dairy milk in coffee.",
     "milk replacement for coffee", "non-dairy milk replacement for coffee", ["barista oat milk", "oat milk", "almond milk"]),
    ("substitution", "Find an alternative to regular ground beef for burgers.",
     "ground beef substitute", "burger patty alternative to regular ground beef", ["plant based burger patties", "turkey burgers", "veggie burgers"]),
    ("substitution", "Find something I can use instead of sour cream on tacos.",
     "sour cream alternative", "taco topping to replace sour cream", ["plain Greek yogurt", "dairy free sour cream", "vegan sour cream"]),
    ("substitution", "Find a dairy-free replacement for butter for baking.",
     "dairy-free butter replacement", "non-dairy butter substitute suitable for baking", ["vegan butter sticks", "plant based butter", "dairy free margarine"]),
    ("substitution", "Find an egg substitute for vegan baking.",
     "vegan egg substitute", "egg replacement suitable for vegan baking", ["flaxseed meal", "egg replacer baking", "chia seeds"]),
    ("substitution", "I need a substitute for wheat flour in pancakes.",
     "wheat flour alternative", "flour alternative for pancakes", ["gluten free all purpose flour", "oat flour", "almond flour"]),

    ("dietary", "Find dairy-free plain yogurt.",
     "dairy-free plain yogurt", "plain yogurt without dairy", ["plain coconut yogurt", "plain almond yogurt", "dairy free plain yogurt"]),
    ("dietary", "Find vegan shredded cheese for pizza.",
     "vegan shredded cheese", "vegan shredded cheese suitable for pizza", ["plant based mozzarella shreds", "vegan pizza cheese", "dairy free shredded cheese"]),
    ("dietary", "Find no-added-sugar peanut butter.",
     "no-added-sugar peanut butter", "peanut butter without added sugar", ["natural peanut butter unsweetened", "no sugar added peanut butter"]),
    ("dietary", "Find gluten-free pasta.",
     "gluten-free pasta", "gluten-free pasta noodles", ["gluten free penne", "gluten free spaghetti", "chickpea pasta"]),
    ("dietary", "Find a low-sodium vegetable broth.",
     "low-sodium vegetable broth", "vegetable broth with low sodium", ["unsalted vegetable broth", "reduced sodium vegetable stock"]),
    ("dietary", "Find nut-free granola bars.",
     "nut-free granola bars", "granola bars without peanuts or tree nuts", ["nut free granola bars", "allergy friendly snack bars"]),
]


def build_preset_plan(case):
    _, _, name, intent, queries = case
    return ShoppingPlan(
        goal="grocery shopping",
        items=[ShoppingItem(
            name=name, source="explicit",
            intent=intent, search_queries=queries,
        )],
    )


def main():
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", choices=["preset", "llm"], default="preset")
    parser.add_argument("--max-requests", type=int, default=4)
    parser.add_argument("--case-ids", help="Comma-separated case numbers, e.g. 7,13,19")
    parser.add_argument("--limit", type=int, default=50,
                        help="Maximum unique Kroger products per shopping item (1-50)")
    parser.add_argument("--location-id", default=os.getenv("KROGER_LOCATION_ID", "01400513"))
    parser.add_argument("--output-prefix", default="product_benchmark")
    args = parser.parse_args()

    if not 1 <= args.max_requests <= len(CASES):
        parser.error(f"--max-requests must be 1..{len(CASES)}")
    if not 1 <= args.limit <= 50:
        parser.error("--limit must be 1..50")

    if args.case_ids:
        try:
            chosen = [int(value.strip()) for value in args.case_ids.split(",")]
        except ValueError:
            parser.error("--case-ids must be comma-separated integers")
        if not chosen or len(set(chosen)) != len(chosen) or any(i < 1 or i > len(CASES) for i in chosen):
            parser.error("--case-ids must be unique numbers from 1 to 24")
        selected_cases = [(i, CASES[i - 1]) for i in chosen]
    else:
        selected_cases = list(enumerate(CASES[:args.max_requests], 1))

    prefix = Path(args.output_prefix)
    result_path = prefix.with_name(prefix.name + '_results.json')
    label_path = prefix.with_name(prefix.name + '_labels.csv')
    if result_path.exists() or label_path.exists():
        parser.error('Output already exists. Use a different --output-prefix to preserve the matching labels and results.')
    location_id = args.location_id
    kroger = KrogerClient()
    ranker = SemanticRanker(text_mode="description")

    records = []
    label_rows = []

    for number, case in selected_cases:
        category, user_request, *_ = case
        if args.mode == "llm":
            from agent.parser import parse_request
            print(f"\nCalling Qwen parser for request {number}: {user_request}")
            plan = parse_request(user_request)
        else:
            print(f"\nPreset request {number}: {user_request}")
            plan = build_preset_plan(case)

        print("Parsed ShoppingPlan:")
        for item in plan.items:
            print(f"  item={item.name!r}, intent={item.intent!r}")
            print(f"  LLM/preset search_queries={item.search_queries}")

        candidate_sets = retrieve_candidates(
            plan=plan, kroger=kroger, location_id=location_id,
            limit_per_item=args.limit,
        )
        for item_idx, candidate_set in enumerate(candidate_sets):
            ranked = ranker.rank_candidates(candidate_set)
            base_ids = []
            products = []
            seen = set()
            for product in candidate_set.candidates:
                key = str(product.get("product_id") or product.get("upc") or "")
                if not key:
                    continue  # exclude unidentifiable products from evaluation
                if key in seen:
                    continue
                seen.add(key)
                base_ids.append(key)
                products.append({
                    "product_id": key,
                    "description": product.get("description"),
                    "brand": product.get("brand"),
                    "size": product.get("size"),
                    "price": product.get("price"),
                })
                label_rows.append({
                    "case_id": number,
                    "query": user_request,
                    "item_name": candidate_set.requested_item,
                    "product_id": key,
                    "description": product.get("description") or "",
                    "relevance": "",
                })

            ranked_ids = [
                str(entry.product.get("product_id") or entry.product.get("upc") or "")
                for entry in ranked.ranked_products
            ]
            ranked_ids = [key for key in ranked_ids if key in seen]

            record = {
                "case_id": number,
                "category": category,
                "user_request": user_request,
                "item_index": item_idx,
                "item_name": candidate_set.requested_item,
                "ranking_text": candidate_set.ranking_text,
                "llm_search_queries": plan.items[item_idx].search_queries,
                "search_queries_used": candidate_set.search_queries_used,
                "products": products,
                "rankings": {
                    "kroger_multi_query": base_ids,
                    "semantic_description": ranked_ids,
                },
            }
            records.append(record)
            print(f"  Kroger searches: {candidate_set.search_queries_used}")
            print(f"  Unique candidates: {len(products)} (max {args.limit})")
            print("  Top 10 semantic results:")
            for entry in ranked.ranked_products[:10]:
                print(f"    {entry.rank:2}. {entry.score:.3f} "
                      f"{entry.product.get('description')}")

    result_path.write_text(json.dumps(records, indent=2), encoding="utf-8")

    with label_path.open("w", encoding="utf-8", newline="") as fp:
        writer = csv.DictWriter(fp, fieldnames=[
            "case_id", "query", "item_name", "product_id",
            "description", "relevance",
        ])
        writer.writeheader()
        writer.writerows(label_rows)

    print(f"\nSaved {len(records)} candidate pools to {result_path}")
    print(f"Label template: {label_path}")


if __name__ == "__main__":
    main()
