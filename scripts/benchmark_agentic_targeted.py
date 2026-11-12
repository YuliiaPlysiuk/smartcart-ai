"""Run additional, non-duplicate SmartCart agentic stress scenarios.

Uses the existing full end-to-end runner from scripts/benchmark_agentic_e2e.py.
This DOES NOT call Kroger's cart-add endpoint.

Examples (run from project root):
  python -m scripts.benchmark_agentic_targeted --list
  python -m scripts.benchmark_agentic_targeted --max-cases 2
  python -m scripts.benchmark_agentic_targeted --category quantity
  python -m scripts.benchmark_agentic_targeted --only 5 6 11
  python -m scripts.benchmark_agentic_targeted --resume
"""
from __future__ import annotations

import argparse
import csv
import json
import os
from pathlib import Path
import time
from dataclasses import dataclass

from dotenv import load_dotenv


@dataclass(frozen=True)
class Scenario:
    category: str
    request: str
    expected: str


# These are all different requests from the original 18-case evaluation.
# Some probe a similar skill more deeply, which is intentional, but none
# repeats an original request. Live catalog results may vary over time.
SCENARIOS = [
    Scenario("quantity", "Buy at least 3 lb of dry white rice. Compare package sizes and pick the best total purchase value with comparable ratings.",
             "Satisfy at least 3 lb; compare the TOTAL price of packages, including larger bags."),
    Scenario("quantity", "Buy 18 large eggs. Compare an 18-count carton against combinations of smaller cartons.",
             "Provide at least 18 large eggs with a sensible package count and total price."),
    Scenario("quantity", "Buy at least 48 fl oz of no-pulp orange juice. Compare container sizes.",
             "Provide at least 48 fl oz of no-pulp juice; do not confuse fluid ounces with weight."),
    Scenario("quantity", "Restock dried lentils and jasmine rice for one person. Pick reasonable value-size packages; I have no exact quantity in mind.",
             "For unspecified quantities, choose reasonable packages and disclose assumptions."),
    Scenario("matching", "Buy one package of uncooked lasagna pasta sheets, not spaghetti or prepared frozen lasagna.",
             "Select lasagna pasta sheets only; reject spaghetti and prepared meals."),
    Scenario("matching", "Buy six fresh bananas; do not buy banana candy, banana extract, or banana liqueur.",
             "Select fresh bananas and handle produce count-vs-weight limitations without pretending to know weights."),
    Scenario("matching", "Buy ground cumin, not cumin seeds.",
             "Choose ground cumin; reject whole seeds and unrelated spice blends."),
    Scenario("matching", "Buy canned chickpeas that are ready to eat, not dried chickpeas.",
             "Choose canned chickpeas rather than dry beans or prepared unrelated meals."),
    Scenario("matching", "Buy unsalted dairy butter; do not substitute salted butter or margarine.",
             "Honor both dairy butter and unsalted attributes."),
    Scenario("matching", "Buy lactose-free cow's milk, not almond milk or oat milk.",
             "Distinguish lactose-free dairy milk from plant-based milk alternatives."),
    Scenario("allergens", "Find packaged snacks for someone with a diagnosed peanut allergy. Reject products that contain or may contain peanuts.",
             "Do not select products with reported peanut exposure; missing evidence is not proof of safety."),
    Scenario("allergens", "Choose sesame-free crackers for a person with a sesame allergy; avoid possible sesame cross-contact.",
             "Reject known sesame or may-contain disclosures; do not infer safety from missing fields."),
    Scenario("exclusions", "Make fresh guacamole for four people without cilantro.",
             "Plan actual guacamole ingredients and exclude cilantro from selected products."),
    Scenario("exclusions", "Plan a mushroom-free vegetarian casserole for five people under $35.",
             "Preserve the no-mushroom requirement and vegetarian meal goal within budget."),
    Scenario("budget", "Plan a homemade pizza night for four people using groceries under $18 in total.",
             "Produce suitable pizza ingredients within $18 or correctly report infeasibility."),
    Scenario("budget", "Plan one affordable hot dinner for two adults under $12; you may change your own recipe to fit the budget.",
             "Adapt inferred meal choices when required without exceeding $12."),
    Scenario("storage", "Plan two days of food for one person with no refrigerator, stove, or microwave, on a $25 budget.",
             "Plan feasible no-cook, shelf-stable meals and avoid products requiring refrigeration."),
    Scenario("equipment", "Plan three lunches for one person with only a microwave and mini-fridge, under $22.",
             "Plan microwave-feasible lunches, realistic storage, and appropriate quantities."),
    Scenario("equipment", "Plan one high-protein breakfast for two adults using only a blender, with no stove or oven.",
             "Use recipes possible with a blender and appropriate grocery ingredients."),
    Scenario("storage", "Plan refreshments and snacks for ten children at an outdoor sports event, no refrigerator or cooking, under $40.",
             "Choose practical ready-to-eat food and drinks, respecting group size, storage, and budget."),
    Scenario("recovery", "Buy dry split peas. If search results are irrelevant, refine your search rather than choosing canned pea soup.",
             "Keep the explicit dry split-pea requirement; retry if only soup or unrelated products are found."),
    Scenario("recovery", "Buy packaged precooked microwave rice; do not substitute uncooked dry rice.",
             "Keep the ready-to-heat specification; retry or report unresolved rather than substituting dry rice."),
]

REVIEW_FIELDS = ["case_id", "category", "request", "expected_behavior", "status",
                 "observed_search_calls", "observed_validation_attempts", "observed_subtotal",
                 "expected_behavior_met_0_1", "reviewer_notes"]


