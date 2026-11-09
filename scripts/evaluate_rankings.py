
"""Evaluate saved Kroger and semantic rankings using manual labels.

Run:
    python -m scripts.evaluate_rankings
"""

import csv
import json
import math
from pathlib import Path


EXPERIMENT_PATH = Path("ranking_experiment.json")
LABELS_PATH = Path("ranking_labels.csv")
K = 10


def dcg(relevances):
    return sum(
        (2 ** rel - 1) / math.log2(index + 2)
        for index, rel in enumerate(relevances)
    )


def ndcg_at_k(ordered_ids, labels, k=10):
    relevances = [
        labels[product_id]
        for product_id in ordered_ids[:k]
    ]

    actual_dcg = dcg(relevances)

    ideal_relevances = sorted(
        labels.values(), reverse=True
    )[:k]

    ideal_dcg = dcg(ideal_relevances)

    return (
        actual_dcg / ideal_dcg
        if ideal_dcg > 0
        else 0.0
    )


def mrr_at_k(ordered_ids, labels, k=10):
    for rank, product_id in enumerate(
        ordered_ids[:k], start=1
    ):
        if labels[product_id] == 2:
            return 1.0 / rank

    return 0.0


def precision_at_k(ordered_ids, labels, k=10):
    relevant_count = sum(
        labels[product_id] == 2
        for product_id in ordered_ids[:k]
    )
    return relevant_count / k


def load_labels():
    labels = {}

    with LABELS_PATH.open(
        newline="", encoding="utf-8-sig"
    ) as file:
        reader = csv.DictReader(file)

        for row in reader:
            query = row["query"]
            product_id = row["product_id"]
            value = row["relevance"].strip()

            if value not in {"0", "1", "2"}:
                raise ValueError(
                    f"Missing or invalid label: "
                    f"{query} / {product_id}"
                )

            key = (query, product_id)

            if key in labels:
                raise ValueError(
                    f"Duplicate label: {key}"
                )

            labels[key] = int(value)

    return labels


def main():
    experiment = json.loads(
        EXPERIMENT_PATH.read_text(encoding="utf-8")
    )

    all_labels = load_labels()
    scores_by_method = {}

    for item in experiment:
        query = item["query"]

        product_ids = [
            p["product_id"]
            for p in item["products"]
        ]

        expected_keys = {
            (query, product_id)
            for product_id in product_ids
        }

        if not expected_keys.issubset(all_labels):
            missing = expected_keys - set(all_labels)
            raise ValueError(
                f"Missing labels: {missing}"
            )

        labels = {
            product_id: all_labels[(query, product_id)]
            for product_id in product_ids
        }

        print("\nQUERY:", query)

        for method, ordered_ids in item["rankings"].items():
            if (
                len(ordered_ids) != len(product_ids)
                or set(ordered_ids) != set(product_ids)
                or len(set(ordered_ids)) != len(ordered_ids)
            ):
                raise ValueError(
                    f"Invalid ranking for {query}: {method}"
                )

            ndcg = ndcg_at_k(ordered_ids, labels, K)
            mrr = mrr_at_k(ordered_ids, labels, K)
            precision = precision_at_k(
                ordered_ids, labels, K
            )

            print(
                f"{method:22} "
                f"nDCG@10={ndcg:.4f} "
                f"MRR@10={mrr:.4f} "
                f"P@10={precision:.4f}"
            )

            scores_by_method.setdefault(
                method, []
            ).append((ndcg, mrr, precision))

    print("\n" + "=" * 65)
    print("MEAN SCORES ACROSS QUERIES")
    print("=" * 65)

    for method, rows in scores_by_method.items():
        count = len(rows)

        avg_ndcg = sum(r[0] for r in rows) / count
        avg_mrr = sum(r[1] for r in rows) / count
        avg_precision = sum(r[2] for r in rows) / count

        print(
            f"{method:22} "
            f"nDCG@10={avg_ndcg:.4f} "
            f"MRR@10={avg_mrr:.4f} "
            f"P@10={avg_precision:.4f}"
        )


if __name__ == "__main__":
    main()
