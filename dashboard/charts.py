"""Plotly charts for Streamlit analytics and fixed-vs-adaptive benchmarking."""

from __future__ import annotations

from typing import Any, Dict, List

import plotly.graph_objects as go


def build_count_timeseries_chart(history: List[Dict[str, Any]]) -> go.Figure:
    fig = go.Figure()
    if history:
        xs = [h["timestamp_sec"] for h in history]
        fig.add_trace(go.Scatter(x=xs, y=[h["total_unique"] for h in history], name="Unique Vehicles", line=dict(color="#38BDF8", width=2.5)))
        fig.add_trace(go.Scatter(x=xs, y=[h["in_view"] for h in history], name="Current in View", line=dict(color="#34D399", width=2)))
    fig.update_layout(
        title="Vehicle Count Over Time",
        template="plotly_dark",
        paper_bgcolor="#131C2E",
        plot_bgcolor="#0B1120",
        height=300,
        margin=dict(l=30, r=20, t=40, b=30),
    )
    return fig


def build_class_distribution_chart(class_dist: Dict[str, int]) -> go.Figure:
    classes = list(class_dist.keys())
    counts = [class_dist[c] for c in classes]
    fig = go.Figure(go.Bar(x=classes, y=counts, marker_color=["#38BDF8", "#FBBF24", "#34D399", "#F472B6", "#A3E635"]))
    fig.update_layout(
        title="Vehicle Distribution by Class",
        template="plotly_dark",
        paper_bgcolor="#131C2E",
        plot_bgcolor="#0B1120",
        height=300,
        margin=dict(l=30, r=20, t=40, b=30),
    )
    return fig


def build_benchmark_queue_chart(timeline: List[Dict[str, Any]]) -> go.Figure:
    fig = go.Figure()
    if timeline:
        xs = [t["time_sec"] for t in timeline]
        fig.add_trace(go.Scatter(x=xs, y=[t["fixed_queue"] for t in timeline], name="Fixed-Time Queue", line=dict(color="#FBBF24", width=2)))
        fig.add_trace(go.Scatter(x=xs, y=[t["adaptive_queue"] for t in timeline], name="AI Adaptive Queue", line=dict(color="#38BDF8", width=2.5)))
    fig.update_layout(
        title="Total Queue Length Over Time (Fixed vs Adaptive)",
        template="plotly_dark",
        paper_bgcolor="#131C2E",
        plot_bgcolor="#0B1120",
        height=320,
        margin=dict(l=30, r=20, t=40, b=30),
    )
    return fig
