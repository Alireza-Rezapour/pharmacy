"""Pharmacy Management System – application entry point.

Run with:   streamlit run app.py
"""
import streamlit as st

import config
from core.db import DatabaseError, check_database
from ui.navigation import render_navigation
from ui.theme import load_css
from views import (
    coming_soon, customers, dashboard, inventory, master_data, products,
    purchases, reports, sales,
)

# Must be the first Streamlit command.
st.set_page_config(
    page_title=config.APP_TITLE,
    page_icon=config.APP_ICON,
    layout="wide",
    initial_sidebar_state="collapsed",
)

# Screens that are implemented. Any other navigation item shows a placeholder.
PAGES = {
    "dashboard": dashboard.render,
    "products": products.render,
    "inventory": inventory.render,
    "purchases": purchases.render,
    "sales": sales.render,
    "customers": customers.render,
    "master_data": master_data.render,
    "reports": reports.render,
}


def main() -> None:
    load_css()

    # Stop early, with a clear message, if the database cannot be used.
    try:
        check_database()
    except DatabaseError as exc:
        st.error(str(exc), icon=":material/error:")
        st.caption("پس از رفع مشکل، صفحه را دوباره بارگذاری کنید.")
        st.stop()

    # In an RTL layout the first column is on the right -> navigation on the right.
    nav_col, content_col = st.columns([1, 4], gap="large")

    with nav_col:
        active = render_navigation()

    with content_col:
        try:
            render_page = PAGES.get(active["key"])
            if render_page:
                render_page()
            
        except DatabaseError as exc:
            st.error(str(exc), icon=":material/error:")


main()