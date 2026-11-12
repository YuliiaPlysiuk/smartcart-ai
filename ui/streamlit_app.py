"""SmartCart AI original UI design, powered by the single-LLM shopping agent.

Run from project root:
    python -m streamlit run ui/streamlit_app.py

The agent never receives a cart-write tool. An explicit button click is required.
A fully ready basket may be added immediately on the user's add-button click;
a basket requiring manual review is never auto-submitted.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import streamlit as st
from dotenv import load_dotenv

from agentic.agent import SmartCartAgent
from app.kroger_client import KrogerClient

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
    st.caption("The single-LLM agent plans, searches Kroger and validates the basket.")
    st.caption("'Find & add' submits only a fully ready basket. Anything needing review requires separate approval.")
    st.info(
        "SmartCart AI Product Notice: Kroger product information may be incomplete. "
        "Check ingredients, allergens, storage instructions, price, and availability before purchasing."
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
    # Don't show a previous basket if a new request fails.
    st.session_state.pop("shopping_run", None)
    st.session_state.pop("approve_basket", None)
    st.session_state["cart_attempted"] = False

    if not request.strip() or not location.strip():
        st.error("Enter a request and Kroger location ID.")
    else:
        try:
            with st.status("Agent is planning and searching Kroger...", expanded=True) as progress:
                kroger = KrogerClient()
                agent = SmartCartAgent(kroger=kroger, on_event=lambda message: st.write(message))
                run = agent.run(request, location, modality)

                result = {
                    "agent_run": run,
                    "request": request,
                    "location": location,
                    "modality": modality,
                    "cart_status": "preview",
                    "cart_message": "",
                }

                if auto_clicked:
                    if run.status == "ready" and not run.blocks:
                        # Mark attempted before calling Kroger, to avoid automatic
                        # retries when an API response is ambiguous.
                        st.session_state["cart_attempted"] = True
                        try:
                            payload = run.cart_items()
                            if kroger.add_to_cart(payload):
                                result["cart_status"] = "added"
                                result["cart_message"] = (
                                    f"Kroger accepted {len(payload)} basket lines (HTTP 204). "
                                    "Check your cart for final quantities and prices."
                                )
                            else:
                                result["cart_status"] = "unknown"
                                result["cart_message"] = (
                                    "Kroger did not confirm the add. Check your cart before retrying."
                                )
                        except Exception as exc:
                            result["cart_status"] = "error"
                            result["cart_message"] = (
                                f"Cart result uncertain: {exc}. Check Kroger before retrying to avoid duplicates."
                            )
                    elif run.status == "needs_review" and not run.blocks:
                        result["cart_status"] = "review"
                        result["cart_message"] = (
                            "No products were added automatically. The agent found details "
                            "that require verification. Review and approve the basket below."
                        )
                    else:
                        result["cart_status"] = "blocked"
                        result["cart_message"] = (
                            "No products were added. The agent could not validate a complete basket."
                        )

                st.session_state["shopping_run"] = result
                progress.update(label=f"Agent completed: {run.status}", state="complete", expanded=False)
        except Exception as exc:
            st.error(f"Unable to complete shopping request: {type(exc).__name__}: {exc}")

saved = st.session_state.get("shopping_run")
if saved:
    run = saved["agent_run"]
    st.divider()
    metrics = st.columns(3)
    metrics[0].metric("Shopping items", len(run.lines))
    metrics[1].metric("Estimated subtotal", f"${run.subtotal:.2f}")
    metrics[2].metric("Budget", f"${run.budget:.2f}" if run.budget is not None else "Not specified")

    if saved["cart_status"] == "added":
        st.success(saved["cart_message"])
    elif saved["cart_status"] in {"blocked", "error", "unknown"}:
        st.error(saved["cart_message"])
    elif saved["cart_status"] == "review":
        st.warning(saved["cart_message"])
    else:
        st.info("Preview only: nothing has been added to your Kroger cart.")

    if run.meals:
        with st.expander("Meal plan", expanded=False):
            for meal in run.meals:
                st.write("• " + meal)

    st.subheader("Your best picks")
    if not run.lines:
        st.info("No complete purchasable basket was produced for this request.")
    for line in run.lines:
        with st.container(border=True):
            image_col, detail_col = st.columns([1, 4], vertical_alignment="center")
            with image_col:
                if line.get("image_url"):
                    st.image(line["image_url"], width="stretch")
                else:
                    st.markdown("### 🛍️")
                    st.caption("No image available")
            with detail_col:
                st.markdown(f"#### {line['ingredient']}")
                st.markdown(f"**{line['description']}**")
                st.caption(f"{line.get('size') or 'Size unspecified'} · UPC {line['upc']}")
                st.markdown(
                    f"**${line['price']:.2f}** × {line['packages']} "
                    f"= **${line['total']:.2f}**"
                )
                if line.get("reason"):
                    st.caption(line["reason"])
                if line.get("quantity") is None:
                    st.caption("No explicit quantity: one package was assumed.")

    if run.blocks:
        st.subheader("Items needing attention")
        for issue in run.blocks:
            st.warning(issue)

    if run.reviews:
        st.subheader("Product details to verify")
        for issue in run.reviews:
            st.warning(issue)

    if run.notes:
        st.info(run.notes)

    st.caption(
        "Subtotal is an estimate based on Kroger product prices. "
        "Promotions, taxes, fees and final availability may differ."
    )
    with st.expander("Agent decisions and searches"):
        st.json(run.trace)
    with st.expander("Extracted shopping requirements"):
        st.json(run.requirements)

    # An approval applies only to the exact request, store and modality
    # that produced the displayed basket.
    inputs_match = (
        saved["request"] == request
        and saved["location"] == location
        and saved["modality"] == modality
    )
    attempted = st.session_state.get("cart_attempted", False)
    if run.status in {"ready", "needs_review"} and not run.blocks:
        st.subheader("Add this basket to Kroger")
        if not inputs_match:
            st.warning("Your request or store settings changed. Run a new preview before approving a cart.")
        if attempted:
            st.info("A cart submission has already been attempted. Check Kroger before trying again.")
        confirmed = st.checkbox(
            "I reviewed the products, package quantities, dietary needs and storage information, and approve this basket.",
            key="approve_basket",
        )
        if st.button(
            "Add reviewed basket to Kroger cart",
            disabled=not confirmed or attempted or not inputs_match,
            use_container_width=True,
        ):
            st.session_state["cart_attempted"] = True
            try:
                payload = run.cart_items()
                if KrogerClient().add_to_cart(payload):
                    saved["cart_status"] = "added"
                    saved["cart_message"] = (
                        f"Kroger accepted {len(payload)} basket lines (HTTP 204). "
                        "Check your cart for final quantities and prices."
                    )
                    st.success(saved["cart_message"])
                else:
                    saved["cart_status"] = "unknown"
                    saved["cart_message"] = "Kroger did not confirm the add. Check your cart before retrying."
                    st.error(saved["cart_message"])
            except Exception as exc:
                saved["cart_status"] = "error"
                saved["cart_message"] = (
                    f"Cart result uncertain: {exc}. Check Kroger before retrying to avoid duplicates."
                )
                st.error(saved["cart_message"])
    else:
        st.caption("Cart submission is unavailable until the agent produces a non-blocked basket.")
