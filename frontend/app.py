"""Smart Inventory Assistant: web front end.

Runs on ECS Fargate behind an Application Load Balancer that signs users in with Amazon Cognito. Every
call goes to the inventory function with the load balancer's signed token; the function decides whose
inventory the request may touch. This app holds no AWS data permissions of its own.
"""

from __future__ import annotations

import os

import streamlit as st

import api_client
from auth import display_name, require_sign_in

CURRENCY = os.environ.get("CURRENCY_CODE", "KES")

st.set_page_config(page_title="Smart Inventory Assistant", page_icon="📦", layout="wide")
token = require_sign_in()

st.title("📦 Smart Inventory Assistant")
st.caption("Stock levels, sales and restocks for a small shop, with an alert when an item runs low.")
who = display_name(token)
if who:
    st.sidebar.caption(f"Signed in as {who}")

page = st.sidebar.radio("Navigate", ["Inventory", "Add product", "Restock / sale", "Stock history"])


def load_products(search: str | None = None) -> list[dict]:
    try:
        return api_client.list_products(token, search)
    except api_client.ApiError as exc:
        st.error(str(exc))
        st.stop()


if page == "Inventory":
    try:
        totals = api_client.summary(token)
        a, b, c, d = st.columns(4)
        a.metric("Products", totals["products"])
        b.metric("Low stock", totals["low_stock"])
        c.metric("Out of stock", totals["out_of_stock"])
        d.metric(f"Stock value ({CURRENCY})", f"{totals['stock_value']:,.2f}")
    except (api_client.ApiError, KeyError):
        st.warning("Totals are unavailable right now.")

    left, right = st.columns([4, 1])
    term = left.text_input("Search by name or category", "", max_chars=100)
    right.write("")
    if right.button("🔄 Refresh"):
        st.rerun()

    products = load_products(term or None)
    if not products:
        st.info("No products yet. Add one from the 'Add product' page.")
    for p in products:
        with st.container(border=True):
            c1, c2, c3, c4 = st.columns([3, 2, 2, 1])
            c1.markdown(f"**{p['name']}**  \n{p['category']}")
            c2.metric(f"Price ({CURRENCY})", f"{p['price']:,.2f}")
            low = p["current_stock"] <= p["low_stock_threshold"]
            c3.metric("Stock", p["current_stock"], delta="⚠️ Low stock" if low else None, delta_color="inverse")
            if c4.button("Delete", key=f"delete_{p['product_id']}"):
                try:
                    api_client.delete_product(token, p["product_id"])
                    st.rerun()
                except api_client.ApiError as exc:
                    st.error(str(exc))

elif page == "Add product":
    st.subheader("Add a new product")
    with st.form("add_product", clear_on_submit=True):
        name = st.text_input("Product name", max_chars=100)
        category = st.text_input("Category", "Uncategorized", max_chars=100)
        price = st.number_input(f"Price ({CURRENCY})", min_value=0.0, step=1.0)
        stock = st.number_input("Starting stock", min_value=0, step=1)
        threshold = st.number_input("Low stock threshold", min_value=0, step=1, value=10,
                                    help="Alert when stock falls to or below this level")
        if st.form_submit_button("Add product"):
            try:
                api_client.create_product(token, {"name": name, "category": category, "price": price,
                                                  "starting_stock": int(stock), "low_stock_threshold": int(threshold)})
                st.success(f"Added '{name}' to inventory.")
            except api_client.ApiError as exc:
                st.error(str(exc))

elif page == "Restock / sale":
    st.subheader("Record a restock or a sale")
    products = load_products()
    if not products:
        st.info("No products yet. Add one from the 'Add product' page.")
    else:
        by_id = {p["product_id"]: p for p in products}
        chosen = st.selectbox("Product", list(by_id), format_func=lambda i: by_id[i]["name"])
        st.info(f"Current stock: **{by_id[chosen]['current_stock']}** units")
        action = st.radio("Action", ["Restock", "Sale"], horizontal=True)
        quantity = st.number_input("Quantity", min_value=1, step=1)
        if st.button("Submit"):
            try:
                updated = api_client.record_movement(token, chosen, action.lower(), int(quantity))
                verb = "Restocked" if action == "Restock" else "Sold"
                st.success(f"{verb} {int(quantity)} × {updated['name']}. New stock: {updated['current_stock']}")
                if action == "Sale" and updated["current_stock"] <= updated["low_stock_threshold"]:
                    st.warning("Stock is at or below the low-stock threshold.")
            except api_client.ApiError as exc:
                st.error(str(exc))

else:
    st.subheader("Stock movement history")
    products = load_products()
    if not products:
        st.info("No products yet. Add one from the 'Add product' page.")
    else:
        by_id = {p["product_id"]: p for p in products}
        chosen = st.selectbox("Product", list(by_id), format_func=lambda i: by_id[i]["name"])
        try:
            movements = api_client.history(token, chosen)
        except api_client.ApiError as exc:
            st.error(str(exc))
            movements = []
        if not movements:
            st.info("No stock movements recorded yet for this product.")
        for m in movements:
            icon, sign = ("🟢", "+") if m["change_type"] == "restock" else ("🔴", "-")
            st.write(f"{icon} **{m['change_type'].title()}** {sign}{m['quantity']} units → stock after: "
                     f"**{m['resulting_stock']}**  _{m['timestamp']}_")
