"""Audit structure and obvious planning inconsistencies (not ground-truth correctness).

python -m scripts.audit_plans --input planning_openai_18.json
"""
import argparse
import json
from collections import Counter
from pathlib import Path


def audit(records):
    report = []
    for entry in records:
        p = entry.get("plan")
        issues = []
        if entry.get("error") or not p:
            issues.append(f"Model error: {entry.get('error')}")
            report.append({"case_id": entry.get("case_id"), "category": entry.get("category"), "issues": issues})
            continue
        context = p.get("context") or {}
        items = p.get("items") or []
        meals = p.get("meals") or []
        if not items:
            issues.append("Empty item list")
        for item in items:
            if item.get("quantity") is not None and not item.get("unit"):
                issues.append(f"Quantity without unit: {item.get('name')}")
            if item.get("source") == "inferred" and not item.get("quantity"):
                issues.append(f"Inferred ingredient without quantity: {item.get('name')}")
            if not (item.get("search_queries") or []):
                issues.append(f"No query expansion: {item.get('name')}")
        if p.get("ingredients_inferred") != any(i.get("source") == "inferred" for i in items):
            issues.append("ingredients_inferred inconsistent with item sources")
        days, mpd = context.get("days"), context.get("meals_per_day")
        if days is not None and mpd is not None and len(meals) < days * mpd:
            issues.append(f"Fewer planned meals than days × meals/day: {len(meals)} vs {days*mpd}")
        if context.get("refrigeration_available") is False:
            for item in items:
                name = str(item.get("name") or "").lower()
                if any(term in name for term in ("fresh milk", "frozen ", "fresh chicken", "ground beef", "deli turkey")):
                    issues.append(f"Potential storage conflict: {item.get('name')}")
        report.append({"case_id": entry.get("case_id"), "category": entry.get("category"),
                       "item_count": len(items), "meal_count": len(meals), "issues": issues})
    counts = Counter(r["category"] for r in report)
    return {"n": len(report), "categories": dict(counts),
            "cases_with_flags": sum(bool(r["issues"]) for r in report), "results": report}


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--input", default="planning_openai_18.json")
    p.add_argument("--output", default="planning_audit.json")
    args = p.parse_args()
    result = audit(json.loads(Path(args.input).read_text(encoding="utf-8")))
    Path(args.output).write_text(json.dumps(result, indent=2), encoding="utf-8")
    print(f"Audited {result['n']} plans; {result['cases_with_flags']} have structural/heuristic flags")
    for r in result["results"]:
        if r["issues"]:
            print(f"  Case {r['case_id']}: " + "; ".join(r["issues"]))
    print(f"Saved {args.output}")


if __name__ == "__main__":
    main()
