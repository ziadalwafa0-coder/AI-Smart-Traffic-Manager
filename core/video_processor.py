"""Real-time Computer Vision video pipeline with ROI visualization, telemetry, and error handling."""

from __future__ import annotations

from dataclasses import asdict
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple
import logging
import time

import cv2
import numpy as np
import pandas as pd
import yaml

from .congestion import CongestionEstimator, SystemCongestion
from .detector import VehicleDetector
from .signal_controller import ApproachDemand, ControlMode, SignalSnapshot, TrafficSignalController
from .tracker import TrackedVehicle, VehicleTracker
from .vehicle_counter import CountingStats, VehicleCounter, ZoneConfig

logger = logging.getLogger(__name__)


ZONE_BGR_COLORS: Dict[str, tuple[int, int, int]] = {
    "North": (248, 189, 56),   # #38BDF8 sky
    "South": (153, 211, 52),   # #34D399 emerald
    "East": (36, 191, 251),    # #FBBF24 amber
    "West": (182, 114, 244),   # #F472B6 pink
}

CLASS_BGR_COLORS: Dict[str, tuple[int, int, int]] = {
    "car": (248, 189, 56),
    "truck": (36, 191, 251),
    "bus": (113, 204, 46),
    "motorcycle": (182, 114, 244),
    "bicycle": (160, 230, 120),
}


def validate_video_source(source: str | int) -> Tuple[bool, str, Optional[dict]]:
    """Checks whether a video file, camera index, or stream URL can be opened cleanly."""
    if isinstance(source, str):
        s = source.strip()
        if not s:
            return False, "Video source path or URL is empty.", None
        if not (s.startswith("http://") or s.startswith("https://") or s.startswith("rtsp://") or s.isdigit()):
            p = Path(s)
            if not p.exists():
                return False, f"Video file not found: {s}", None
            if p.stat().st_size == 0:
                return False, f"Video file is empty (0 bytes): {s}", None
        cap_arg: str | int = int(s) if s.isdigit() else s
    else:
        cap_arg = int(source)

    cap = cv2.VideoCapture(cap_arg)
    if not cap.isOpened():
        cap.release()
        return False, f"Unable to open video source '{source}'. Check device connection, file codec, or stream URL.", None

    ok, frame = cap.read()
    if not ok or frame is None or frame.size == 0:
        cap.release()
        return False, f"Opened source '{source}', but failed to decode an initial video frame.", None

    info = {
        "width": int(cap.get(cv2.CAP_PROP_FRAME_WIDTH) or frame.shape[1]),
        "height": int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT) or frame.shape[0]),
        "fps": float(cap.get(cv2.CAP_PROP_FPS) or 15.0),
        "frame_count": int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0),
    }
    cap.release()
    return True, "Video source validated.", info


