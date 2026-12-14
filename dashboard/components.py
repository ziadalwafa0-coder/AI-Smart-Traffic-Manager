"""Reusable Streamlit KPI cards and approach metric tables."""

from __future__ import annotations

from typing import Any, Dict

import streamlit as st


def render_kpi_row(telemetry: Dict[str, Any]) -> None:
    counting = telemetry.get("counting") or {}
    cong = telemetry.get("congestion") or {}
    sig = telemetry.get("signal") or {}

    cols = st.columns(4)
    metrics = [
        ("Total Unique Vehicles", str(counting.get("total_unique_vehicles", 0))),
        ("Current in View", str(counting.get("current_in_view", 0))),
        ("Flow Rate (veh/min)", f"{counting.get('overall_flow_per_min', 0.0):.1f}"),
        ("Est. Avg Wait", f"{cong.get('estimated_avg_wait_sec', 0.0):.1f}s"),
        ("Congestion Level", str(cong.get("overall_level", "Free Flow"))),
        ("Processing FPS", f"{telemetry.get('fps', 0.0):.1f}"),
        ("Active Phase", f"{sig.get('active_approach', 'North')} {sig.get('phase_state', 'GREEN')}"),
        ("Remaining Green", f"{sig.get('remaining_in_state_sec', 0.0):.1f}s"),
    ]
    for idx, (label, val) in enumerate(metrics):
        with cols[idx % 4]:
            st.markdown(
                f'<div class="kpi-card"><div class="kpi-label">{label}</div><div class="kpi-value">{val}</div></div>',
                unsafe_allow_html=True,
            )
