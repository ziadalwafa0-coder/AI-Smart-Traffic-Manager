"""Streamlit entry point for the AI Smart Traffic Management System (http://localhost:8501)."""

from __future__ import annotations

from pathlib import Path
import tempfile

import cv2
import pandas as pd
import streamlit as st

from core.signal_controller import ControlMode
from core.video_processor import VideoTrafficProcessor, validate_video_source
from dashboard.charts import (
    build_benchmark_queue_chart,
    build_class_distribution_chart,
    build_count_timeseries_chart,
)
from dashboard.components import render_kpi_row
from dashboard.styles import DARK_CSS
from simulation.benchmark import run_controlled_benchmark
from simulation.traffic_engine import TrafficSimulationEngine


st.set_page_config(
    page_title="AI Smart Traffic Management System",
    layout="wide",
    initial_sidebar_state="expanded",
)
st.markdown(DARK_CSS, unsafe_allow_html=True)


def get_processor() -> VideoTrafficProcessor:
    if "processor" not in st.session_state:
        st.session_state.processor = VideoTrafficProcessor()
    return st.session_state.processor


def get_sim() -> TrafficSimulationEngine:
    if "sim_engine" not in st.session_state:
        st.session_state.sim_engine = TrafficSimulationEngine(seed=42, mode=ControlMode.ADAPTIVE)
    return st.session_state.sim_engine


st.sidebar.title("Smart Traffic Control")
page = st.sidebar.radio(
    "Navigation",
    ["Live CV Monitoring", "Intersection Simulation", "Performance Benchmark", "Documentation"],
)

processor = get_processor()

if page == "Live CV Monitoring":
    st.header("Live Computer Vision Traffic Monitoring")
    source_opt = st.radio("Video Input Source", ["Bundled Demo", "Upload Video", "Webcam", "Stream URL"], horizontal=True)
    source_path = "assets/demo_traffic.mp4"

    if source_opt == "Upload Video":
        uploaded = st.file_uploader("Upload MP4 / AVI / MOV", type=["mp4", "avi", "mov", "webm"])
        if uploaded is not None:
            tmp = Path(tempfile.gettempdir()) / uploaded.name
            tmp.write_bytes(uploaded.getvalue())
            source_path = str(tmp)
    elif source_opt == "Webcam":
        source_path = st.text_input("Camera Device Index", "0")
    elif source_opt == "Stream URL":
        source_path = st.text_input("Authorized Stream URL (RTSP / HTTP)", "")

    conf = st.sidebar.slider("Detection Confidence", 0.1, 0.85, float(processor.detector.confidence_threshold), 0.05)
    imgsz = st.sidebar.selectbox("Inference Resolution", [320, 480, 640, 960], index=2)
    processor.detector.update_params(confidence_threshold=conf, inference_resolution=imgsz)

    max_frames = st.sidebar.number_input("Demo Pass Frames", min_value=30, max_value=600, value=120, step=30)

    if st.button("Run Real-Time CV Analysis", type="primary"):
        ok, msg, info = validate_video_source(source_path)
        if not ok:
            st.error(msg)
        else:
            processor.reset_state()
            processor.detector.ensure_loaded()
            cap = cv2.VideoCapture(int(source_path) if source_path.isdigit() else source_path)
            fps = (info or {}).get("fps", 15.0) or 15.0
            frame_slot = st.empty()
            kpi_slot = st.empty()
            count = 0
            while count < int(max_frames):
                ret, frame = cap.read()
                if not ret:
                    break
                count += 1
                annotated, telemetry = processor.process_frame(frame, dt_video_sec=1.0 / fps)
                rgb = cv2.cvtColor(annotated, cv2.COLOR_BGR2RGB)
                frame_slot.image(rgb, channels="RGB", use_container_width=True)
                with kpi_slot.container():
                    render_kpi_row(telemetry)
            cap.release()
            st.success(f"Processed {count} frames successfully.")

    if processor.history_records:
        telemetry = processor.build_telemetry_payload()
        col1, col2 = st.columns(2)
        with col1:
            st.plotly_chart(build_count_timeseries_chart(telemetry["history"]), use_container_width=True)
        with col2:
            if telemetry.get("counting"):
                st.plotly_chart(
                    build_class_distribution_chart(telemetry["counting"]["class_distribution"]),
                    use_container_width=True,
                )

