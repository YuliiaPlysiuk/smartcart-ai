
# SmartCart AI — Setup and Reproducibility

**Author:** Yuliia Plysiuk  

## 1. Project Overview

SmartCart AI is a natural-language grocery shopping agent that uses an LLM to understand shopping requests, plan meals, retrieve real Kroger products, and construct shopping baskets.

The agent supports:
- Simple shopping lists and explicit quantities
- Recipes for multiple people
- Multi-day meal planning for families
- Budgets, dietary preferences, and exclusions
- Travel and camping requests with limited refrigeration or cooking equipment
- Optional submission of selected products to a Kroger cart

### Main Pipeline

```text
Natural-language request
        |
        v
LLM Planning (agent/parser.py)
        |
        v
Validated ShoppingPlan (agent/schemas.py)
        |
        v
Kroger Multi-Query Product Retrieval
(retrieval/candidate_retriever.py)
        |
        v
Product Normalization
(app/product_utils.py)
        |
        v
Constraint Filtering and Package Calculation
(selection/constraints.py, selection/quantity_utils.py)
        |
        v
Quality-Aware Basket Optimization
(selection/optimizer.py)
        |
        v
Streamlit Basket Preview
(ui/streamlit_app.py)
        |
        v
Optional Kroger Cart Submission
(app/kroger_client.py)
```

The LLM generates the plan, but does not invent Kroger listings, prices, or UPCs. Those values come from the Kroger Products API.

The current UI uses the quality-aware optimizer directly. Semantic ranking with MiniLM is implemented separately for retrieval experiments.

## 2. Requirements

- Python 3.14
- Kroger developer API credentials
- OpenAI API key
- Kroger customer OAuth authorization for cart submission

Run all commands from the root folder of the repository.

## 3. Installation

### Windows PowerShell

Create and activate a virtual environment:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
```

Install dependencies:

```powershell
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

If using macOS or Linux:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
```

## 4. Environment Variables

I am including .env file with API keys and Kroger Client Secret

## 5. Quick Start — Run the Application

Start Streamlit:

```powershell
python -m streamlit run ui/streamlit_app.py
```

Open the local URL displayed in the terminal, typically:

http://localhost:8501

In the UI:

1. Select a Kroger location and shopping method.
2. Enter a shopping request.
3. Click **Find best picks (preview)**.
4. Inspect the planned ingredients, selected products, quantities, prices, and unresolved items.

Suggested test requests:

```text
Buy milk, eggs, and bread.

Get ingredients for lasagna for 8 people.

Plan three simple dinners for two adults and two children.

