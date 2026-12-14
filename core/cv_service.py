"""Local Python Starlette/Uvicorn service exposing the real YOLO+ByteTrack CV pipeline, simulation, and benchmarks."""

from __future__ import annotations

import argparse
import asyncio
from dataclasses import asdict
import json
from pathlib import Path
import threading
import time
from typing import Any, Dict, Optional

import cv2
import pandas as pd
import torch
from starlette.applications import Starlette
from starlette.responses import FileResponse, JSONResponse, Response, StreamingResponse
from starlette.routing import Route
import uvicorn

from core.signal_controller import ControlMode
from core.video_processor import VideoTrafficProcessor, validate_video_source
from simulation.benchmark import run_controlled_benchmark
from simulation.traffic_engine import TrafficSimulationEngine


BASE_DIR = Path(__file__).resolve().parent.parent
UPLOADS_DIR = BASE_DIR / "data" / "uploads"
OUTPUTS_DIR = BASE_DIR / "outputs"
UPLOADS_DIR.mkdir(parents=True, exist_ok=True)
OUTPUTS_DIR.mkdir(parents=True, exist_ok=True)


class EngineState:
    def __init__(self) -> None:
        self.lock = threading.RLock()
        self.proc_lock = threading.RLock()
        self.processor = VideoTrafficProcessor(
            settings_path=BASE_DIR / "config" / "settings.yaml",
            roi_path=BASE_DIR / "config" / "roi.json",
        )
        self.cv_running = False
        self.cv_paused = False
        self.cv_loop = True
        self.cv_source: str = str(BASE_DIR / "assets" / "demo_traffic.mp4")
        self.cv_source_label: str = "Bundled Demo (Intersection Pie-IX-Sherbrooke)"
        self.cv_error: Optional[str] = None
        self.cv_thread: Optional[threading.Thread] = None
        self.latest_jpeg: Optional[bytes] = None
        self.frame_seq: int = 0
        self.telemetry_seq: int = 1
        self.frame_cond = threading.Condition()
        self.latest_telemetry: Dict[str, Any] = self.processor.build_telemetry_payload()

        self.sim_engine = TrafficSimulationEngine(seed=42, mode=ControlMode.ADAPTIVE, scenario="moderate")
        self.sim_running = False
        self.sim_thread: Optional[threading.Thread] = None
        self.last_benchmark: Optional[Dict[str, Any]] = None

        self._prepare_preview_frame()
        with self.lock:
            self.publish_telemetry_locked(self.processor.build_telemetry_payload())
        threading.Thread(target=self._prewarm_model, daemon=True).start()

    def _prewarm_model(self) -> None:
        try:
            with self.proc_lock:
                self.processor.detector.ensure_loaded()
        except Exception:
            pass

    def publish_telemetry_locked(self, payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Atomically bumps telemetry_seq and enriches payload inside STATE.lock."""
        data = dict(payload if payload is not None else self.processor.build_telemetry_payload())
        self.telemetry_seq += 1
        data["telemetry_seq"] = self.telemetry_seq
        data["cv_running"] = self.cv_running
        data["cv_paused"] = self.cv_paused
        data["cv_error"] = self.cv_error
        data["source_label"] = self.cv_source_label
        data["cuda_available"] = torch.cuda.is_available()
        self.latest_telemetry = data
        return data

    def _prepare_preview_frame(self, source_path: Optional[str] = None) -> None:
        target = Path(source_path) if source_path else (BASE_DIR / "assets" / "demo_traffic.mp4")
        if target.exists():
            cap = cv2.VideoCapture(str(target))
            ok, frame = cap.read()
            cap.release()
            if ok and frame is not None:
                annotated = self.processor.draw_annotations(
                    frame.copy(),
                    [],
                    None,
                    None,
                    self.processor.signal_controller.snapshot(),
                )
                ok_enc, buf = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 85])
                if ok_enc:
                    self.latest_jpeg = buf.tobytes()
                    self.frame_seq += 1


STATE = EngineState()


def _cv_worker(source: str, loop: bool) -> None:
    cap = None
    try:
        with STATE.proc_lock:
            STATE.processor.detector.ensure_loaded()
        with STATE.lock:
            STATE.cv_error = None

        cap_arg: str | int = int(source) if source.isdigit() else source
        cap = cv2.VideoCapture(cap_arg)
        if not cap.isOpened():
            with STATE.lock:
                STATE.cv_error = f"Failed to open video source: {source}"
                STATE.cv_running = False
                STATE.publish_telemetry_locked()
            return

        fps = float(cap.get(cv2.CAP_PROP_FPS) or 15.0)
        if fps <= 1.0 or fps > 120.0:
            fps = 15.0
        dt = 1.0 / fps

        while True:
            with STATE.lock:
                if not STATE.cv_running:
                    break
                paused = STATE.cv_paused

            if paused:
                time.sleep(0.08)
                continue

            t_start = time.perf_counter()
            ok, frame = cap.read()
            if not ok or frame is None:
                if loop and not source.isdigit() and not source.startswith("rtsp://"):
                    cap.set(cv2.CAP_PROP_POS_FRAMES, 0)
                    continue
                with STATE.lock:
                    STATE.cv_running = False
                    STATE.publish_telemetry_locked()
                break

            with STATE.proc_lock:
                annotated, telemetry = STATE.processor.process_frame(frame, dt_video_sec=dt)
            ok_enc, buf = cv2.imencode(".jpg", annotated, [cv2.IMWRITE_JPEG_QUALITY, 78])
            with STATE.lock:
                if ok_enc:
                    STATE.latest_jpeg = buf.tobytes()
                    STATE.frame_seq += 1
                STATE.publish_telemetry_locked(telemetry)
                with STATE.frame_cond:
                    STATE.frame_cond.notify_all()

            proc_dt = time.perf_counter() - t_start
            sleep_for = max(0.005, dt - proc_dt)
            time.sleep(sleep_for)
    except Exception as exc:
        with STATE.lock:
            STATE.cv_error = str(exc)
            STATE.cv_running = False
            STATE.publish_telemetry_locked()
    finally:
        if cap is not None:
            cap.release()
        with STATE.frame_cond:
            STATE.frame_cond.notify_all()


def _sim_worker() -> None:
    while True:
        with STATE.lock:
            if not STATE.sim_running:
                break
            STATE.sim_engine.step(dt_sec=0.5)
        time.sleep(0.25)


async def health(request) -> JSONResponse:
    with STATE.lock:
        return JSONResponse(
            {
                "status": "ok",
                "model": STATE.processor.detector.loaded_model_name or STATE.processor.detector.model_path,
                "device": STATE.processor.detector.device,
                "cuda_available": torch.cuda.is_available(),
                "cv_running": STATE.cv_running,
                "cv_paused": STATE.cv_paused,
                "cv_error": STATE.cv_error,
                "source_label": STATE.cv_source_label,
                "sim_running": STATE.sim_running,
            }
        )


async def cv_start(request) -> JSONResponse:
    body = await request.json() if await request.body() else {}
    source_type = body.get("source_type", "demo")
    source_value = str(body.get("source_value", "")).strip()
    loop = bool(body.get("loop", True))

    if source_type == "demo":
        resolved = str(BASE_DIR / "assets" / "demo_traffic.mp4")
        label = "Bundled Demo (Intersection Pie-IX-Sherbrooke)"
    elif source_type == "webcam":
        resolved = source_value if source_value.isdigit() else "0"
        label = f"Webcam Device #{resolved}"
    elif source_type == "stream":
        resolved = source_value
        label = f"Live Stream ({source_value[:48]})"
    elif source_type == "upload":
        resolved = source_value
        raw_name = Path(source_value).name
        clean_name = raw_name.split("_", 1)[1] if len(raw_name) > 37 and raw_name[36] == "_" and raw_name[:36].count("-") == 4 else raw_name
        display_name = str(body.get("source_label") or clean_name).strip()
        label = f"Uploaded Video ({display_name})"
    else:
        return JSONResponse({"error": f"Unsupported source_type: {source_type}"}, status_code=400)

    ok, msg, info = await asyncio.to_thread(validate_video_source, resolved)
    if not ok:
        with STATE.lock:
            STATE.cv_error = msg
            STATE.publish_telemetry_locked()
        return JSONResponse({"error": msg}, status_code=400)

    with STATE.lock:
        STATE.cv_running = False
    if STATE.cv_thread and STATE.cv_thread.is_alive():
        await asyncio.to_thread(STATE.cv_thread.join, 1.5)

    with STATE.proc_lock:
        STATE.processor.reset_state()
        if not resolved.isdigit() and not resolved.startswith("rtsp://"):
            STATE._prepare_preview_frame(resolved)
        telemetry = STATE.processor.build_telemetry_payload()
    with STATE.lock:
        STATE.cv_source = resolved
        STATE.cv_source_label = label
        STATE.cv_loop = loop
        STATE.cv_paused = False
        STATE.cv_error = None
        STATE.cv_running = True
        STATE.publish_telemetry_locked(telemetry)
        with STATE.frame_cond:
            STATE.frame_cond.notify_all()
        STATE.cv_thread = threading.Thread(target=_cv_worker, args=(resolved, loop), daemon=True)
        STATE.cv_thread.start()

    return JSONResponse({"ok": True, "source_label": label, "info": info})


async def cv_upload(request) -> JSONResponse:
    form = await request.form(max_part_size=1024 * 1024 * 1024)
    file_item = form.get("file")
    if file_item is None:
        return JSONResponse({"error": "No video file uploaded."}, status_code=400)

    filename = Path(getattr(file_item, "filename", "uploaded.mp4")).name
    ext = Path(filename).suffix.lower()
    if ext not in {".mp4", ".avi", ".mov", ".webm", ".mkv"}:
        return JSONResponse({"error": f"Unsupported video format '{ext}'. Allowed: MP4, AVI, MOV, WEBM, MKV."}, status_code=400)

    dest = UPLOADS_DIR / filename
    total_bytes = 0
    with dest.open("wb") as out_f:
        while True:
            chunk = await file_item.read(1024 * 1024)
            if not chunk:
                break
            total_bytes += len(chunk)
            await asyncio.to_thread(out_f.write, chunk)

    if total_bytes == 0:
        dest.unlink(missing_ok=True)
        return JSONResponse({"error": "Uploaded file is empty."}, status_code=400)

    ok, msg, info = await asyncio.to_thread(validate_video_source, str(dest))
    if not ok:
        dest.unlink(missing_ok=True)
        return JSONResponse({"error": msg}, status_code=400)

    return JSONResponse({"ok": True, "path": str(dest), "filename": filename, "info": info})


async def cv_validate_file(request) -> JSONResponse:
    body = await request.json() if await request.body() else {}
    file_path = str(body.get("path", "")).strip()
    if not file_path:
        return JSONResponse({"error": "Missing file path."}, status_code=400)
    resolved = Path(file_path).resolve()
    uploads_root = UPLOADS_DIR.resolve()
    if resolved.parent != uploads_root and uploads_root not in resolved.parents:
        return JSONResponse({"error": "Invalid upload file location."}, status_code=400)

    ok, msg, info = await asyncio.to_thread(validate_video_source, str(resolved))
    if not ok:
        return JSONResponse({"error": msg}, status_code=400)
    return JSONResponse({"ok": True, "path": str(resolved), "filename": resolved.name, "info": info})


async def cv_control(request) -> JSONResponse:
    action = request.path_params["action"]
    if action == "pause":
        with STATE.lock:
            STATE.cv_paused = True
            STATE.publish_telemetry_locked()
            with STATE.frame_cond:
                STATE.frame_cond.notify_all()
    elif action == "resume":
        with STATE.lock:
            STATE.cv_paused = False
            STATE.publish_telemetry_locked()
            with STATE.frame_cond:
                STATE.frame_cond.notify_all()
    elif action == "stop":
        with STATE.lock:
            STATE.cv_running = False
            STATE.cv_paused = False
            STATE.publish_telemetry_locked()
            with STATE.frame_cond:
                STATE.frame_cond.notify_all()
    elif action == "reset":
        with STATE.lock:
            STATE.cv_running = False
            STATE.cv_paused = False
        with STATE.proc_lock:
            STATE.processor.reset_state()
            STATE._prepare_preview_frame()
            telemetry = STATE.processor.build_telemetry_payload()
        with STATE.lock:
            STATE.publish_telemetry_locked(telemetry)
            with STATE.frame_cond:
                STATE.frame_cond.notify_all()
    else:
        return JSONResponse({"error": f"Unknown action: {action}"}, status_code=400)
    with STATE.lock:
        return JSONResponse({"ok": True, "cv_running": STATE.cv_running, "cv_paused": STATE.cv_paused})


async def cv_frame(request) -> Response:
    with STATE.lock:
        data = STATE.latest_jpeg
    if not data:
        return Response(status_code=204)
    return Response(content=data, media_type="image/jpeg", headers={"Cache-Control": "no-store"})


def _wait_next_frame(last_seq: int, timeout: float = 0.5) -> tuple[int, Optional[bytes], bool]:
    with STATE.frame_cond:
        if STATE.frame_seq == last_seq and STATE.cv_running:
            STATE.frame_cond.wait(timeout=timeout)
        return STATE.frame_seq, STATE.latest_jpeg, STATE.cv_running


def _wait_next_telemetry(last_seq: int, timeout: float = 1.0) -> tuple[int, Dict[str, Any]]:
    with STATE.frame_cond:
        if STATE.telemetry_seq == last_seq:
            STATE.frame_cond.wait(timeout=timeout)
        with STATE.lock:
            return STATE.telemetry_seq, dict(STATE.latest_telemetry)


async def cv_stream(request) -> StreamingResponse:
    async def generate():
        last_seq = -1
        last_sent_at = 0.0
        while True:
            if await request.is_disconnected():
                break
            seq, data, running = await asyncio.to_thread(_wait_next_frame, last_seq, 0.4)
            now = time.monotonic()
            if data and seq != last_seq:
                if (now - last_sent_at) < 0.065 and running:
                    await asyncio.sleep(0.02)
                    continue
                last_seq = seq
                last_sent_at = time.monotonic()
                header = (
                    b"--frame\r\n"
                    b"Content-Type: image/jpeg\r\n"
                    + f"Content-Length: {len(data)}\r\n\r\n".encode("ascii")
                )
                yield header + data + b"\r\n"
            elif not running:
                if data and last_seq == -1:
                    last_seq = seq
                    last_sent_at = time.monotonic()
                    header = (
                        b"--frame\r\n"
                        b"Content-Type: image/jpeg\r\n"
                        + f"Content-Length: {len(data)}\r\n\r\n".encode("ascii")
                    )
                    yield header + data + b"\r\n"
                await asyncio.sleep(0.1)

    return StreamingResponse(
        generate(),
        media_type="multipart/x-mixed-replace; boundary=frame",
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Pragma": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )


async def cv_events(request) -> StreamingResponse:
    """Server-Sent Events pushing atomic telemetry & signal transitions synchronously with processed frames."""
    async def event_stream():
        last_seq = -1
        while True:
            if await request.is_disconnected():
                break
            seq, payload = await asyncio.to_thread(_wait_next_telemetry, last_seq, 1.0)
            if seq != last_seq:
                last_seq = seq
                yield f"data: {json.dumps(payload)}\n\n".encode("utf-8")
            else:
                yield b": keepalive\n\n"

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-store, must-revalidate",
            "Pragma": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


async def cv_telemetry(request) -> JSONResponse:
    with STATE.lock:
        payload = dict(STATE.latest_telemetry)
        payload["telemetry_seq"] = STATE.telemetry_seq
        payload["cv_running"] = STATE.cv_running
        payload["cv_paused"] = STATE.cv_paused
        payload["cv_error"] = STATE.cv_error
        payload["source_label"] = STATE.cv_source_label
        payload["cuda_available"] = torch.cuda.is_available()
        return JSONResponse(payload)


async def cv_settings(request) -> JSONResponse:
    if request.method == "GET":
        with STATE.proc_lock:
            p = STATE.processor
            return JSONResponse(
                {
                    "confidence_threshold": p.detector.confidence_threshold,
                    "inference_resolution": p.detector.inference_resolution,
                    "frame_skip": p.frame_skip,
                    "device": p.detector.device,
                    "cuda_available": torch.cuda.is_available(),
                    "signal_mode": p.signal_controller.mode.value,
                    "min_green_sec": p.signal_controller.min_green_sec,
                    "max_green_sec": p.signal_controller.max_green_sec,
                    "yellow_sec": p.signal_controller.yellow_sec,
                    "all_red_sec": p.signal_controller.all_red_sec,
                    "fixed_green_sec": p.signal_controller.fixed_green_sec,
                    "max_wait_threshold_sec": p.signal_controller.max_wait_threshold_sec,
                    "lane_capacity_vehicles": p.congestion.lane_capacity_vehicles,
                    "moderate_density_threshold": p.congestion.moderate_threshold,
                    "heavy_density_threshold": p.congestion.heavy_threshold,
                    "severe_density_threshold": p.congestion.severe_threshold,
                }
            )

    body = await request.json()
    with STATE.proc_lock:
        p = STATE.processor
        p.detector.update_params(
            confidence_threshold=body.get("confidence_threshold"),
            inference_resolution=body.get("inference_resolution"),
            device=body.get("device"),
        )
        if "frame_skip" in body:
            p.frame_skip = max(1, min(10, int(body["frame_skip"])))
        if "signal_mode" in body:
            p.signal_controller.set_mode(ControlMode(body["signal_mode"]))
        p.signal_controller.update_timing_params(
            min_green_sec=body.get("min_green_sec"),
            max_green_sec=body.get("max_green_sec"),
            yellow_sec=body.get("yellow_sec"),
            all_red_sec=body.get("all_red_sec"),
            fixed_green_sec=body.get("fixed_green_sec"),
            max_wait_threshold_sec=body.get("max_wait_threshold_sec"),
        )
        p.congestion.update_thresholds(
            lane_capacity_vehicles=body.get("lane_capacity_vehicles"),
            moderate_threshold=body.get("moderate_density_threshold"),
            heavy_threshold=body.get("heavy_density_threshold"),
            severe_threshold=body.get("severe_density_threshold"),
        )
        if not STATE.cv_running:
            STATE._prepare_preview_frame()
        telemetry = p.build_telemetry_payload()
    with STATE.lock:
        STATE.publish_telemetry_locked(telemetry)
        STATE.sim_engine.controller.update_timing_params(
            min_green_sec=body.get("min_green_sec"),
            max_green_sec=body.get("max_green_sec"),
            yellow_sec=body.get("yellow_sec"),
            all_red_sec=body.get("all_red_sec"),
            fixed_green_sec=body.get("fixed_green_sec"),
            max_wait_threshold_sec=body.get("max_wait_threshold_sec"),
        )
        with STATE.frame_cond:
            STATE.frame_cond.notify_all()
    return JSONResponse({"ok": True})


async def cv_roi(request) -> JSONResponse:
    roi_file = BASE_DIR / "config" / "roi.json"
    if request.method == "GET":
        return JSONResponse(json.loads(roi_file.read_text(encoding="utf-8")))

    body = await request.json()
    if "approaches" not in body:
        return JSONResponse({"error": "Missing 'approaches' key in ROI payload."}, status_code=400)
    roi_file.write_text(json.dumps(body, indent=2), encoding="utf-8")
    with STATE.proc_lock:
        STATE.processor.update_roi_from_dict(body)
        if not STATE.cv_running:
            STATE._prepare_preview_frame()
        telemetry = STATE.processor.build_telemetry_payload()
    with STATE.lock:
        STATE.publish_telemetry_locked(telemetry)
        with STATE.frame_cond:
            STATE.frame_cond.notify_all()
    return JSONResponse({"ok": True})


async def cv_csv(request) -> Response:
    with STATE.proc_lock:
        records = list(STATE.processor.history_records)
    if not records:
        return JSONResponse({"error": "No CV telemetry history recorded yet."}, status_code=400)
    csv_path = OUTPUTS_DIR / "cv_telemetry.csv"
    pd.DataFrame(records).to_csv(csv_path, index=False)
    return FileResponse(path=csv_path, filename="cv_telemetry.csv", media_type="text/csv")


async def sim_control(request) -> JSONResponse:
    action = request.path_params["action"]
    body = await request.json() if await request.body() else {}

    with STATE.lock:
        if action == "start":
            if not STATE.sim_running:
                STATE.sim_running = True
                STATE.sim_thread = threading.Thread(target=_sim_worker, daemon=True)
                STATE.sim_thread.start()
        elif action == "pause":
            STATE.sim_running = False
        elif action == "reset":
            STATE.sim_running = False
            seed = int(body.get("seed", STATE.sim_engine.sim.seed))
            scenario = body.get("scenario")
            STATE.sim_engine.reset(seed=seed, scenario=scenario)
        elif action == "step":
            steps = max(1, min(20, int(body.get("steps", 1))))
            for _ in range(steps):
                STATE.sim_engine.step(dt_sec=0.5)
        elif action == "config":
            if "mode" in body:
                STATE.sim_engine.controller.set_mode(ControlMode(body["mode"]))
            if "arrival_rates" in body:
                STATE.sim_engine.sim.set_arrival_rates(body["arrival_rates"])
            if "scenario" in body:
                STATE.sim_engine.reset(seed=int(body.get("seed", STATE.sim_engine.sim.seed)), scenario=body["scenario"])
            if "force_approach" in body:
                STATE.sim_engine.controller.force_phase_switch(body["force_approach"])
        else:
            return JSONResponse({"error": f"Unknown sim action: {action}"}, status_code=400)

        state = STATE.sim_engine.get_state()
        state["sim_running"] = STATE.sim_running
        return JSONResponse(state)


async def sim_state(request) -> JSONResponse:
    with STATE.lock:
        state = STATE.sim_engine.get_state()
        state["sim_running"] = STATE.sim_running
        return JSONResponse(state)


async def benchmark_run(request) -> JSONResponse:
    body = await request.json() if await request.body() else {}
    scenario = str(body.get("scenario", "asymmetric"))
    seed = int(body.get("seed", 42))
    duration_sec = max(30.0, min(600.0, float(body.get("duration_sec", 180.0))))
    custom_rates = body.get("custom_rates")
    fixed_green_sec = float(body.get("fixed_green_sec", 25.0))

    csv_path = OUTPUTS_DIR / "benchmark_latest.csv"
    comp = run_controlled_benchmark(
        scenario=scenario,
        seed=seed,
        duration_sec=duration_sec,
        custom_rates=custom_rates,
        fixed_green_sec=fixed_green_sec,
        export_csv_path=csv_path,
    )
    payload = {
        "scenario": comp.scenario,
        "seed": comp.seed,
        "duration_sec": comp.duration_sec,
        "arrival_rates": comp.arrival_rates,
        "fixed": asdict(comp.fixed),
        "adaptive": asdict(comp.adaptive),
        "improvements_pct": comp.improvements_pct,
        "timeline": comp.timeline,
    }
    with STATE.lock:
        STATE.last_benchmark = payload
    return JSONResponse(payload)


async def benchmark_csv(request) -> Response:
    csv_path = OUTPUTS_DIR / "benchmark_latest.csv"
    if not csv_path.exists():
        run_controlled_benchmark(export_csv_path=csv_path)
    return FileResponse(path=csv_path, filename="benchmark_comparison.csv", media_type="text/csv")


routes = [
    Route("/health", health),
    Route("/cv/start", cv_start, methods=["POST"]),
    Route("/cv/upload", cv_upload, methods=["POST"]),
    Route("/cv/validate-file", cv_validate_file, methods=["POST"]),
    Route("/cv/control/{action}", cv_control, methods=["POST"]),
    Route("/cv/frame", cv_frame, methods=["GET"]),
    Route("/cv/stream", cv_stream, methods=["GET"]),
    Route("/cv/events", cv_events, methods=["GET"]),
    Route("/cv/telemetry", cv_telemetry, methods=["GET"]),
    Route("/cv/settings", cv_settings, methods=["GET", "POST"]),
    Route("/cv/roi", cv_roi, methods=["GET", "POST"]),
    Route("/cv/csv", cv_csv, methods=["GET"]),
    Route("/sim/state", sim_state, methods=["GET"]),
    Route("/sim/{action}", sim_control, methods=["POST"]),
    Route("/benchmark/run", benchmark_run, methods=["POST"]),
    Route("/benchmark/csv", benchmark_csv, methods=["GET"]),
]

app = Starlette(debug=False, routes=routes)


def main() -> None:
    parser = argparse.ArgumentParser(description="Smart Traffic CV Service")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8001)
    args = parser.parse_args()
    uvicorn.run(app, host=args.host, port=args.port, log_level="warning")


if __name__ == "__main__":
    main()
