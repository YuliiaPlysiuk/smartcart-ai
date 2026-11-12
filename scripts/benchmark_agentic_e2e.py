"""End-to-end, READ-ONLY SmartCart agent benchmark for 18 real shopping requests.

Run from project root:
  python -m scripts.benchmark_agentic_e2e
  python -m scripts.benchmark_agentic_e2e --max-cases 3
  python -m scripts.benchmark_agentic_e2e --only 5 13 --resume

Tests planning, Kroger retrieval, tool-use/recovery, selection, quantity, budget,
and restrictions as a COMPLETE agent run. Saves results and manual-review sheets.
This does NOT add anything to a Kroger cart.
"""
from __future__ import annotations

import argparse
from collections import Counter
import csv
from dataclasses import asdict
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import time
import traceback
from typing import Any

from dotenv import load_dotenv


# Exactly the 18 evaluation requests, independent of old planner JSON output.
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

CASE_REVIEW_HEADERS = [
    "case_id", "category", "request", "status", "meals_count", "product_lines",
    "subtotal", "budget", "auto_within_budget", "agent_search_calls",
    "agent_tool_calls", "validation_attempts", "validation_rejections",
    "duration_sec", "reported_blocks", "reported_warnings",
    # These columns deliberately require independent human/ground-truth grading.
    "meal_plan_correct_0_1", "all_required_items_covered_0_1",
    "product_selection_correct_0_1", "quantities_adequate_0_1",
    "constraints_satisfied_0_1", "fully_correct_basket_0_1", "reviewer_notes",
]
PRODUCT_REVIEW_HEADERS = [
    "case_id", "category", "request", "line_number", "ingredient", "product_description",
    "upc", "size", "quantity", "unit", "packages", "estimated_quantity",
    "unit_price", "line_total", "source", "agent_reason",
    "product_match_0_1_2", "quantity_correct_0_1", "restriction_compliant_0_1",
    "reviewer_notes",
]
CASE_MANUAL_FIELDS = CASE_REVIEW_HEADERS[16:]
PRODUCT_MANUAL_FIELDS = PRODUCT_REVIEW_HEADERS[-4:]


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _write_json(path: Path, obj: dict) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(obj, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    tmp.replace(path)


def _load_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def _bar(completed: int, total: int, width: int = 24) -> str:
    filled = round(width * completed / max(total, 1))
    return f"[{'#' * filled}{'-' * (width - filled)}] {completed}/{total} ({completed / max(total, 1):.0%})"


def _maybe_budget_ok(data: dict) -> str:
    budget = data.get("budget")
    if budget is None:
        return "not_applicable"
    if data.get("status") in {"error", "incomplete"}:
        return "not_evaluable"
    try:
        return str(float(data.get("subtotal", 0)) <= float(budget) + 1e-6).lower()
    except (TypeError, ValueError):
        return "unknown"


def _review_case_row(data: dict) -> dict:
    metrics = data.get("benchmark_metrics") or {}
    return {
        "case_id": data["case_id"], "category": data["category"], "request": data["request"],
        "status": data.get("status", "error"),
        "meals_count": len(data.get("meals") or []),
        "product_lines": len(data.get("lines") or []),
        "subtotal": data.get("subtotal", ""), "budget": data.get("budget", ""),
        "auto_within_budget": _maybe_budget_ok(data),
        "agent_search_calls": metrics.get("tool_counts", {}).get("search_kroger", 0),
        "agent_tool_calls": metrics.get("tool_calls", 0),
        "validation_attempts": metrics.get("tool_counts", {}).get("submit_basket", 0),
        "validation_rejections": metrics.get("validation_rejections", 0),
        "duration_sec": metrics.get("duration_sec", ""),
        "reported_blocks": " | ".join(map(str, data.get("blocks") or [])),
        "reported_warnings": " | ".join(map(str, data.get("reviews") or [])),
    }


def _review_product_rows(data: dict) -> list[dict]:
    rows = []
    for number, line in enumerate(data.get("lines") or [], start=1):
        rows.append({
            "case_id": data["case_id"], "category": data["category"], "request": data["request"],
            "line_number": number, "ingredient": line.get("ingredient", ""),
            "product_description": line.get("description", ""), "upc": str(line.get("upc", "")),
            "size": line.get("size", ""), "quantity": line.get("quantity", ""),
            "unit": line.get("unit", ""), "packages": line.get("packages", ""),
            "estimated_quantity": line.get("estimated", ""),
            "unit_price": line.get("price", ""), "line_total": line.get("total", ""),
            "source": line.get("source", ""), "agent_reason": line.get("reason", ""),
        })
    return rows


def _existing_review(path: Path, key_fields: tuple[str, ...], manual_fields: list[str]) -> dict[tuple[str, ...], dict]:
    """Preserve human annotations across reruns/resume (never erase review work)."""
    if not path.exists():
        return {}
    with path.open("r", encoding="utf-8-sig", newline="") as fp:
        entries = csv.DictReader(fp)
        return {
            tuple(str(row.get(field, "")) for field in key_fields):
            {field: row.get(field, "") for field in manual_fields}
            for row in entries
        }


def _write_review_csv(path: Path, headers: list[str], rows: list[dict],
                      key_fields: tuple[str, ...], manual_fields: list[str]) -> None:
    existing = _existing_review(path, key_fields, manual_fields)
    tmp = path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8-sig", newline="") as fp:
        writer = csv.DictWriter(fp, fieldnames=headers, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            key = tuple(str(row.get(field, "")) for field in key_fields)
            row = {**row, **existing.get(key, {})}
            writer.writerow(row)
    tmp.replace(path)


def build_summary(results: list[dict], output_dir: Path, total_expected: int) -> dict:
    """Save machine-observable statistics, and sheets for manual end-to-end grading."""
    statuses = Counter(r.get("status", "error") for r in results)
    by_category: dict[str, Counter] = {}
    for result in results:
        by_category.setdefault(result["category"], Counter())[result.get("status", "error")] += 1
    rows = [_review_case_row(result) for result in results]
    products = [p for result in results for p in _review_product_rows(result)]
    _write_review_csv(output_dir / "review_cases.csv", CASE_REVIEW_HEADERS, rows,
                      ("case_id",), CASE_MANUAL_FIELDS)
    _write_review_csv(output_dir / "review_products.csv", PRODUCT_REVIEW_HEADERS, products,
                      ("case_id", "upc", "ingredient", "line_number"), PRODUCT_MANUAL_FIELDS)
    summary = {
        "generated_at_utc": _now(),
        "expected_cases": total_expected,
        "results_saved": len(results),
        "status_counts": dict(statuses),
        "status_by_category": {k: dict(v) for k, v in by_category.items()},
        "ready_is_not_correctness": True,
        "product_lines_selected": len(products),
        "meals_planned": sum(len(r.get("meals") or []) for r in results),
        "reported_validation_rejections": sum((r.get("benchmark_metrics") or {}).get("validation_rejections", 0) for r in results),
        "total_agent_search_calls": sum((r.get("benchmark_metrics") or {}).get("tool_counts", {}).get("search_kroger", 0) for r in results),
        "total_agent_tool_calls": sum((r.get("benchmark_metrics") or {}).get("tool_calls", 0) for r in results),
        "total_model_calls": sum((r.get("benchmark_metrics") or {}).get("model_calls", 0) for r in results),
        "total_input_tokens": sum((r.get("benchmark_metrics") or {}).get("input_tokens", 0) for r in results),
        "total_output_tokens": sum((r.get("benchmark_metrics") or {}).get("output_tokens", 0) for r in results),
        "total_elapsed_sec": round(sum(float((r.get("benchmark_metrics") or {}).get("duration_sec", 0)) for r in results), 2),
        "manual_review_required": ["meal plan coverage and quality", "ingredient/product suitability", "quantity sufficiency", "constraints and exclusions", "actual full-basket correctness"],
    }
    _write_json(output_dir / "summary.json", summary)
    return summary


def run_one_case(case_id: int, category: str, request: str, location: str,
                 modality: str, output_dir: Path) -> dict:
    """Run the real SmartCartAgent end to end. Deliberately no cart API calls."""
    from openai import OpenAI
    from agentic.agent import SmartCartAgent

    class MeteredResponses:
        def __init__(self, responses):
            self._responses = responses
            self.calls = 0
            self.input_tokens = 0
            self.output_tokens = 0

        def create(self, **kwargs):
            response = self._responses.create(**kwargs)
            self.calls += 1
            usage = getattr(response, "usage", None)
            self.input_tokens += int(getattr(usage, "input_tokens", 0) or 0)
            self.output_tokens += int(getattr(usage, "output_tokens", 0) or 0)
            return response

    class MeteredClient:
        def __init__(self):
            self.responses = MeteredResponses(OpenAI(timeout=120.0, max_retries=2).responses)

    class InstrumentedAgent(SmartCartAgent):
        def __init__(self, **kwargs):
            super().__init__(**kwargs)
            self.tool_counts = Counter()

        def _execute(self, name, args, request, location_id, modality):
            self.tool_counts[name] += 1
            return super()._execute(name, args, request, location_id, modality)

    logfile = output_dir / f"case_{case_id:02d}.log"
    started = time.perf_counter()
    with logfile.open("w", encoding="utf-8") as log:
        log.write(f"Case {case_id} ({category})\nRequest: {request}\nStarted UTC: {_now()}\n\n")

        def on_event(event: str) -> None:
            log.write(event + "\n")
            log.flush()

        client = None
        agent = None
        try:
            client = MeteredClient()
            agent = InstrumentedAgent(client=client, on_event=on_event)
            run = agent.run(request, location, modality)
            data = asdict(run)
        except Exception as exc:
            log.write("\n" + traceback.format_exc() + "\n")
            data = {"status": "error", "request": request, "modality": modality,
                    "lines": [], "meals": [], "subtotal": 0.0, "budget": None,
                    "blocks": [f"{type(exc).__name__}: {exc}"], "reviews": [], "notes": "",
                    "requirements": getattr(agent, "requirements", None) or {},
                    "trace": getattr(agent, "trace", [])}

        trace = data.get("trace") or []
        rejections = sum(1 for t in trace
                         if t.get("tool") == "submit_basket"
                         and (t.get("details") or {}).get("status") == "blocked")
        metrics = {
            "duration_sec": round(time.perf_counter() - started, 2),
            "model_calls": client.responses.calls if client else 0,
            "input_tokens": client.responses.input_tokens if client else 0,
            "output_tokens": client.responses.output_tokens if client else 0,
            "tool_counts": dict(agent.tool_counts) if agent else {},
            "tool_calls": sum(agent.tool_counts.values()) if agent else 0,
            "validation_rejections": rejections,
        }
        data.update({
            "case_id": case_id, "category": category, "request": request,
            "location_id": location, "benchmark_mode": "preview_only_no_cart_writes",
            "recorded_at_utc": _now(), "benchmark_metrics": metrics,
        })
        log.write(f"\nFinal status: {data['status']}\nMetrics: {metrics}\n")
    _write_json(output_dir / f"case_{case_id:02d}.json", data)
    return data


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--location", default=os.getenv("KROGER_LOCATION_ID", "01400513"), help="Kroger store location ID")
    parser.add_argument("--modality", choices=["PICKUP", "DELIVERY"], default="PICKUP")
    parser.add_argument("--output-dir", default="agentic_e2e_results")
    parser.add_argument("--max-cases", type=int, default=18, help="Run first N cases (1..18); default 18")
    parser.add_argument("--only", type=int, nargs="+", help="Run only these case numbers, e.g. --only 5 13")
    parser.add_argument("--resume", action="store_true", help="Reuse completed result files instead of rerunning them")
    parser.add_argument("--pause", type=float, default=0.0, help="Sleep this many seconds between agent runs")
    args = parser.parse_args(argv)

    if not 1 <= args.max_cases <= len(CASES):
        parser.error(f"--max-cases must be from 1 to {len(CASES)}")
    if args.pause < 0:
        parser.error("--pause cannot be negative")
    if args.only and any(not 1 <= number <= len(CASES) for number in args.only):
        parser.error(f"--only accepts case numbers 1..{len(CASES)}")

    load_dotenv()
    selected = [(i, category, request) for i, (category, request) in enumerate(CASES, start=1)
                if i <= args.max_cases and (not args.only or i in args.only)]
    if not selected:
        parser.error("No cases selected")

    root = Path(args.output_dir)
    root.mkdir(parents=True, exist_ok=True)
    results: list[dict] = []
    print(f"Testing {len(selected)} complete shopping-agent requests; preview only, NO cart writes.")
    print(f"Location: {args.location} | Modality: {args.modality} | Results: {root.resolve()}")
    try:
        for number, (case_id, category, request) in enumerate(selected, start=1):
            filename = root / f"case_{case_id:02d}.json"
            existing = None
            if args.resume and filename.is_file():
                try:
                    existing = _load_json(filename)
                    if (existing.get("request") != request or existing.get("location_id") != args.location
                            or existing.get("modality") != args.modality or existing.get("status") == "error"):
                        existing = None
                except (OSError, ValueError, TypeError):
                    existing = None
            print(f"\n{_bar(number - 1, len(selected))} [{category}] Case {case_id}: {request}", flush=True)
            if existing is not None:
                result = existing
                print("  Reusing saved result (--resume)")
            else:
                result = run_one_case(case_id, category, request, args.location, args.modality, root)
            results.append(result)
            metrics = result.get("benchmark_metrics") or {}
            print(f"  -> {result.get('status')} | {len(result.get('meals') or [])} meals | "
                  f"{len(result.get('lines') or [])} products | ${float(result.get('subtotal') or 0):.2f} | "
                  f"{metrics.get('tool_calls', 0)} tools | {metrics.get('duration_sec', 0)}s", flush=True)
            print(_bar(number, len(selected)), flush=True)
            build_summary(results, root, len(selected))  # Checkpoint after every case.
            if args.pause and number < len(selected) and existing is None:
                time.sleep(args.pause)
    except KeyboardInterrupt:
        print("\nInterrupted. Saved cases remain available; use --resume to continue.")
    finally:
        summary = build_summary(results, root, len(selected))
        print("\nStatus counts:", summary["status_counts"])
        print("Saved: summary.json, review_cases.csv, review_products.csv, case_XX.json and case_XX.log")
        print("REMINDER: a 'ready' status is not proof that product/meal choices are correct.")


if __name__ == "__main__":
    main()
