"""Paired experiment: preset queries vs Qwen-generated queries on the SAME requests.

Run from the repository root, with Ollama and Kroger credentials configured:
    python -m scripts.compare_llm_queries --max-requests 3
    python -m scripts.compare_llm_queries --max-requests 24

Requires the prior baseline:
  benchmark_full_results.json
  benchmark_full_labels.csv

For a controlled comparison, keep each preset item's canonical name and
ranking intent fixed. Only replace its search_queries using Qwen's parsed
response. Qwen's raw ShoppingPlan is preserved for inspection.
"""
import argparse
import csv
import json
import os
from pathlib import Path

from dotenv import load_dotenv

from agent.parser import parse_request
from agent.schemas import ShoppingItem, ShoppingPlan
from app.kroger_client import KrogerClient
from ranking.semantic_ranker import SemanticRanker
from retrieval.candidate_retriever import retrieve_item_candidates
from scripts.benchmark_product_search import CASES


def read_existing_labels(path):
    labels = {}
    with Path(path).open(newline="", encoding="utf-8-sig") as stream:
        for row in csv.DictReader(stream):
            label = (row.get("relevance") or "").strip()
            if label not in {"0", "1", "2"}:
                continue
            key = (int(row["case_id"]), row["product_id"])
            if key in labels and labels[key] != int(label):
                raise ValueError(f"Conflicting preexisting labels for {key}")
            labels[key] = int(label)
    return labels


def stable_product_id(product):
    return str(product.get("product_id") or product.get("upc") or "")


