"""Offline, reproducible basket benchmark with frozen, manually judged fixtures.

Run: python -m scripts.benchmark_basket --fixtures tests/basket_cases.json
A benchmark with your real Kroger snapshots should use this identical schema.
"""
import argparse
import json
from pathlib import Path
from types import SimpleNamespace
from selection.optimizer import optimize_basket


def ns(**kw):
    return SimpleNamespace(**kw)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--fixtures", default="tests/basket_cases.json")
    p.add_argument("--output", default="basket_metrics.json")
    args = p.parse_args()
    cases = json.loads(Path(args.fixtures).read_text(encoding="utf-8"))
    results = []
    for case in cases:
        items = [ns(**{"intent": x.get("name"), "required_attributes": [], **x}) for x in case["plan"]["items"]]
        plan = ns(items=items, budget=case["plan"].get("budget"),
                  exclude_items=case["plan"].get("exclude_items", []),
                  preferences=case["plan"].get("preferences", []),
                  context=ns(refrigeration_available=None))
        pools = [ns(candidates=products) for products in case["pools"]]
        basket = optimize_basket(plan, pools)
        chosen = [x.product["upc"] for x in basket.options]
        # Labels must be independent of the algorithm under evaluation.
        expected = set(case["acceptable_upcs"])
        valid_choices = basket.complete and all(x in expected for x in chosen)
        results.append({"id": case["id"], "complete": basket.complete,
                        "subtotal": float(basket.subtotal), "within_budget":
                        basket.budget is None or basket.subtotal <= basket.budget,
                        "valid_choices": valid_choices, "chosen": chosen,
                        "unresolved": basket.unresolved})
        print(case["id"], "complete=", basket.complete, "cost=", basket.subtotal,
              "valid=", valid_choices, "selected=", chosen)
    n = len(results)
    summary = {"cases": n,
               "completion_rate": sum(x["complete"] for x in results)/n if n else 0,
               "valid_basket_rate": sum(x["valid_choices"] for x in results)/n if n else 0,
               "budget_compliance_rate": sum(x["within_budget"] for x in results)/n if n else 0,
               "results": results}
    Path(args.output).write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print("SUMMARY", {k: v for k, v in summary.items() if k != "results"})


if __name__ == "__main__":
    main()
