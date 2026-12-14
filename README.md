# AI Smart Traffic Management System

An end-to-end Computer Vision and Adaptive Traffic Signal Control engineering platform built with **Ultralytics YOLO**, **ByteTrack**, **OpenCV**, **PyTorch**, **NumPy/Pandas**, and dual dashboard frontends (**React + Express Web Control Center** and **Streamlit**).

## Key Capabilities

- **Real-Time Vehicle Detection & Classification**: Detects `car`, `motorcycle`, `bus`, `truck`, and `bicycle` using `yolo11n.pt` (with automatic CUDA GPU / CPU selection and `yolov8n.pt` fallback).
- **Multi-Object Tracking (ByteTrack)**: Assigns persistent tracking IDs across frames, calculates directional trajectories, detects stationary queued vehicles, and prevents duplicate counting across brief occlusions.
- **Polygon ROI & Vector Line-Crossing Counting**: Configurable North, East, South, and West polygon approaches with directional entry/exit line-crossing math and flow-rate calculation.
- **Congestion & Queue Estimation**: Computes lane density ratios, congestion tiers (`Free Flow`, `Moderate`, `Heavy`, `Severe`), and explicitly labeled uncalibrated estimates of queue length and wait time.
- **Explicit FSM Signal Controller**: Mutually exclusive 4-approach Finite-State Machine (`GREEN -> YELLOW -> ALL_RED -> NEXT_GREEN`) enforcing `min_green=10s`, `max_green=60s`, `yellow=3s`, `all_red=2s`, and starvation override (`max_wait=75s`).
- **Interactive 4-Way Simulation & Controlled A/B Benchmarks**: Compares Fixed-Time vs AI Adaptive control over identical seeded arrival schedules with CSV export.

## Project Structure

```text
├── app.py                   # Streamlit dashboard (http://localhost:8501)
├── server.ts                # Express + Vite server bridging port 3000 to Python CV service
├── setup.bat / run.bat      # Windows installation and launch scripts
├── config/
│   ├── settings.yaml        # Model, tracking, congestion, and signal timing config
│   └── roi.json             # Calibrated polygon ROIs & counting lines
├── core/
│   ├── detector.py          # Ultralytics YOLO wrapper (CPU/CUDA)
│   ├── tracker.py           # ByteTrack trajectory, direction, and stationary analysis
│   ├── vehicle_counter.py   # Point-in-polygon ROI + vector line-crossing counter
│   ├── congestion.py        # Density, queue length, and congestion classification
│   ├── signal_controller.py # Explicit FSM for Fixed-Time and AI Adaptive control
│   ├── video_processor.py   # End-to-end CV pipeline + annotation + validation
│   └── cv_service.py        # Starlette/Uvicorn local CV & simulation API
├── simulation/
│   ├── intersection.py      # 4-way intersection physics and reproducible RNG
│   ├── traffic_engine.py    # Simulation engine coupling intersection + signal FSM
│   └── benchmark.py         # Controlled A/B benchmark + CSV export
├── dashboard/               # Modular Streamlit charts, components, and styles
├── src/                     # React + TypeScript + Tailwind Control Center UI
├── assets/demo_traffic.mp4  # Bundled CC BY-SA 4.0 urban intersection sample video
├── tests/                   # Automated pytest unit & real-video integration tests
└── docs/                    # Technical documentation (EN) & Arabic defense guide (AR)
```

## Quick Start (Windows)

```bat
setup.bat
run.bat
```

To launch the React + Express Control Center on `http://localhost:3000`:

```bat
run.bat web
```

## Running Tests

```bash
.venv/bin/pytest -v tests/
npx --yes tsx --test src/utils/trafficMetrics.test.ts
```
