"""Score a manually labeled 24-request Kroger ranking benchmark.

First fill relevance (0,1,2) for every candidate in
product_benchmark_labels.csv, then run:
    python -m scripts.score_product_benchmark
"""
import argparse
import csv
import json
import math
from collections import defaultdict
from pathlib import Path


def dcg(grades):
    return sum(
        (2 ** grade - 1) / math.log2(index + 2)
        for index, grade in enumerate(grades)
    )


def ndcg_at_k(ids, labels, k):
    gain = dcg([labels[pid] for pid in ids[:k]])
    ideal = dcg(sorted(labels.values(), reverse=True)[:k])
    return gain / ideal if ideal else 0.0


def mrr_at_k(ids, labels, k):
    for index, pid in enumerate(ids[:k], 1):
        if labels[pid] == 2:
            return 1 / index
    return 0.0


def precision_at_k(ids, labels, k):
    # Fixed denominator k for a standard P@k; short pools are penalized.
    return sum(labels[pid] == 2 for pid in ids[:k]) / k


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--results", default="product_benchmark_results.json")
    parser.add_argument("--labels", default="product_benchmark_labels.csv")
    parser.add_argument("--k", type=int, default=10)
    args = parser.parse_args()

    if args.k <= 0:
        parser.error("--k must be positive")

    records = json.loads(Path(args.results).read_text(encoding="utf-8"))
    labels = {}
    with Path(args.labels).open(encoding="utf-8-sig", newline="") as file:
        for row in csv.DictReader(file):
            key = (int(row["case_id"]), row["item_name"], row["product_id"])
            label = row["relevance"].strip()
            if label not in {"0", "1", "2"}:
                raise ValueError(f"Missing relevance label for {key}")
            if key in labels:
                raise ValueError(f"Duplicate label for {key}")
            labels[key] = int(label)

    scores = defaultdict(list)
    for record in records:
        case_id = record["case_id"]
        item_name = record["item_name"]
        ids = [p["product_id"] for p in record["products"]]
        pool_labels = {
            pid: labels[(case_id, item_name, pid)]
            for pid in ids
        }
        if not ids:
            print(f"Skipping empty pool for case {case_id}: {item_name}")
            continue

        print(f"\n{case_id:02}. {record['category']}: {record['user_request']}")
        for method, ranked_ids in record["rankings"].items():
            if (len(ranked_ids) != len(ids)
                    or len(set(ranked_ids)) != len(ids)
                    or set(ranked_ids) != set(ids)):
                raise ValueError(f"Ranking mismatch for case {case_id}: {method}")
            measurements = (
                ndcg_at_k(ranked_ids, pool_labels, args.k),
                mrr_at_k(ranked_ids, pool_labels, args.k),
                precision_at_k(ranked_ids, pool_labels, args.k),
            )
            scores[method].append(measurements)
            print(f"  {method:24} nDCG@{args.k}={measurements[0]:.4f} "
                  f"MRR@{args.k}={measurements[1]:.4f} "
                  f"P@{args.k}={measurements[2]:.4f}")

    print("\nMEAN METRICS")
    for method, data in scores.items():
        averages = [sum(row[i] for row in data) / len(data) for i in range(3)]
        print(f"{method:24} nDCG@{args.k}={averages[0]:.4f} "
              f"MRR@{args.k}={averages[1]:.4f} "
              f"P@{args.k}={averages[2]:.4f} (n={len(data)})")


if __name__ == "__main__":
    main()