class VideoTrafficProcessor:
    """End-to-end CV pipeline: VideoCapture -> YOLO -> ByteTrack -> ROI Counter -> Congestion -> Signal FSM."""

    def __init__(
        self,
        settings_path: str | Path = "config/settings.yaml",
        roi_path: str | Path = "config/roi.json",
    ) -> None:
        self.settings_path = Path(settings_path)
        self.roi_path = Path(roi_path)
        self.settings = self._load_settings(self.settings_path)

        det_cfg = self.settings.get("detection", {})
        trk_cfg = self.settings.get("tracking", {})
        cong_cfg = self.settings.get("congestion", {})
        sig_cfg = self.settings.get("signal_control", {})

        self.detector = VehicleDetector(
            model_path=det_cfg.get("model_path", "models/yolo11n.pt"),
            fallback_model=det_cfg.get("fallback_model", "models/yolov8n.pt"),
            confidence_threshold=det_cfg.get("confidence_threshold", 0.25),
            iou_threshold=det_cfg.get("iou_threshold", 0.45),
            inference_resolution=det_cfg.get("inference_resolution", 640),
            device=det_cfg.get("device", "auto"),
            target_classes={int(k): str(v) for k, v in det_cfg.get("target_classes", {}).items()} or None,
        )
        self.tracker = VehicleTracker(
            history_length=trk_cfg.get("history_length", 30),
            stationary_displacement_px=trk_cfg.get("stationary_displacement_px", 8.0),
            stationary_window_frames=trk_cfg.get("stationary_window_frames", 12),
            track_loss_grace_frames=trk_cfg.get("track_loss_grace_frames", 30),
        )
        self.counter = VehicleCounter.from_json(self.roi_path)
        self.congestion = CongestionEstimator(
            lane_capacity_vehicles=cong_cfg.get("lane_capacity_vehicles", 8),
            moderate_threshold=cong_cfg.get("moderate_density_threshold", 0.25),
            heavy_threshold=cong_cfg.get("heavy_density_threshold", 0.55),
            severe_threshold=cong_cfg.get("severe_density_threshold", 0.80),
            assumed_vehicle_spacing_m=cong_cfg.get("assumed_vehicle_spacing_m", 6.0),
            jam_occupancy_ratio=cong_cfg.get("jam_occupancy_ratio", 0.35),
        )
        weights = sig_cfg.get("demand_weights", {})
        self.signal_controller = TrafficSignalController(
            mode=ControlMode(sig_cfg.get("mode", "adaptive")),
            min_green_sec=sig_cfg.get("min_green_sec", 10.0),
            max_green_sec=sig_cfg.get("max_green_sec", 60.0),
            yellow_sec=sig_cfg.get("yellow_sec", 3.0),
            all_red_sec=sig_cfg.get("all_red_sec", 2.0),
            fixed_green_sec=sig_cfg.get("fixed_green_sec", 25.0),
            max_wait_threshold_sec=sig_cfg.get("max_wait_threshold_sec", 75.0),
            w_vehicle_count=weights.get("vehicle_count", 1.0),
            w_queue_length=weights.get("queue_length", 1.8),
            w_arrival_rate=weights.get("arrival_rate", 0.8),
            w_waiting_time=weights.get("waiting_time", 0.25),
        )

        self.frame_skip: int = max(1, int(det_cfg.get("frame_skip", 1)))
        self.tracker_config: str = trk_cfg.get("tracker_config", "bytetrack.yaml")
        self.max_display_width: int = int(self.settings.get("video", {}).get("max_display_width", 960))

        self.frame_idx: int = 0
        self.elapsed_video_sec: float = 0.0
        self.current_fps: float = 0.0
        self.detection_fps: float = 0.0
        self.tracking_fps: float = 0.0
        self.detection_latency_ms: float = 0.0
        self.tracking_latency_ms: float = 0.0
        self.processing_latency_ms: float = 0.0
        self.confidence_stats: Dict[str, Any] = {"mean": 0.0, "min": 0.0, "max": 0.0, "count": 0}
        self.history_records: List[Dict[str, Any]] = []
        self.last_vehicles: List[TrackedVehicle] = []
        self.last_stats: Optional[CountingStats] = None
        self.last_congestion: Optional[SystemCongestion] = None
        self.last_signal: Optional[SignalSnapshot] = self.signal_controller.snapshot()

    @staticmethod
    def _load_settings(path: Path) -> dict:
        if path.exists():
            return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        return {}

    def reset_state(self) -> None:
        self.frame_idx = 0
        self.elapsed_video_sec = 0.0
        self.current_fps = 0.0
        self.detection_fps = 0.0
        self.tracking_fps = 0.0
        self.detection_latency_ms = 0.0
        self.tracking_latency_ms = 0.0
        self.processing_latency_ms = 0.0
        self.confidence_stats = {"mean": 0.0, "min": 0.0, "max": 0.0, "count": 0}
        self.history_records.clear()
        self.last_vehicles = []
        self.last_stats = None
        self.last_congestion = None
        self.detector.reset_tracker()
        self.tracker.reset()
        self.counter.reset()
        self.signal_controller.reset()
        self.last_signal = self.signal_controller.snapshot()

    def update_roi_from_dict(self, roi_payload: dict) -> None:
        approaches = roi_payload.get("approaches", roi_payload)
        zones: Dict[str, ZoneConfig] = {}
        for name, cfg in approaches.items():
            poly = [(float(p[0]), float(p[1])) for p in cfg["polygon"]]
            line_raw = cfg["counting_line"]
            line = ((float(line_raw[0][0]), float(line_raw[0][1])), (float(line_raw[1][0]), float(line_raw[1][1])))
            edir_raw = cfg.get("entry_direction", [0, 1])
            zones[name] = ZoneConfig(
                name=name,
                polygon=poly,
                counting_line=line,
                entry_direction=(float(edir_raw[0]), float(edir_raw[1])),
                color=cfg.get("color", "#38BDF8"),
            )
        self.counter.update_zones(zones)

    def _build_demands(self, cong: Optional[SystemCongestion], stats: Optional[CountingStats]) -> Dict[str, ApproachDemand]:
        demands: Dict[str, ApproachDemand] = {}
        for z in ["North", "East", "South", "West"]:
            zc = cong.zones.get(z) if cong else None
            demands[z] = ApproachDemand(
                vehicle_count=zc.vehicle_count if zc else 0,
                queue_length=zc.estimated_queue_vehicles if zc else 0,
                arrival_rate_per_min=stats.per_zone_flow_per_min.get(z, 0.0) if stats else 0.0,
                avg_waiting_sec=zc.estimated_wait_sec if zc else 0.0,
            )
        return demands

    def process_frame(self, frame: np.ndarray, dt_video_sec: float = 1.0 / 15.0) -> Tuple[np.ndarray, Dict[str, Any]]:
        """Processes a single BGR video frame and returns (annotated_frame, telemetry_dict)."""
        t0 = time.perf_counter()
        self.frame_idx += 1
        self.elapsed_video_sec += dt_video_sec

        # Resize frame to match calibration width if larger
        h, w = frame.shape[:2]
        if w > self.max_display_width:
            scale = self.max_display_width / float(w)
            frame = cv2.resize(frame, (self.max_display_width, int(h * scale)), interpolation=cv2.INTER_LINEAR)
        fh, fw = frame.shape[:2]
        frame_area_px = float(fh * fw)
        zone_polygons = {name: zcfg.polygon for name, zcfg in self.counter.zones.items()}

        run_inference = (self.frame_idx == 1) or (self.frame_idx % self.frame_skip == 0)
        if run_inference:
            t_det0 = time.perf_counter()
            detections = self.detector.detect_and_track(frame, tracker_config=self.tracker_config, persist=True)
            t_trk0 = time.perf_counter()
            det_ms = (t_trk0 - t_det0) * 1000.0
            vehicles = self.tracker.update(detections, self.frame_idx, dt_sec=dt_video_sec)
            stats = self.counter.process_frame(vehicles, self.elapsed_video_sec)
            zone_names = list(self.counter.zones.keys())
            cong = self.congestion.estimate(
                vehicles,
                stats,
                zone_names,
                zone_polygons=zone_polygons,
                frame_area_px=frame_area_px,
            )
            trk_ms = (time.perf_counter() - t_trk0) * 1000.0

            self.detection_latency_ms = round(det_ms, 1)
            self.tracking_latency_ms = round(trk_ms, 1)
            if det_ms > 0.0:
                inst_det_fps = 1000.0 / det_ms
                self.detection_fps = round(
                    0.7 * self.detection_fps + 0.3 * inst_det_fps if self.detection_fps > 0 else inst_det_fps, 1
                )
            if trk_ms > 0.0:
                inst_trk_fps = 1000.0 / trk_ms
                self.tracking_fps = round(
                    0.7 * self.tracking_fps + 0.3 * inst_trk_fps if self.tracking_fps > 0 else inst_trk_fps, 1
                )

            if detections:
                confs = [d.confidence for d in detections]
                self.confidence_stats = {
                    "mean": round(sum(confs) / len(confs), 3),
                    "min": round(min(confs), 3),
                    "max": round(max(confs), 3),
                    "count": len(confs),
                }
            else:
                self.confidence_stats = {"mean": 0.0, "min": 0.0, "max": 0.0, "count": 0}

            demands = self._build_demands(cong, stats)
            sig = self.signal_controller.step(dt_video_sec, demands)

            self.last_vehicles = vehicles
            self.last_stats = stats
            self.last_congestion = cong
            self.last_signal = sig
        else:
            extrapolated: List[TrackedVehicle] = []
            for v in self.last_vehicles:
                if len(v.trajectory) >= 2 and not v.is_stationary:
                    vx = v.trajectory[-1][0] - v.trajectory[-2][0]
                    vy = v.trajectory[-1][1] - v.trajectory[-2][1]
                    x1, y1, x2, y2 = v.bbox
                    new_bbox = (x1 + vx, y1 + vy, x2 + vx, y2 + vy)
                    new_center = (v.center[0] + vx, v.center[1] + vy)
                    extrapolated.append(
                        TrackedVehicle(
                            track_id=v.track_id,
                            class_name=v.class_name,
                            confidence=v.confidence,
                            bbox=new_bbox,
                            center=new_center,
                            prev_center=v.center,
                            direction_label=v.direction_label,
                            velocity_px_per_frame=v.velocity_px_per_frame,
                            is_stationary=v.is_stationary,
                            frames_seen=v.frames_seen,
                            last_seen_frame=self.frame_idx,
                            stationary_duration_sec=v.stationary_duration_sec,
                            zone=v.zone,
                            trajectory=[*v.trajectory, new_center],
                        )
                    )
                else:
                    extrapolated.append(v)
            vehicles = extrapolated
            self.last_vehicles = vehicles
            stats = self.last_stats
            cong = self.last_congestion
            demands = self._build_demands(cong, stats)
            sig = self.signal_controller.step(dt_video_sec, demands)
            self.last_signal = sig

        elapsed_proc = max(1e-4, time.perf_counter() - t0)
        self.processing_latency_ms = round(elapsed_proc * 1000.0, 1)
        inst_fps = 1.0 / elapsed_proc
        self.current_fps = round(0.7 * self.current_fps + 0.3 * inst_fps, 1) if self.current_fps > 0 else round(inst_fps, 1)

        annotated = self.draw_annotations(frame.copy(), vehicles, stats, cong, sig)

        if not self.history_records or (self.elapsed_video_sec - self.history_records[-1]["timestamp_sec"]) >= 0.5:
            self.history_records.append(
                {
                    "timestamp_sec": round(self.elapsed_video_sec, 2),
                    "frame_idx": self.frame_idx,
                    "total_unique": stats.total_unique_vehicles if stats else 0,
                    "in_view": stats.current_in_view if stats else 0,
                    "flow_per_min": stats.overall_flow_per_min if stats else 0.0,
                    "density_ratio": cong.overall_density_ratio if cong else 0.0,
                    "congestion_level": cong.overall_level if cong else "Free Flow",
                    "estimated_avg_wait_sec": cong.estimated_avg_wait_sec if cong else 0.0,
                    "estimated_queue_vehicles": cong.total_estimated_queue_vehicles if cong else 0,
                    "active_approach": sig.active_approach if sig else "North",
                    "phase_state": sig.phase_state.value if sig else "GREEN",
                    "fps": self.current_fps,
                }
            )
            if len(self.history_records) > 600:
                self.history_records = self.history_records[-600:]

        telemetry = self.build_telemetry_payload()
        return annotated, telemetry

    def draw_annotations(
        self,
        canvas: np.ndarray,
        vehicles: List[TrackedVehicle],
        stats: Optional[CountingStats],
        cong: Optional[SystemCongestion],
        sig: Optional[SignalSnapshot],
    ) -> np.ndarray:
        overlay = canvas.copy()
        for zname, zcfg in self.counter.zones.items():
            color = ZONE_BGR_COLORS.get(zname, (248, 189, 56))
            pts = np.array(zcfg.polygon, dtype=np.int32)
            if len(pts) >= 3:
                cv2.fillPoly(overlay, [pts], color)
                cv2.polylines(canvas, [pts], isClosed=True, color=color, thickness=2)
                lx, ly = int(pts[0][0]) + 6, int(pts[0][1]) + 18
                light_state = sig.approach_lights.get(zname, "RED") if sig else "RED"
                cv2.putText(
                    canvas,
                    f"{zname} [{light_state}]",
                    (lx, max(18, ly)),
                    cv2.FONT_HERSHEY_SIMPLEX,
                    0.5,
                    color,
                    2,
                    cv2.LINE_AA,
                )
            p1 = (int(zcfg.counting_line[0][0]), int(zcfg.counting_line[0][1]))
            p2 = (int(zcfg.counting_line[1][0]), int(zcfg.counting_line[1][1]))
            cv2.line(canvas, p1, p2, (255, 255, 255), 2, cv2.LINE_AA)
            cv2.circle(canvas, p1, 4, color, -1)
            cv2.circle(canvas, p2, 4, color, -1)

        cv2.addWeighted(overlay, 0.12, canvas, 0.88, 0, canvas)

        for v in vehicles:
            x1, y1, x2, y2 = [int(round(c)) for c in v.bbox]
            color = CLASS_BGR_COLORS.get(v.class_name, (248, 189, 56))
            cv2.rectangle(canvas, (x1, y1), (x2, y2), color, 2)

            if len(v.trajectory) >= 2:
                trail_pts = np.array([(int(px), int(py)) for px, py in v.trajectory[-12:]], dtype=np.int32)
                cv2.polylines(canvas, [trail_pts], isClosed=False, color=color, thickness=2)

            dir_short = v.direction_label if v.direction_label not in ("Acquiring",) else "..."
            label = f"#{v.track_id} {v.class_name} {v.confidence:.2f} | {dir_short}"
            (tw, th), _ = cv2.getTextSize(label, cv2.FONT_HERSHEY_SIMPLEX, 0.44, 1)
            ty1 = max(0, y1 - th - 6)
            cv2.rectangle(canvas, (x1, ty1), (x1 + tw + 8, ty1 + th + 6), color, -1)
            cv2.putText(canvas, label, (x1 + 4, ty1 + th + 2), cv2.FONT_HERSHEY_SIMPLEX, 0.44, (15, 23, 42), 1, cv2.LINE_AA)

        if sig is not None:
            hud_label = sig.phase_label or (
                f"ALL_RED -> {sig.next_approach}"
                if sig.phase_state.value == "ALL_RED" and sig.next_approach
                else f"{sig.active_approach} {sig.phase_state.value}"
            )
            hud_text = (
                f"Signal: {hud_label} ({sig.remaining_in_state_sec:.1f}s) "
                f"| Mode: {sig.mode.value.upper()} | FPS: {self.current_fps:.1f}"
            )
            cv2.rectangle(canvas, (8, 8), (640, 34), (11, 17, 32), -1)
            cv2.putText(canvas, hud_text, (14, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (241, 245, 249), 1, cv2.LINE_AA)

        return canvas

    def build_telemetry_payload(self) -> Dict[str, Any]:
        stats = self.last_stats
        cong = self.last_congestion
        # Always pull fresh snapshot from authoritative controller so mode/timing switches never show stale signal
        sig = self.signal_controller.snapshot()
        self.last_signal = sig
        return {
            "data_source": "COMPUTER_VISION",
            "frame_idx": self.frame_idx,
            "timestamp_sec": round(self.elapsed_video_sec, 2),
            "fps": self.current_fps,
            "performance": {
                "processing_fps": self.current_fps,
                "detection_fps": self.detection_fps,
                "tracking_fps": self.tracking_fps,
                "detection_latency_ms": self.detection_latency_ms,
                "tracking_latency_ms": self.tracking_latency_ms,
                "processing_latency_ms": self.processing_latency_ms,
                "active_tracks": len(self.last_vehicles),
                "confidence_stats": dict(self.confidence_stats),
            },
            "model": self.detector.loaded_model_name or self.detector.model_path,
            "device": self.detector.device,
            "counting": asdict(stats) if stats else None,
            "congestion": {
                "overall_density_ratio": cong.overall_density_ratio,
                "overall_level": cong.overall_level,
                "estimated_avg_wait_sec": cong.estimated_avg_wait_sec,
                "total_estimated_queue_vehicles": cong.total_estimated_queue_vehicles,
                "frame_occupancy_ratio": cong.frame_occupancy_ratio,
                "unassigned_vehicles": cong.unassigned_vehicles,
                "is_estimated": True,
                "estimation_basis": cong.estimation_basis,
                "zones": {k: asdict(v) for k, v in cong.zones.items()},
            }
            if cong
            else None,
            "signal": {
                "mode": sig.mode.value,
                "active_approach": sig.active_approach,
                "phase_state": sig.phase_state.value,
                "next_approach": sig.next_approach,
                "phase_label": sig.phase_label,
                "elapsed_in_state_sec": sig.elapsed_in_state_sec,
                "remaining_in_state_sec": sig.remaining_in_state_sec,
                "approach_lights": sig.approach_lights,
                "demand_scores": sig.demand_scores,
                "time_since_served_sec": sig.time_since_served_sec,
                "decision_reason": sig.decision_reason,
                "cycle_count": sig.cycle_count,
                "state_version": sig.state_version,
                "decision_log": sig.decision_log,
            },
            "vehicles": [
                {
                    "track_id": v.track_id,
                    "class_name": v.class_name,
                    "confidence": round(v.confidence, 3),
                    "zone": v.zone or ("Non-Motorized" if v.class_name == "bicycle" else "Unassigned"),
                    "direction": v.direction_label,
                    "is_stationary": v.is_stationary,
                    "stationary_duration_sec": v.stationary_duration_sec,
                    "frames_seen": v.frames_seen,
                }
                for v in self.last_vehicles
            ],
            "history": self.history_records[-120:],
        }

    def run_batch(self, video_path: str | Path, max_frames: Optional[int] = None, output_csv: Optional[str | Path] = None) -> Dict[str, Any]:
        """Runs headless verification/integration pass over a video file and optionally exports CSV."""
        ok, msg, info = validate_video_source(str(video_path))
        if not ok:
            raise ValueError(msg)

        self.reset_state()
        self.detector.ensure_loaded()
        cap = cv2.VideoCapture(str(video_path))
        fps = (info or {}).get("fps", 15.0) or 15.0
        dt = 1.0 / fps

        processed = 0
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            processed += 1
            self.process_frame(frame, dt_video_sec=dt)
            if max_frames is not None and processed >= max_frames:
                break
        cap.release()

        if output_csv and self.history_records:
            Path(output_csv).parent.mkdir(parents=True, exist_ok=True)
            pd.DataFrame(self.history_records).to_csv(output_csv, index=False)

        return self.build_telemetry_payload()
