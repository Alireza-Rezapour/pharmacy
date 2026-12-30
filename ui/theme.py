"""Loads the custom CSS (RTL, fonts, colors, cards, navigation)."""
import streamlit as st

import config


def load_css() -> None:
    # Read on every run (no caching) so edits to style.css apply on refresh.
    css = (config.ASSETS_DIR / "style.css").read_text(encoding="utf-8")
    st.markdown(f"<style>{css}</style>", unsafe_allow_html=True)