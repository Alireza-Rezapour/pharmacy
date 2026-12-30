"""Placeholder shown for sections that are not built yet."""
import streamlit as st

from ui.components import page_header


def render(item: dict) -> None:
    page_header(item["label"], "این بخش در فازهای بعدی پیاده‌سازی می‌شود")
    st.warning(
        "این بخش هنوز پیاده‌سازی نشده است. در فاز ۱ فقط داشبورد فعال است.",
        icon=":material/construction:",
    )
    if item["planned"]:
        st.markdown("**قابلیت‌های برنامه‌ریزی‌شده:**")
        for feature in item["planned"]:
            st.markdown(f"- {feature}")