elif page == "Intersection Simulation":
    st.header("4-Way Intersection Adaptive Simulation (Simulated Data)")
    sim = get_sim()
    mode = st.radio("Signal Control Mode", ["adaptive", "fixed"], horizontal=True)
    sim.controller.set_mode(ControlMode(mode))
    if st.button("Advance Simulation (+10s)"):
        for _ in range(20):
            sim.step(dt_sec=0.5)
    state = sim.get_state()
    st.json(
        {
            "sim_time_sec": state["sim_time_sec"],
            "total_served": state["total_served"],
            "avg_wait_sec": state["avg_wait_sec"],
            "signal": state["signal"],
        }
    )

elif page == "Performance Benchmark":
    st.header("Controlled Fixed-Time vs AI Adaptive Benchmark")
    sc = st.selectbox("Traffic Scenario", ["asymmetric", "heavy", "moderate", "light"])
    seed = st.number_input("Reproducible RNG Seed", min_value=1, max_value=9999, value=42)
    dur = st.slider("Duration (s)", 60, 300, 180, 30)
    if st.button("Run Controlled Experiment", type="primary"):
        res = run_controlled_benchmark(
            scenario=sc,
            seed=int(seed),
            duration_sec=float(dur),
            export_csv_path="outputs/benchmark_latest.csv",
        )
        df = pd.DataFrame(
            [
                {"Metric": "Avg Wait (s)", "Fixed": res.fixed.avg_wait_sec, "Adaptive": res.adaptive.avg_wait_sec, "Delta %": res.improvements_pct["avg_wait_reduction_pct"]},
                {"Metric": "Max Wait (s)", "Fixed": res.fixed.max_wait_sec, "Adaptive": res.adaptive.max_wait_sec, "Delta %": res.improvements_pct["max_wait_reduction_pct"]},
                {"Metric": "Total Served", "Fixed": res.fixed.total_served, "Adaptive": res.adaptive.total_served, "Delta %": res.improvements_pct["served_gain_pct"]},
                {"Metric": "Avg Queue (veh)", "Fixed": res.fixed.avg_queue_length, "Adaptive": res.adaptive.avg_queue_length, "Delta %": res.improvements_pct["avg_queue_reduction_pct"]},
                {"Metric": "Max Queue (veh)", "Fixed": res.fixed.max_queue_length, "Adaptive": res.adaptive.max_queue_length, "Delta %": res.improvements_pct["max_queue_reduction_pct"]},
                {"Metric": "Throughput (veh/min)", "Fixed": res.fixed.throughput_veh_per_min, "Adaptive": res.adaptive.throughput_veh_per_min, "Delta %": res.improvements_pct["throughput_gain_pct"]},
            ]
        )
        st.dataframe(df, use_container_width=True)
        st.plotly_chart(build_benchmark_queue_chart(res.timeline), use_container_width=True)
        st.download_button("Download Benchmark CSV", Path("outputs/benchmark_latest.csv").read_bytes(), "benchmark_comparison.csv", "text/csv")

else:
    st.header("University Engineering Documentation")
    tab1, tab2 = st.tabs(["Technical Documentation (EN)", "Arabic Defense Guide (AR)"])
    with tab1:
        st.markdown(Path("docs/TECHNICAL_DOCUMENTATION.md").read_text(encoding="utf-8"))
    with tab2:
        st.markdown(Path("docs/ARABIC_PRESENTATION_GUIDE.md").read_text(encoding="utf-8"))
