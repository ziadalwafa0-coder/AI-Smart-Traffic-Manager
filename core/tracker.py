"""Multi-object tracking state, trajectory history, direction, and stationary duration tracking."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Deque, Dict, List, Optional
import math

from .detector import Detection


@dataclass
class TrackedVehicle:
    track_id: int
    class_name: str
    confidence: float
    bbox: tuple[float, float, float, float]
    center: tuple[float, float]
    prev_center: Optional[tuple[float, float]]
    direction_label: str
    velocity_px_per_frame: float
    is_stationary: bool
    frames_seen: int
    last_seen_frame: int
    stationary_duration_sec: float = 0.0
    zone: Optional[str] = None
    trajectory: List[tuple[float, float]] = field(default_factory=list)


def vector_to_cardinal(dx: float, dy: float, min_dist: float = 6.0) -> str:
    """Converts displacement (dx, dy) in image coordinates to a readable direction label."""
    mag = math.hypot(dx, dy)
    if mag < min_dist:
        return "Stationary"
    angle = math.degrees(math.atan2(-dy, dx))  # +y is down in image space, invert for North up
    angle = (angle + 360.0) % 360.0
    dirs = ["East", "NE", "North", "NW", "West", "SW", "South", "SE"]
    idx = int((angle + 22.5) // 45.0) % 8
    return dirs[idx]


class VehicleTracker:
    """Maintains per-ID trajectories, stationary durations, and spatial re-association across brief track gaps."""

    def __init__(
        self,
        history_length: int = 30,
        stationary_displacement_px: float = 8.0,
        stationary_window_frames: int = 12,
        track_loss_grace_frames: int = 30,
    ) -> None:
        self.history_length = max(3, int(history_length))
        self.stationary_displacement_px = float(stationary_displacement_px)
        self.stationary_window_frames = max(2, int(stationary_window_frames))
        self.track_loss_grace_frames = max(5, int(track_loss_grace_frames))

        self._trajectories: Dict[int, Deque[tuple[float, float]]] = {}
        self._frames_seen: Dict[int, int] = {}
        self._last_seen_frame: Dict[int, int] = {}
        self._last_class: Dict[int, str] = {}
        self._last_bbox: Dict[int, tuple[float, float, float, float]] = {}
        self._stationary_sec: Dict[int, float] = {}
        self._id_aliases: Dict[int, int] = {}
        self._ever_seen_raw_ids: set[int] = set()
        self._next_fallback_id: int = 100000

    def reset(self) -> None:
        self._trajectories.clear()
        self._frames_seen.clear()
        self._last_seen_frame.clear()
        self._last_class.clear()
        self._last_bbox.clear()
        self._stationary_sec.clear()
        self._id_aliases.clear()
        self._ever_seen_raw_ids.clear()
        self._next_fallback_id = 100000

    @staticmethod
    def _class_compatible(c1: Optional[str], c2: str) -> bool:
        if not c1 or c1 == c2:
            return True
        if c1 == "bicycle" or c2 == "bicycle":
            return False
        motor = {"car", "truck", "bus", "motorcycle"}
        return (c1 in motor) and (c2 in motor)

    def _match_recent_track(
        self,
        center: tuple[float, float],
        bbox: tuple[float, float, float, float],
        class_name: str,
        frame_idx: int,
        used_ids: set[int],
        max_gap: int = 8,
    ) -> Optional[int]:
        """Spatially matches detections (None ID or newly churned ByteTrack ID) to a recently lost track."""
        best_id: Optional[int] = None
        bw = max(12.0, abs(bbox[2] - bbox[0]))
        bh = max(12.0, abs(bbox[3] - bbox[1]))
        diag = math.hypot(bw, bh)
        best_dist = max(75.0, min(140.0, diag * 0.85))

        for tid, traj in self._trajectories.items():
            if tid in used_ids or not traj:
                continue
            gap = frame_idx - self._last_seen_frame.get(tid, -9999)
            if gap <= 0 or gap > min(max_gap, self.track_loss_grace_frames):
                continue
            if not self._class_compatible(self._last_class.get(tid), class_name):
                continue

            prev_bbox = self._last_bbox.get(tid)
            if prev_bbox is not None:
                pw = max(12.0, abs(prev_bbox[2] - prev_bbox[0]))
                ph = max(12.0, abs(prev_bbox[3] - prev_bbox[1]))
                if max(bw / pw, pw / bw) > 1.85 or max(bh / ph, ph / bh) > 1.85:
                    continue

            # Velocity-extrapolated center helps bridge fast-moving vehicles across 1-3 dropped frames
            pred_x, pred_y = traj[-1]
            if len(traj) >= 2:
                k = min(4, len(traj) - 1)
                vx = (traj[-1][0] - traj[-1 - k][0]) / float(k)
                vy = (traj[-1][1] - traj[-1 - k][1]) / float(k)
                pred_x += vx * min(gap, 3)
                pred_y += vy * min(gap, 3)

            dist_raw = math.hypot(center[0] - traj[-1][0], center[1] - traj[-1][1])
            dist_pred = math.hypot(center[0] - pred_x, center[1] - pred_y)
            dist = min(dist_raw, dist_pred)
            if dist <= best_dist:
                best_dist = dist
                best_id = tid
        return best_id

    def update(
        self,
        detections: List[Detection],
        frame_idx: int,
        dt_sec: float = 1.0 / 15.0,
    ) -> List[TrackedVehicle]:
        """Updates track histories from ByteTrack detections and computes kinematics."""
        tracked: List[TrackedVehicle] = []
        dt = max(0.0, float(dt_sec))

        resolved_raw: List[int] = []
        for det in detections:
            if det.track_id is not None:
                resolved_raw.append(self._id_aliases.get(det.track_id, det.track_id))
        used_ids: set[int] = set(resolved_raw)

        for det in detections:
            raw_tid = det.track_id
            cx, cy = det.center
            if raw_tid is None:
                matched = self._match_recent_track((cx, cy), det.bbox, det.class_name, frame_idx, used_ids)
                if matched is not None:
                    tid = matched
                else:
                    tid = self._next_fallback_id
                    self._next_fallback_id += 1
            else:
                tid = self._id_aliases.get(raw_tid, raw_tid)
                if raw_tid not in self._ever_seen_raw_ids and tid not in self._trajectories:
                    matched = self._match_recent_track((cx, cy), det.bbox, det.class_name, frame_idx, used_ids, max_gap=6)
                    if matched is not None:
                        self._id_aliases[raw_tid] = matched
                        tid = matched
                self._ever_seen_raw_ids.add(raw_tid)
            used_ids.add(tid)

            if tid not in self._trajectories:
                self._trajectories[tid] = deque(maxlen=self.history_length)
                self._frames_seen[tid] = 0
                self._stationary_sec[tid] = 0.0

            traj = self._trajectories[tid]
            prev_center = traj[-1] if len(traj) > 0 else None
            traj.append((cx, cy))
            self._frames_seen[tid] += 1
            self._last_seen_frame[tid] = frame_idx
            self._last_class[tid] = det.class_name
            self._last_bbox[tid] = det.bbox

            direction_label = "Acquiring"
            velocity = 0.0
            is_stationary = False

            if len(traj) >= 3:
                lookback = min(len(traj) - 1, self.stationary_window_frames)
                ref_x, ref_y = traj[-1 - lookback]
                dx = cx - ref_x
                dy = cy - ref_y
                total_disp = math.hypot(dx, dy)
                velocity = total_disp / float(lookback)
                is_stationary = (
                    len(traj) >= min(6, self.stationary_window_frames)
                    and total_disp < self.stationary_displacement_px
                )
                direction_label = "Stationary" if is_stationary else vector_to_cardinal(dx, dy, min_dist=5.0)
            elif prev_center is not None:
                dx = cx - prev_center[0]
                dy = cy - prev_center[1]
                velocity = math.hypot(dx, dy)

            if is_stationary:
                self._stationary_sec[tid] = round(self._stationary_sec.get(tid, 0.0) + dt, 2)
            elif velocity > 2.5:
                self._stationary_sec[tid] = 0.0

            tracked.append(
                TrackedVehicle(
                    track_id=tid,
                    class_name=det.class_name,
                    confidence=det.confidence,
                    bbox=det.bbox,
                    center=(cx, cy),
                    prev_center=prev_center,
                    direction_label=direction_label,
                    velocity_px_per_frame=round(velocity, 2),
                    is_stationary=is_stationary,
                    frames_seen=self._frames_seen[tid],
                    last_seen_frame=frame_idx,
                    stationary_duration_sec=self._stationary_sec.get(tid, 0.0),
                    trajectory=list(traj),
                )
            )

        stale_ids = [
            tid
            for tid, last_f in self._last_seen_frame.items()
            if (frame_idx - last_f) > (self.track_loss_grace_frames * 4)
        ]
        for tid in stale_ids:
            self._trajectories.pop(tid, None)
            self._frames_seen.pop(tid, None)
            self._last_seen_frame.pop(tid, None)
            self._last_class.pop(tid, None)
            self._last_bbox.pop(tid, None)
            self._stationary_sec.pop(tid, None)

        return tracked
