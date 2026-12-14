"""YOLO Vehicle Detector wrapper with hardware-aware CPU/CUDA selection."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional
import logging

import numpy as np
import torch

logger = logging.getLogger(__name__)

# COCO class IDs for the five required traffic vehicle classes
DEFAULT_VEHICLE_CLASSES: Dict[int, str] = {
    1: "bicycle",
    2: "car",
    3: "motorcycle",
    5: "bus",
    7: "truck",
}


@dataclass
class Detection:
    bbox: tuple[float, float, float, float]  # x1, y1, x2, y2
    class_id: int
    class_name: str
    confidence: float
    track_id: Optional[int] = None

    @property
    def center(self) -> tuple[float, float]:
        x1, y1, x2, y2 = self.bbox
        return ((x1 + x2) / 2.0, (y1 + y2) / 2.0)

    @property
    def area(self) -> float:
        x1, y1, x2, y2 = self.bbox
        return max(0.0, x2 - x1) * max(0.0, y2 - y1)


class VehicleDetector:
    """Wraps Ultralytics YOLO for vehicle detection and ByteTrack tracking."""

    def __init__(
        self,
        model_path: str = "models/yolo11n.pt",
        fallback_model: str = "models/yolov8n.pt",
        confidence_threshold: float = 0.25,
        iou_threshold: float = 0.45,
        inference_resolution: int = 640,
        device: str = "auto",
        target_classes: Optional[Dict[int, str]] = None,
    ) -> None:
        self.model_path = model_path
        self.fallback_model = fallback_model
        self.confidence_threshold = float(confidence_threshold)
        self.iou_threshold = float(iou_threshold)
        self.inference_resolution = int(inference_resolution)
        self.device = self.resolve_device(device)
        self.target_classes = target_classes or dict(DEFAULT_VEHICLE_CLASSES)
        self.class_ids = sorted(self.target_classes.keys())
        self.model = None
        self.loaded_model_name: Optional[str] = None
        self.load_error: Optional[str] = None
        self.last_detection_ms: float = 0.0

    @staticmethod
    def resolve_device(requested: str = "auto") -> str:
        req = (requested or "auto").lower().strip()
        if req == "cuda":
            return "cuda" if torch.cuda.is_available() else "cpu"
        if req == "cpu":
            return "cpu"
        return "cuda" if torch.cuda.is_available() else "cpu"

    def load_model(self) -> bool:
        """Loads primary YOLO model, accelerating CPU inference with dynamic ONNX Runtime when available."""
        from ultralytics import YOLO

        candidates = [self.model_path, self.fallback_model, "yolo11n.pt", "yolov8n.pt"]
        seen = set()
        for candidate in candidates:
            if not candidate or candidate in seen:
                continue
            seen.add(candidate)
            try:
                Path(candidate).parent.mkdir(parents=True, exist_ok=True)

                # On CPU, prefer dynamic ONNX Runtime for ~2x faster smooth inference
                if self.device == "cpu" and candidate.endswith(".pt"):
                    onnx_candidate = str(Path(candidate).with_suffix(".onnx"))
                    if not Path(onnx_candidate).exists():
                        try:
                            import onnxruntime  # noqa: F401
                            pt_model = YOLO(candidate)
                            exported = pt_model.export(format="onnx", imgsz=self.inference_resolution, dynamic=True, simplify=True)
                            onnx_candidate = str(exported)
                        except Exception as onnx_exc:
                            logger.info("ONNX export skipped (%s); using PyTorch model.", onnx_exc)
                            onnx_candidate = ""
                    if onnx_candidate and Path(onnx_candidate).exists():
                        try:
                            import onnxruntime  # noqa: F401
                            self.model = YOLO(onnx_candidate, task="detect")
                            self.loaded_model_name = onnx_candidate
                            self.load_error = None
                            logger.info("Loaded ONNX-accelerated YOLO model '%s' on CPU", onnx_candidate)
                            return True
                        except Exception as onnx_load_exc:
                            logger.warning("ONNX load failed (%s); falling back to PyTorch.", onnx_load_exc)

                self.model = YOLO(candidate)
                if not candidate.endswith(".onnx"):
                    self.model.to(self.device)
                self.loaded_model_name = candidate
                self.load_error = None
                logger.info("Loaded YOLO model '%s' on device '%s'", candidate, self.device)
                return True
            except Exception as exc:
                logger.warning("Failed to load model '%s': %s", candidate, exc)
                self.load_error = str(exc)
        return False

    def ensure_loaded(self) -> None:
        if self.model is None:
            ok = self.load_model()
            if not ok:
                raise RuntimeError(f"Unable to load any YOLO model: {self.load_error}")

    def update_params(
        self,
        confidence_threshold: Optional[float] = None,
        inference_resolution: Optional[int] = None,
        device: Optional[str] = None,
    ) -> None:
        if confidence_threshold is not None:
            self.confidence_threshold = max(0.05, min(0.95, float(confidence_threshold)))
        if inference_resolution is not None:
            self.inference_resolution = max(160, min(1280, int(inference_resolution)))
        if device is not None:
            new_dev = self.resolve_device(device)
            if new_dev != self.device:
                self.device = new_dev
                if self.model is not None and self.loaded_model_name and not self.loaded_model_name.endswith(".onnx"):
                    self.model.to(self.device)

    def detect_and_track(
        self,
        frame: np.ndarray,
        tracker_config: str = "bytetrack.yaml",
        persist: bool = True,
    ) -> List[Detection]:
        """Runs YOLO inference + ByteTrack multi-object tracking on a BGR frame."""
        if frame is None or frame.size == 0:
            return []
        self.ensure_loaded()

        results = self.model.track(
            frame,
            persist=persist,
            tracker=tracker_config,
            classes=self.class_ids,
            conf=self.confidence_threshold,
            iou=self.iou_threshold,
            agnostic_nms=True,
            imgsz=self.inference_resolution,
            device=self.device,
            verbose=False,
        )
        self._capture_speed(results)
        return self._parse_results(results)

    def detect_only(self, frame: np.ndarray) -> List[Detection]:
        """Runs detection without tracking."""
        if frame is None or frame.size == 0:
            return []
        self.ensure_loaded()
        results = self.model.predict(
            frame,
            classes=self.class_ids,
            conf=self.confidence_threshold,
            iou=self.iou_threshold,
            agnostic_nms=True,
            imgsz=self.inference_resolution,
            device=self.device,
            verbose=False,
        )
        self._capture_speed(results)
        return self._parse_results(results)

    def _capture_speed(self, results) -> None:
        if results and hasattr(results[0], "speed") and isinstance(results[0].speed, dict):
            sp = results[0].speed
            self.last_detection_ms = round(
                float(sp.get("preprocess", 0.0))
                + float(sp.get("inference", 0.0))
                + float(sp.get("postprocess", 0.0)),
                2,
            )

    def reset_tracker(self) -> None:
        """Clears Ultralytics internal ByteTrack state when switching videos."""
        if self.model is not None and hasattr(self.model, "predictor") and self.model.predictor is not None:
            if hasattr(self.model.predictor, "trackers"):
                self.model.predictor.trackers = []

    def _parse_results(self, results) -> List[Detection]:
        detections: List[Detection] = []
        if not results:
            return detections
        boxes = results[0].boxes
        if boxes is None or len(boxes) == 0:
            return detections

        xyxy_list = boxes.xyxy.cpu().tolist()
        cls_list = boxes.cls.cpu().tolist()
        conf_list = boxes.conf.cpu().tolist()
        id_list = boxes.id.cpu().tolist() if boxes.id is not None else [None] * len(xyxy_list)

        for xyxy, cls_id, conf, tid in zip(xyxy_list, cls_list, conf_list, id_list):
            cid = int(cls_id)
            cname = self.target_classes.get(cid)
            if cname is None:
                continue
            detections.append(
                Detection(
                    bbox=(float(xyxy[0]), float(xyxy[1]), float(xyxy[2]), float(xyxy[3])),
                    class_id=cid,
                    class_name=cname,
                    confidence=float(conf),
                    track_id=int(tid) if tid is not None else None,
                )
            )
        return detections
