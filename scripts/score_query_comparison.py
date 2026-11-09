"""Score paired preset-query vs Qwen-query retrieval on a shared label pool.

Run:
  python -m scripts.score_query_comparison \
      --results qwen_query_comparison_results.json \
      --labels qwen_query_comparison_labels.csv

Pooled recall is relative to observed relevant products in the union of
retrieval pools; it is NOT true catalog-wide recall.
"""
import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path


def dcg(relevances):
    return sum((2 ** grade - 1) / math.log2(i + 2)
               for i, grade in enumerate(relevances))


def compute_metrics(ids, labels, ideal_dcg, k, relevant_total):
    top = ids[:k]
    d = dcg([labels[pid] for pid in top])
    rr = next((1 / (i + 1) for i, pid in enumerate(top)
               if labels[pid] == 2), 0.0)
    p = sum(labels[pid] == 2 for pid in top) / k
    total_retrieved_relevant = sum(labels[pid] == 2 for pid in ids)
    recall_pool = (total_retrieved_relevant / relevant_total
                   if relevant_total else 0.0)
    return {
        "ndcg": d / ideal_dcg if ideal_dcg else 0.0,
        "mrr": rr,
        "precision": p,
        "pooled_recall": recall_pool,
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", default="qwen_query_comparison_results.json")
    parser.add_argument("--labels", default="qwen_query_comparison_labels.csv")
    parser.add_argument("--k", type=int, default=10)
    parser.add_argument("--output", default="qwen_query_comparison_metrics.json")
    args = parser.parse_args()
    if args.k < 1:
        parser.error("--k must be positive")

    records = json.loads(Path(args.results).read_text(encoding="utf-8"))
    labels = {}
    with Path(args.labels).open(newline="", encoding="utf-8-sig") as stream:
        for row in csv.DictReader(stream):
            key = (int(row["case_id"]), row["product_id"])
            grade = (row.get("relevance") or "").strip()
            if grade not in {"0", "1", "2"}:
                raise ValueError(f"Unlabeled/invalid relevance for case/product {key}: {grade!r}")
            if key in labels:
                raise ValueError(f"Duplicate label for {key}")
            labels[key] = int(grade)

    summary = defaultdict(list)
    by_category = defaultdict(lambda: defaultdict(list))
    per_case = []

    for record in records:
        cid = record["case_id"]
        pool_ids = [p["product_id"] for p in record["products"]]
        if not pool_ids:
            print(f"Skipping empty case {cid}")
            continue
        if len(pool_ids) != len(set(pool_ids)):
            raise ValueError(f"Duplicate product ID in case {cid}")
        pool_set = set(pool_ids)
        grades = {pid: labels[(cid, pid)] for pid in pool_ids}
        ideal_dcg = dcg(sorted(grades.values(), reverse=True)[:args.k])
        relevant_total = sum(grade == 2 for grade in grades.values())
        case_metrics = {}
        for method, ids in record["rankings"].items():
            if len(ids) != len(set(ids)) or not set(ids).issubset(pool_set):
                raise ValueError(f"Invalid ranking for {method} case {cid}")
            expected = (
                {p["product_id"] for p in record["products"]
                 if p["product_id"] in ids}
            )
            if len(ids) != len(expected):
                raise ValueError(f"Invalid duplicate ranking for case {cid}")
            m = compute_metrics(ids, grades, ideal_dcg, args.k, relevant_total)
            case_metrics[method] = m
            summary[method].append(m)
            by_category[record["category"]][method].append(m)

        print(f"\\n{cid:02}. {record['category']} — {record['user_request']}")
        for method, m in case_metrics.items():
            print(f"  {method:22} nDCG@{args.k}={m['ndcg']:.4f}"
                  f"  MRR@{args.k}={m['mrr']:.4f}"
                  f"  P@{args.k}={m['precision']:.4f}"
                  f"  pooled_recall={m['pooled_recall']:.4f}")

        per_case.append({
            "case_id": cid,
            "category": record["category"],
            "user_request": record["user_request"],
            "candidate_counts": record["candidate_counts"],
            "metrics": case_metrics,
        })

    keys = ("ndcg", "mrr", "precision", "pooled_recall")

    def avg(rows):
        return {key: sum(row[key] for row in rows) / len(rows) for key in keys}

    means = {method: avg(rows) for method, rows in summary.items()}
    category_means = {
        cat: {method: avg(rows) for method, rows in methods.items()}
        for cat, methods in by_category.items()
    }

    print("\\nOVERALL MEANS — same 24 requests, shared label pool")
    for method, m in means.items():
        print(f"  {method:22} nDCG@{args.k}={m['ndcg']:.4f}"
              f"  MRR@{args.k}={m['mrr']:.4f}"
              f"  P@{args.k}={m['precision']:.4f}"
              f"  pooled_recall={m['pooled_recall']:.4f}")

    print("\\nBY CATEGORY (nDCG@k)")
    for cat, metrics in category_means.items():
        print(f"  {cat}: " + ", ".join(
            f"{method}={values['ndcg']:.3f}"
            for method, values in metrics.items()
        ))

    output = {"k": args.k, "cases": per_case, "means": means,
              "category_means": category_means}
    Path(args.output).write_text(json.dumps(output, indent=2), encoding="utf-8")
    print(f"\\nSaved {args.output}")


if __name__ == "__main__":
    main()