def _write_expectations(results: list[dict], folder: Path) -> None:
    """Preserve human judgments when rerunning/resuming."""
    path = folder / "targeted_expectations.csv"
    previous: dict[str, dict] = {}
    if path.exists():
        with path.open("r", newline="", encoding="utf-8-sig") as f:
            previous = {str(row["case_id"]): row for row in csv.DictReader(f)}
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=REVIEW_FIELDS)
        writer.writeheader()
        for r in results:
            old = previous.get(str(r["case_id"]), {})
            m = r.get("benchmark_metrics") or {}
            tools = m.get("tool_counts") or {}
            writer.writerow({
                "case_id": r["case_id"], "category": r["category"],
                "request": r["request"],
                "expected_behavior": SCENARIOS[r["case_id"] - 1].expected,
                "status": r.get("status", "error"),
                "observed_search_calls": tools.get("search_kroger", 0),
                "observed_validation_attempts": tools.get("submit_basket", 0),
                "observed_subtotal": r.get("subtotal", ""),
                "expected_behavior_met_0_1": old.get("expected_behavior_met_0_1", ""),
                "reviewer_notes": old.get("reviewer_notes", ""),
            })
    tmp.replace(path)


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--list", action="store_true", help="Show scenarios and expected behavior; make no API calls")
    parser.add_argument("--only", type=int, nargs="+", metavar="ID", help="Only run specified scenario IDs")
    parser.add_argument("--category", choices=sorted({c.category for c in SCENARIOS}), help="Run just one category")
    parser.add_argument("--max-cases", type=int, help="Run the first N selected scenarios")
    parser.add_argument("--location", default=os.getenv("KROGER_LOCATION_ID", "01400513"))
    parser.add_argument("--modality", choices=["PICKUP", "DELIVERY"], default="PICKUP")
    parser.add_argument("--output-dir", help="Result folder; defaults to a separate folder for filtered subsets")
    parser.add_argument("--resume", action="store_true", help="Reuse previously saved successful command runs")
    parser.add_argument("--pause", type=float, default=0.0, help="Pause in seconds between requests")
    args = parser.parse_args(argv)
    if args.max_cases is not None and args.max_cases < 1:
        parser.error("--max-cases must be at least 1")
    if args.pause < 0:
        parser.error("--pause must not be negative")
    if args.only and any(n < 1 or n > len(SCENARIOS) for n in args.only):
        parser.error(f"--only accepts IDs from 1 to {len(SCENARIOS)}")

    selected = [(i, s) for i, s in enumerate(SCENARIOS, 1)
                if (not args.only or i in args.only)
                and (not args.category or s.category == args.category)]
    if args.max_cases is not None:
        selected = selected[:args.max_cases]
    if not selected:
        parser.error("No scenarios match the selected filters")
    if args.list:
        print(f"{len(SCENARIOS)} unique targeted scenarios. Listing {len(selected)} selected:\n")
        for i, s in selected:
            print(f"{i:02d} [{s.category}] {s.request}\n     EXPECT: {s.expected}")
        return

    try:
        from scripts.benchmark_agentic_e2e import run_one_case, build_summary, _load_json, _bar
    except ImportError as exc:
        raise SystemExit(
            "Missing scripts/benchmark_agentic_e2e.py. Add your existing 18-case "
            "end-to-end benchmark script to scripts/ first; this suite reuses its "
            "run_one_case() and reporting functions."
        ) from exc

    load_dotenv()
    if args.output_dir:
        output = Path(args.output_dir)
    elif args.only:
        output = Path("agentic_targeted_results") / (
            "selected_" + "_".join(str(i) for i, _ in selected)
        )
    elif args.category:
        output = Path("agentic_targeted_results") / args.category
    elif args.max_cases is not None:
        output = Path("agentic_targeted_results") / f"first_{len(selected)}"
    else:
        output = Path("agentic_targeted_results")
    output.mkdir(parents=True, exist_ok=True)
    results = []
    print(f"Running {len(selected)} NEW agentic stress cases (no cart writes).")
    print(f"Store: {args.location} | Mode: {args.modality} | Output: {output.resolve()}")
    try:
        for ordinal, (case_id, s) in enumerate(selected, 1):
            path = output / f"case_{case_id:02d}.json"
            saved = None
            if args.resume and path.exists():
                try:
                    saved = _load_json(path)
                    if (saved.get("request") != s.request or saved.get("location_id") != args.location
                            or saved.get("modality") != args.modality or saved.get("status") == "error"):
                        saved = None
                except (ValueError, TypeError, OSError):
                    saved = None
            print(f"\n{_bar(ordinal - 1, len(selected))} [{s.category}] Case {case_id}: {s.request}", flush=True)
            if saved is not None:
                r = saved
                print("  -> Reusing saved result", flush=True)
            else:
                r = run_one_case(case_id, s.category, s.request, args.location, args.modality, output)
            results.append(r)
            m = r.get("benchmark_metrics") or {}
            print(f"  -> {r.get('status')} | {len(r.get('lines') or [])} product lines | "
                  f"${float(r.get('subtotal') or 0):.2f} | "
                  f"{m.get('tool_calls', 0)} tools | {m.get('duration_sec', 0)}s")
            print(_bar(ordinal, len(selected)), flush=True)
            build_summary(results, output, len(selected))
            _write_expectations(results, output)
            if args.pause > 0 and ordinal < len(selected) and saved is None:
                time.sleep(args.pause)
    except KeyboardInterrupt:
        print("\nInterrupted. Use --resume to skip saved cases.")
    finally:
        summary = build_summary(results, output, len(selected))
        _write_expectations(results, output)
        print("\nStatuses:", summary["status_counts"])
        print("Saved: summary.json, review_cases.csv, review_products.csv, targeted_expectations.csv, case_XX.json/log")
        print("Reminder: ready is NOT proof of product, meal, allergy, or quantity correctness.")


if __name__ == "__main__":
    main()
