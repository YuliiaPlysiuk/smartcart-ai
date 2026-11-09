# Multi-query product retrieval and ranking

## When does the LLM generate search queries?

- `agent.parser.parse_request(text)` calls the local Qwen/Ollama model.
- The system prompt asks for 1–3 `ShoppingItem.search_queries` per item, plus an optional `intent`.
- The Pydantic schema allows an empty query list, so no queries are guaranteed.
- Manually constructed `ShoppingItem` objects have empty `search_queries` unless supplied.
- `build_search_queries()` always includes the item name (if nonblank), followed by up to three distinct LLM queries. Thus even an empty list works.

## Retrieval behavior

- Each query is sent independently to Kroger Products API with `filter.limit <= 50`.
- The returned products are normalized and deduplicated by Kroger product ID / UPC.
- Queries are merged round-robin to avoid the first search monopolizing the results.
- The **merged result is capped at 50 unique candidates per item**.
- `CandidateSet.search_queries_used` reports every query that was actually sent to Kroger.
- `CandidateSet.ranking_text` contains item intent (or item name) plus global plan preferences. The semantic ranker embeds this text to compare against descriptions/metadata.
- Similarity does **not** prove a product meets an allergy, diet, size or budget constraint.

## Running tests

From the project root:

```powershell
python -m pytest tests/test_candidate_retriever.py tests/test_multi_query_retrieval.py tests/test_semantic_ranker.py tests/test_intent_ranking.py -v
python -m scripts.test_semantic_ranking
```

## Benchmark

There are **24 requests** (6 explicit attributes, 6 ambiguous needs, 6 substitutions, 6 dietary preferences). Each item can produce up to 50 unique products.

First test 4 requests:

```powershell
python -m scripts.benchmark_product_search --max-requests 4 --output-prefix benchmark_smoke
```

Run all 24 using deterministic preset ShoppingPlans to measure retrieval/ranking independent of LLM variability:

```powershell
python -m scripts.benchmark_product_search --max-requests 24 --output-prefix benchmark_full
```

To inspect whether your actual Qwen model emits search queries, use `--mode llm`. This calls the LLM once per request and may yield multiple shopping items:

```powershell
python -m scripts.benchmark_product_search --mode llm --case-ids 7,13 --output-prefix benchmark_llm
```

Adjust `--max-requests` for more or fewer requests. Remember that up to 4 Kroger searches are performed for **each** shopping item, so a large run may generate many API calls.

Each benchmark run writes `<prefix>_results.json` and `<prefix>_labels.csv`. It refuses to overwrite an existing run. Fill **every** `relevance` column in its matching CSV using 0=wrong, 1=partially related, 2=fully relevant, then run:

```powershell
python -m scripts.score_product_benchmark --results benchmark_full_results.json --labels benchmark_full_labels.csv
```

Scores include nDCG@10, MRR@10 and P@10. The multi-query order is a round-robin merge, **not Kroger's single-query original ranking**. To fairly compare single-query vs multi-query recall, use separately labeled and stored candidate sets from the two approaches.


## Controlled Qwen-versus-preset query experiment

After running the preset 24-request benchmark and labeling its products, keep both
`benchmark_full_results.json` and `benchmark_full_labels.csv` in the project root.

Run a short smoke test first:

```powershell
python -m scripts.compare_llm_queries --max-requests 3 --output-prefix qwen_smoke
```

Then the full comparison (Qwen/Ollama and Kroger credentials required):

```powershell
python -m scripts.compare_llm_queries --max-requests 24 --output-prefix qwen_query_comparison
```

The comparison **reuses the exact original preset results** rather than making
fresh baseline API requests. This prevents the baseline from changing between
runs, although prices or availability may have changed since collection.

To isolate LLM **query-generation** performance, both methods retain the
same canonical requested item and ranking text. Qwen only supplies its
`search_queries`. The raw Qwen ShoppingPlan is recorded for analysis.
If Qwen generates more than one shopping item for a request, the script
halts for manual review rather than silently choosing one.

Outputs:
- `qwen_query_comparison_results.json`: each plan, queries, both
  candidate lists, and both ranking orders.
- `qwen_query_comparison_labels.csv`: union of baseline and Qwen
  candidates, with existing relevance labels automatically reused
  by `case_id + product_id`, and blank rows for newly retrieved products.

**All blanks must be labeled manually** (0/1/2), using the same rubric
as the original 24-request experiment. For dietary and allergen
requirements, product titles alone do not guarantee suitability.

Then score:

```powershell
python -m scripts.score_query_comparison --results qwen_query_comparison_results.json --labels qwen_query_comparison_labels.csv | Tee-Object -FilePath qwen_query_comparison_metrics.txt
```

The scores compare preset vs Qwen retrieval, with and without description-only
semantic ranking, against a **shared relevance pool**. The shared ideal DCG
allows valid per-query nDCG comparisons despite changing candidate sets.

`pooled_recall` is coverage relative to the **union of products retrieved by
these systems**, not the true total of relevant products in Kroger. Results
cannot by themselves establish generalization to stores or queries not tested.
