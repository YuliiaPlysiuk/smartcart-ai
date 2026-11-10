"""Run from project root: python -m streamlit run ui/streamlit_app.py.

Two workflows: preview only or find-and-add automatically. No per-item checkboxes.
Automatic cart writes happen ONLY on a direct click of 'Find & add to cart'.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st
from dotenv import load_dotenv

from agent.parser import parse_request
from app.kroger_client import KrogerClient
from retrieval.candidate_retriever import retrieve_candidates
from selection.optimizer import optimize_basket, to_cart_items

load_dotenv()
st.set_page_config(page_title="SmartCart AI | Grocery Assistant", page_icon="🛒", layout="wide")
st.markdown("""
<style>
.block-container {max-width: 1220px; padding-top: 2rem; padding-bottom: 3rem;}
section[data-testid="stSidebar"] {background: #f6f8f4;}
@media (prefers-color-scheme: dark) {section[data-testid="stSidebar"] {background: #202820;}}
[data-testid="stMetric"] {background: rgba(34,139,94,.075);padding:16px;border-radius:16px;}
[data-testid="stVerticalBlockBorderWrapper"] {border-radius:18px;}
.stButton button {border-radius:12px;min-height:44px;}
.hero {padding:28px;border-radius:22px;background:linear-gradient(115deg,#174a34,#2f7652);
 color:white;margin-bottom:24px;}
.hero h1 {margin:0;font-size:2.15rem;color:white;}
.hero p {margin:9px 0 0;opacity:.92;font-size:1rem;}
</style>
""", unsafe_allow_html=True)

st.markdown("""<div class="hero"><h1>🛒 SmartCart AI</h1>
<p>Tell us what you need. AI plans it, Kroger finds it, and your basket comes together.</p>
</div>""", unsafe_allow_html=True)

with st.sidebar:
    st.header("Store & delivery")
    location = st.text_input("Kroger location ID", value=os.getenv("KROGER_LOCATION_ID", "01400513"))
    modality = st.radio("Shopping method", ["PICKUP", "DELIVERY"], horizontal=True)
    st.divider()
    st.caption("Auto-add submits directly to your connected Kroger cart when all items pass the app's checks.")
    st.caption("Product titles are not independently verified ingredient or allergen information. Prices and availability may change.")
    st.info(
    "SmartCart AI Product Notice: Products are selected based on available Kroger information and checked against your request to the extent possible."
    "Ingredients, allergens, prices, and availability may change. "
    "Please verify product labels and details before purchasing. "
    "You are responsible for reviewing your final purchases."
    )

request = st.text_area(
    "What are you shopping for?",
    value="Buy milk, large eggs and bread. Keep it under $25.",
    height=105,
    placeholder="e.g., Buy one loaf of whole wheat bread and large eggs under $20",
)
left, right = st.columns([1, 1])
with left:
    preview_clicked = st.button("🔎 Find best picks (preview)", use_container_width=True)
with right:
    auto_clicked = st.button("🛒 Find & add to Kroger cart", type="primary", use_container_width=True)

if preview_clicked or auto_clicked:
    # All previous results disappear at the start of a new search. There are
    # no reused selectbox keys for a previous request (eggs vs oat milk).
    st.session_state.pop("shopping_run", None)
    if not request.strip() or not location.strip():
        st.error("Enter a request and Kroger location ID.")
    else:
        try:
            with st.status("Building your shopping basket...", expanded=True) as progress:
                st.write("Understanding the request...")
                plan = parse_request(request)
                if not plan.items:
                    raise ValueError("I did not identify any shopping items")
                st.write("Searching real Kroger products...")
                kroger = KrogerClient()
                pools = retrieve_candidates(
                    plan=plan, kroger=kroger, location_id=location,
                    limit_per_item=50,
                )
                st.write("Checking constraints and choosing the first suitable products...")
                draft = optimize_basket(
                    plan=plan,
                    pools=pools,
                )
                result = {
                    "plan": plan,
                    "pools": pools,
                    "draft": draft,
                    "request": request,
                    "location": location,
                    "modality": modality,
                    "cart_status": "preview",
                    "cart_message": "",
                }
                if auto_clicked:
                    if not draft.complete:
                        result["cart_status"] = "blocked"
                        result["cart_message"] = (
                            "No products were added. Some requests could not be safely matched; "
                            "see the unresolved items below."
                        )
                    else:
                        # Exactly one write per explicit click. Streamlit reruns
                        # for display/settings do not execute this branch again.
                        payload = to_cart_items(draft, modality)
                        st.write("Submitting selected products to your connected Kroger cart...")
                        try:
                            if kroger.add_to_cart(payload):
                                result["cart_status"] = "added"
                                result["cart_message"] = (
                                    f"Kroger accepted {len(payload)} basket lines (HTTP 204). "
                                    "Check your Kroger cart for final pricing and quantities."
                                )
                            else:
                                result["cart_status"] = "unknown"
                                result["cart_message"] = (
                                    "Kroger did not confirm the add. Check your cart before retrying."
                                )
                        except Exception as exc:
                            result["cart_status"] = "error"
                            result["cart_message"] = (
                                f"Cart request failed: {exc}. Check the Kroger cart "
                                "before trying again to avoid duplicates."
                            )
                st.session_state["shopping_run"] = result
                progress.update(label="Shopping run completed", state="complete", expanded=False)
        except Exception as exc:
            st.error(f"Unable to complete shopping request: {exc}")

run = st.session_state.get("shopping_run")
if run:
    plan, pools, draft = run["plan"], run["pools"], run["draft"]
    st.divider()
    metrics = st.columns(3)
    metrics[0].metric("Shopping items", len(plan.items))
    metrics[1].metric("Estimated subtotal", f"${draft.subtotal:.2f}")
    metrics[2].metric("Budget", f"${plan.budget:.2f}" if plan.budget is not None else "Not specified")

    if run["cart_status"] == "added":
        st.success(run["cart_message"])
    elif run["cart_status"] in {"blocked", "error", "unknown"}:
        st.error(run["cart_message"])
    else:
        st.info("Preview only: nothing has been added to your Kroger cart.")

    st.subheader("Your best picks")
    selected = {option.item_index: option for option in draft.options}
    for i, (item, pool) in enumerate(zip(plan.items, pools)):
        line = selected.get(i)
        with st.container(border=True):
            if line is None:
                st.caption("See unresolved items below. This product was not added to the cart.")
                continue
            product = line.product
            img_col, detail_col = st.columns([1, 4], vertical_alignment="center")
            with img_col:
                if product.get("image_url"):
                    st.image(product["image_url"], width="stretch")
                else:
                    st.markdown("### 🛍️")
                    st.caption("No image available")
            with detail_col:
                st.markdown(f"#### {item.name}")
                st.markdown(f"**{product.get('description') or 'Unnamed product'}**")
                st.caption(f"{product.get('brand') or 'Kroger product'} · {product.get('size') or 'Size unspecified'} · UPC {product.get('upc')}")
                st.markdown(
                    f"**${line.price_each:.2f}** × {line.packages} "
                    f"= **${line.total_price:.2f}**"
                )

                st.caption(line.reason)
                if item.quantity is None:
                    st.caption("Assumed 1 sellable package because no quantity was specified.")
                if "gluten" in (product.get("description") or "").lower():
                    st.caption("Gluten-free wording comes from the Kroger product title; ingredients were not independently verified.")
                if not product.get("stock_level"):
                    st.caption("Live stock status unavailable; Kroger may reject the cart item.")
            with st.expander("Search details"):
                st.write("Queries:", ", ".join(pool.search_queries_used))
                st.write("Found candidates:", len(pool.candidates))

    if draft.unresolved:
        st.subheader("Items needing attention")
        for issue in draft.unresolved:
            st.warning(issue)
        st.caption("For allergies or complex unit conversions, check the product details before ordering.")

    if plan.budget is not None and draft.subtotal > plan.budget:
        st.error("The estimated basket is over budget and was not submitted.")
    st.caption("Subtotal is an estimate using Kroger's regular prices. Taxes, promotions, delivery fees and final cart availability can differ.")
    with st.expander("Parsed shopping plan"):
        st.json(plan.model_dump())