def main():
    load_dotenv()
    parser = argparse.ArgumentParser()
    parser.add_argument("--baseline-results", default="benchmark_full_results.json")
    parser.add_argument("--baseline-labels", default="benchmark_full_labels.csv")
    parser.add_argument("--output-prefix", default="qwen_query_comparison")
    parser.add_argument("--max-requests", type=int, default=24)
    parser.add_argument("--limit", type=int, default=50)
    parser.add_argument("--location-id", default=os.getenv("KROGER_LOCATION_ID", "01400513"))
    args = parser.parse_args()
    if not 1 <= args.max_requests <= len(CASES):
        parser.error(f"--max-requests must be 1..{len(CASES)}")
    if not 1 <= args.limit <= 50:
        parser.error("--limit must be 1..50")
    if not args.location_id.strip():
        parser.error("--location-id must be nonempty")

    prefix = Path(args.output_prefix)
    output_json = Path(str(prefix) + "_results.json")
    output_csv = Path(str(prefix) + "_labels.csv")
    for path in (output_json, output_csv):
        if path.exists():
            parser.error(f"{path} already exists; choose a new --output-prefix")

    existing = json.loads(
        Path(args.baseline_results).read_text(encoding="utf-8")
    )
    baseline = {}
    for record in existing:
        case_id = int(record["case_id"])
        if case_id in baseline:
            raise ValueError(f"Multiple baseline items for case {case_id}; expected one.")
        baseline[case_id] = record

    known_labels = read_existing_labels(args.baseline_labels)
    kroger = KrogerClient()
    ranker = SemanticRanker(text_mode="description")
    comparisons = []
    pooled_rows = []
    used_labels = 0
    new_labels = 0

    for case_id in range(1, args.max_requests + 1):
        case = CASES[case_id - 1]
        category, request, canonical_name, canonical_intent, preset_queries = case
        old = baseline.get(case_id)
        if old is None:
            raise ValueError(f"Missing preset baseline case {case_id} in {args.baseline_results}")
        if old["user_request"] != request:
            raise ValueError(f"Baseline text mismatch for case {case_id}")
        if old["item_name"] != canonical_name:
            raise ValueError(f"Baseline item mismatch for case {case_id}")

        # Qwen is the ONLY source of the new query alternatives.
        qwen_plan = parse_request(request)
        if len(qwen_plan.items) != 1:
            raise ValueError(
                f"Case {case_id}: Qwen created {len(qwen_plan.items)} items; "
                "review its plan before running a paired single-item experiment."
            )
        parsed_item = qwen_plan.items[0]
        qwen_queries = parsed_item.search_queries

        # Keep canonical name and semantic ranking intent fixed; varying them
        # would confound the effect of query generation with parser changes.
        controlled_item = ShoppingItem(
            name=canonical_name, source="explicit",
            search_queries=qwen_queries, intent=canonical_intent,
        )
        new_set = retrieve_item_candidates(
            item=controlled_item, kroger=kroger,
            location_id=args.location_id, limit=args.limit,
        )
        new_semantic = ranker.rank_candidates(new_set)

        old_products = old["products"]
        old_ids = old["rankings"]["kroger_multi_query"]
        old_semantic_ids = old["rankings"]["semantic_description"]
        old_by_id = {p["product_id"]: p for p in old_products}
        if set(old_ids) != set(old_by_id) or set(old_semantic_ids) != set(old_by_id):
            raise ValueError(f"Invalid baseline ranking pool for case {case_id}")

        new_by_id = {
            stable_product_id(p): p for p in new_set.candidates
            if stable_product_id(p)
        }
        new_ids = [
            stable_product_id(p) for p in new_set.candidates
            if stable_product_id(p)
        ]
        new_semantic_ids = [
            stable_product_id(entry.product) for entry in new_semantic.ranked_products
            if stable_product_id(entry.product)
        ]
        if len(new_ids) != len(set(new_ids)):
            raise ValueError(f"Duplicate new product IDs in case {case_id}")

        old_set, new_set_ids = set(old_ids), set(new_ids)
        union_ids = sorted(old_set | new_set_ids)
        intersection = old_set & new_set_ids
        for pid in union_ids:
            p = old_by_id.get(pid) or new_by_id[pid]
            description = p.get("description") or ""
            label = known_labels.get((case_id, pid))
            if label is None:
                new_labels += 1
            else:
                used_labels += 1
            pooled_rows.append({
                "case_id": case_id,
                "query": request,
                "product_id": pid,
                "description": description,
                "source": ("both" if pid in intersection
                           else "preset" if pid in old_set else "qwen"),
                "relevance": "" if label is None else label,
            })

        rec = {
            "case_id": case_id,
            "category": category,
            "user_request": request,
            "canonical_item_name": canonical_name,
            "canonical_ranking_intent": canonical_intent,
            "preset_search_queries": old.get("search_queries_used", [canonical_name, *preset_queries]),
            "qwen_plan": qwen_plan.model_dump(),
            "qwen_search_queries_used": new_set.search_queries_used,
            "candidate_counts": {
                "preset": len(old_ids),
                "qwen": len(new_ids),
                "shared": len(intersection),
                "qwen_only": len(new_set_ids - old_set),
                "preset_only": len(old_set - new_set_ids),
            },
            "rankings": {
                "preset_multi_query": old_ids,
                "preset_semantic": old_semantic_ids,
                "qwen_multi_query": new_ids,
                "qwen_semantic": new_semantic_ids,
            },
            "products": [
                {
                    "product_id": pid,
                    "description": (old_by_id.get(pid) or new_by_id[pid]).get("description"),
                }
                for pid in union_ids
            ],
        }
        comparisons.append(rec)
        print(f"\\n{case_id:02} {request}")
        print(f"Qwen name: {parsed_item.name!r}, intent: {parsed_item.intent!r}")
        print(f"Generated queries: {qwen_queries!r}")
        print(f"Actually searched: {new_set.search_queries_used!r}")
        print(f"Candidates: preset={len(old_ids)} qwen={len(new_ids)} shared={len(intersection)}")

        # Persist after each case, so partial progress survives a later API
        # error; rerun with a NEW prefix if needed.
        output_json.write_text(json.dumps(comparisons, indent=2), encoding="utf-8")
        with output_csv.open("w", newline="", encoding="utf-8") as stream:
            writer = csv.DictWriter(
                stream, fieldnames=["case_id", "query", "product_id",
                                    "description", "source", "relevance"]
            )
            writer.writeheader()
            writer.writerows(pooled_rows)

    print(f"\\nSaved: {output_json}, {output_csv}")
    print(f"Previously labeled candidate rows: {used_labels}; new labels needed: {new_labels}")
    print("Fill blank relevance entries (0/1/2), then run scripts.score_query_comparison.")


if __name__ == "__main__":
    main()
