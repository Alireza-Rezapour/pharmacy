"""Right-side navigation menu."""
import streamlit as st

import config


def _select_page(key: str) -> None:
    st.session_state["active_page"] = key


def get_active_item() -> dict:
    key = st.session_state.setdefault("active_page", config.DEFAULT_PAGE)
    for item in config.NAV_ITEMS:
        if item["key"] == key:
            return item
    return config.NAV_ITEMS[0]


def render_navigation() -> dict:
    """Draw the menu and return the currently selected item."""
    active = get_active_item()
    with st.container(key="nav"):
        st.markdown(
            '<div class="nav-brand"><span class="logo">💊</span>'
            "<div><strong>سامانه مدیریت داروخانه</strong>"
            f"</div></div>",
            unsafe_allow_html=True,
        )
        for item in config.NAV_ITEMS:
            is_active = item["key"] == active["key"]
            # Keys starting with "navfuture_" get a "به‌زودی" badge from the CSS.
            prefix = "nav" if item["ready"] else "navfuture"
            st.button(
                item["label"],
                key=f"{prefix}_{item['key']}",
                icon=item["icon"],
                type="primary" if is_active else "secondary",
                help=None if item["ready"] else "این بخش در فازهای بعدی پیاده‌سازی می‌شود.",
                on_click=_select_page,
                args=(item["key"],),
            )
    return active