Plan food for a 3-day camping trip for
2 adults and 3 children, no refrigerator,
portable stove, $120 budget.
```

The preview performs planning, product retrieval, and basket optimization without modifying the Kroger cart.

**Find & add to Kroger cart** attempts a cart write only after an explicit click and only when the basket passes the current completion checks.

to check the cart log in to krogger with 
plysiukyuliia@gmail.com
password: 3arTzPPb8:Xr

## 6. Test the Kroger API

Run:

```powershell
python -m scripts.test_kroger
```

This checks application authentication, store lookup near ZIP code `45202`, and basic product search.

To test candidate retrieval with the configured Kroger location:

```powershell
python -m scripts.test_candidate_retrieval
```

Both operations use the Products/Locations APIs and do not add anything to a cart.

## 7. Test the LLM Planner

To test one request:

```powershell
python -m scripts.single_test_parser "Plan chicken tacos for 6 people, excluding onions."
```

To run the larger interactive parser test:

```powershell
python -m scripts.test_parser
```

The planner returns a validated `ShoppingPlan` with requested ingredients, quantities, optional meals, constraints, search queries, and assumptions.

These scripts test **planning**, not final Kroger product selection.

## 8. Optional — Kroger OAuth and Cart Access

Actual cart integration requires the customer to authorize Kroger access.

Start the FastAPI application:

```powershell
python -m uvicorn app.main:app --reload --port 8000
```

Open:

http://localhost:8000/auth/kroger

to log in:
plysiukyuliia@gmail.com
password: 3arTzPPb8:Xr

After authorization, Kroger redirects to:

http://localhost:8000/callback

Make sure the redirect URI matches the one registered in the Kroger developer application.

The app stores the user access and refresh tokens locally in `.kroger_user_token.json`.

The implementation uses separate authentication flows:
- Client credentials for Products and Locations
- User OAuth authorization with `cart.basic:write` for cart modifications

The API documentation can be viewed at:

http://localhost:8000/docs



## 9. Run Tests

Run all unit tests from the project root:

```powershell
python -m pytest tests -v
```

The tests cover planning schemas, Kroger product retrieval, ranking, constraint filtering, quantity conversion, and basket optimization.

## 10. Benchmark 1 — LLM Planning (18 Requests)

This benchmark evaluates the LLM's ability to interpret shopping requests, generate ingredient lists, plan meals for multiple people and days, and handle budgets and dietary constraints.

The 18 requests include simple shopping, recipes, family meal planning, travel/camping, and dietary restrictions.

Run:

```powershell
python -m scripts.test_planning_models --provider openai --max-cases 18 --output planning_ta_18.json
```

The output includes the original requests and validated shopping plans.

The repository also contains `planning_openai_18.json` with previously generated results.

To check the saved plans for structural inconsistencies:

```powershell
python -m scripts.audit_plans --input planning_openai_18.json
```

## 11. Benchmark 2 — Product Retrieval and Ranking (24 Queries)

This benchmark evaluates Kroger product retrieval and semantic ranking using 24 shopping requests with manually labeled product relevance.

The evaluation uses **nDCG@10, MRR@10, and Precision@10**.

To reproduce the reported benchmark metrics using saved results and labels (no API calls required):

```powershell
python -m scripts.score_product_benchmark --results benchmark_full_results.json --labels benchmark_full_labels.csv --k 10
```

To run a new benchmark against the Kroger API:

```powershell
python -m scripts.benchmark_product_search --mode preset --max-requests 24 --output-prefix product_ta_full
```

The new run generates JSON results and a CSV file. Product relevance labels must be filled in manually before calculating metrics.

## 12. Benchmark 3 — End-to-End Kroger Basket Selection

This benchmark evaluates the complete pipeline:

**Saved shopping plan → Kroger retrieval → constraint filtering → quantity calculation → basket optimization**

It uses the 18 saved LLM-generated plans to determine which actual Kroger products the agent would select.

Run:

```powershell
python -m scripts.export_kroger_baskets --plans planning_openai_18.json --location 01400513 --max-cases 18 --output kroger_baskets_ta_18.json
```

**Note:** `scripts/export_kroger_baskets.py` must be included in the submitted repository. The script does not modify the Kroger cart.

### Recorded Results

| Metric | Result |
|---|---:|
| Successfully generated plans | 18/18 |
| Planned grocery items | 184 |
| Baskets marked complete | 8/18 (44.4%) |
| Selected product lines | 48 |
| Incomplete baskets | 10/18 |

These results come from the original development run. Live Kroger prices, availability, and selected products may change.

**Limitation:** Basket completion does not guarantee product correctness. The evaluation identified incorrect substitutions, such as spaghetti selected instead of lasagna noodles. Improving product relevance validation remains an important area for future work.


## 13. Repository Structure

```text
smartcart-ai/
|
|-- agent/
|   |-- llm.py
|   |-- parser.py
|   |-- schemas.py
|
|-- app/
|   |-- config.py
|   |-- kroger_client.py
|   |-- main.py
|   |-- product_utils.py
|
|-- retrieval/
|   |-- candidate_retriever.py
|
|-- ranking/
|   |-- semantic_ranker.py
|   |-- hybrid_ranker.py
|   |-- constraint_filter.py
|
|-- selection/
|   |-- constraints.py
|   |-- quantity_utils.py
|   |-- optimizer.py
|   |-- basket.py
|
|-- scripts/
|   |-- test_planning_models.py
|   |-- benchmark_product_search.py
|   |-- score_product_benchmark.py
|   |-- compare_llm_queries.py
|   |-- score_query_comparison.py
|   |-- audit_plans.py
|   |-- benchmark_basket.py
|   |-- ...
|
|-- tests/
|-- ui/
|   |-- streamlit_app.py
|
|-- planning_openai_18.json
|-- benchmark_full_results.json
|-- benchmark_full_labels.csv
|-- requirements.txt
|-- .env.example
|-- README.md
```

