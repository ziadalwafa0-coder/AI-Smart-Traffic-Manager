"""Polygon ROI assignment, line-crossing vehicle counting, and duplicate prevention."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from typing import Deque, Dict, List, Optional, Set, Tuple
import json
from pathlib import Path

from .tracker import TrackedVehicle

Point = Tuple[float, float]


NON_MOTORIZED_CLASSES: Set[str] = {"bicycle"}


@dataclass
class ZoneConfig:
    name: str
    polygon: List[Point]
    counting_line: Tuple[Point, Point]
    entry_direction: Tuple[float, float] = (0.0, 1.0)
    color: str = "#38BDF8"


@dataclass
class CountingStats:
    total_unique_vehicles: int
    current_in_view: int
    total_crossed: int
    unassigned_in_view: int
    per_zone_current: Dict[str, int]
    per_zone_unique_seen: Dict[str, int]
    per_zone_entries: Dict[str, int]
    per_zone_exits: Dict[str, int]
    per_zone_crossings: Dict[str, int]
    per_zone_flow_per_min: Dict[str, float]
    overall_flow_per_min: float
    class_distribution: Dict[str, int]
    non_motorized_in_view: int = 0
    non_motorized_unique: int = 0
    flow_window_sec: float = 60.0
    crossings_in_window: int = 0


def point_in_polygon(point: Point, polygon: List[Point]) -> bool:
    """Ray-casting point-in-polygon check (works identically with or without OpenCV)."""
    if len(polygon) < 3:
        return False
    x, y = point
    inside = False
    n = len(polygon)
    j = n - 1
    for i in range(n):
        xi, yi = polygon[i]
        xj, yj = polygon[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / ((yj - yi) if (yj - yi) != 0 else 1e-9) + xi):
            inside = not inside
        j = i
    return inside


def bbox_polygon_overlap_ratio(bbox: tuple[float, float, float, float], polygon: List[Point]) -> float:
    """Estimates fraction of bbox area inside polygon using a 3x3 interior sample grid."""
    if len(polygon) < 3:
        return 0.0
    x1, y1, x2, y2 = bbox
    if x2 <= x1 or y2 <= y1:
        return 0.0
    xs = (x1 + 0.2 * (x2 - x1), (x1 + x2) * 0.5, x1 + 0.8 * (x2 - x1))
    ys = (y1 + 0.2 * (y2 - y1), (y1 + y2) * 0.5, y1 + 0.8 * (y2 - y1))
    hits = 0
    for px in xs:
        for py in ys:
            if point_in_polygon((px, py), polygon):
                hits += 1
    return hits / 9.0


def _ccw(a: Point, b: Point, c: Point) -> float:
    return (c[1] - a[1]) * (b[0] - a[0]) - (b[1] - a[1]) * (c[0] - a[0])


def segments_intersect(p1: Point, p2: Point, q1: Point, q2: Point) -> bool:
    """Returns True if line segment p1-p2 properly intersects counting line segment q1-q2."""
    if (
        max(p1[0], p2[0]) < min(q1[0], q2[0])
        or max(q1[0], q2[0]) < min(p1[0], p2[0])
        or max(p1[1], p2[1]) < min(q1[1], q2[1])
        or max(q1[1], q2[1]) < min(p1[1], p2[1])
    ):
        return False
    d1 = _ccw(p1, q1, q2)
    d2 = _ccw(p2, q1, q2)
    d3 = _ccw(p1, p2, q1)
    d4 = _ccw(p1, p2, q2)
    return (d1 * d2 <= 0.0) and (d3 * d4 <= 0.0) and not (d1 == 0 and d2 == 0 and d3 == 0 and d4 == 0)


class VehicleCounter:
    """Assigns tracked vehicles to configurable approach polygons and counts valid line crossings."""

    def __init__(self, zones: Dict[str, ZoneConfig], track_loss_grace_sec: float = 3.0) -> None:
        self.zones = zones
        self.track_loss_grace_sec = float(track_loss_grace_sec)
        self.reset()

    @classmethod
    def from_json(cls, path: str | Path) -> "VehicleCounter":
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        zones: Dict[str, ZoneConfig] = {}
        for name, cfg in data.get("approaches", {}).items():
            poly = [(float(p[0]), float(p[1])) for p in cfg["polygon"]]
            line_raw = cfg["counting_line"]
            line = ((float(line_raw[0][0]), float(line_raw[0][1])), (float(line_raw[1][0]), float(line_raw[1][1])))
            edir_raw = cfg.get("entry_direction", [0, 1])
            edir = (float(edir_raw[0]), float(edir_raw[1]))
            zones[name] = ZoneConfig(
                name=name,
                polygon=poly,
                counting_line=line,
                entry_direction=edir,
                color=cfg.get("color", "#38BDF8"),
            )
        return cls(zones)

    def update_zones(self, zones: Dict[str, ZoneConfig]) -> None:
        self.zones = zones
        for name in zones:
            self._zone_seen_ids.setdefault(name, set())
            self._zone_entries.setdefault(name, 0)
            self._zone_exits.setdefault(name, 0)
            self._zone_crossing_ids.setdefault(name, set())
            self._zone_crossing_times.setdefault(name, deque())

    def reset(self) -> None:
        self._unique_ids: Dict[int, str] = {}
        self._non_motorized_ids: Dict[int, str] = {}
        self._zone_seen_ids: Dict[str, Set[int]] = {z: set() for z in self.zones}
        self._zone_entries: Dict[str, int] = {z: 0 for z in self.zones}
        self._zone_exits: Dict[str, int] = {z: 0 for z in self.zones}
        self._zone_crossing_ids: Dict[str, Set[int]] = {z: set() for z in self.zones}
        self._zone_crossing_times: Dict[str, Deque[float]] = {z: deque() for z in self.zones}
        self._overall_crossed_ids: Set[int] = set()
        self._overall_crossing_times: Deque[float] = deque()
        self._last_crossing_ts: Dict[tuple[str, int], float] = {}
        self._last_known_pos: Dict[int, tuple[Point, float]] = {}

    def _assign_zone(self, v: TrackedVehicle) -> Optional[str]:
        """Assigns zone via center -> road-contact bottom-center -> >=30% bbox overlap fallback."""
        for zname, zcfg in self.zones.items():
            if point_in_polygon(v.center, zcfg.polygon):
                return zname

        x1, y1, x2, y2 = v.bbox
        road_contact = ((x1 + x2) * 0.5, y2 - 0.15 * max(0.0, y2 - y1))
        for zname, zcfg in self.zones.items():
            if point_in_polygon(road_contact, zcfg.polygon):
                return zname

        best_zone: Optional[str] = None
        best_overlap = 0.0
        for zname, zcfg in self.zones.items():
            overlap = bbox_polygon_overlap_ratio(v.bbox, zcfg.polygon)
            if overlap >= 0.30 and overlap > best_overlap:
                best_overlap = overlap
                best_zone = zname
        return best_zone

    def process_frame(self, vehicles: List[TrackedVehicle], timestamp_sec: float) -> CountingStats:
        """Assigns zones, checks motor-vehicle line crossings with duplicate-prevention, and computes stats."""
        per_zone_current: Dict[str, int] = {z: 0 for z in self.zones}
        unassigned_in_view = 0
        motor_in_view = 0
        non_motorized_in_view = 0

        for v in vehicles:
            is_non_motorized = v.class_name in NON_MOTORIZED_CLASSES
            # Require >= 2 tracked frames to ignore 1-frame detection flicker
            is_confirmed = v.frames_seen >= 2

            assigned_zone = self._assign_zone(v)
            if is_non_motorized:
                v.zone = None
                non_motorized_in_view += 1
                if is_confirmed:
                    self._non_motorized_ids[v.track_id] = v.class_name
                continue

            motor_in_view += 1
            v.zone = assigned_zone
            if is_confirmed:
                self._unique_ids[v.track_id] = v.class_name

            if assigned_zone is not None:
                per_zone_current[assigned_zone] += 1
                if is_confirmed:
                    self._zone_seen_ids[assigned_zone].add(v.track_id)
            else:
                unassigned_in_view += 1

            prev_pt = v.prev_center
            if prev_pt is None and v.track_id in self._last_known_pos:
                last_pt, last_t = self._last_known_pos[v.track_id]
                if (timestamp_sec - last_t) <= self.track_loss_grace_sec:
                    prev_pt = last_pt
            self._last_known_pos[v.track_id] = (v.center, timestamp_sec)

            if not is_confirmed or prev_pt is None or prev_pt == v.center:
                continue

            for zname, zcfg in self.zones.items():
                l1, l2 = zcfg.counting_line
                if segments_intersect(prev_pt, v.center, l1, l2):
                    if v.track_id in self._zone_crossing_ids[zname]:
                        continue
                    last_cross = self._last_crossing_ts.get((zname, v.track_id))
                    if last_cross is not None and (timestamp_sec - last_cross) < self.track_loss_grace_sec:
                        continue

                    mvx = v.center[0] - prev_pt[0]
                    mvy = v.center[1] - prev_pt[1]
                    dot = mvx * zcfg.entry_direction[0] + mvy * zcfg.entry_direction[1]
                    if dot >= 0:
                        self._zone_entries[zname] += 1
                    else:
                        self._zone_exits[zname] += 1

                    self._zone_crossing_ids[zname].add(v.track_id)
                    self._last_crossing_ts[(zname, v.track_id)] = timestamp_sec
                    self._zone_crossing_times[zname].append(timestamp_sec)
                    # Prevent cross-zone double-counting in total_crossed and overall_flow_per_min
                    if v.track_id not in self._overall_crossed_ids:
                        self._overall_crossed_ids.add(v.track_id)
                        self._overall_crossing_times.append(timestamp_sec)

        cutoff = timestamp_sec - 60.0
        while self._overall_crossing_times and self._overall_crossing_times[0] < cutoff:
            self._overall_crossing_times.popleft()

        window_duration = min(60.0, max(5.0, timestamp_sec)) if timestamp_sec > 0 else 60.0
        scale = 60.0 / window_duration

        per_zone_flow: Dict[str, float] = {}
        for zname, q in self._zone_crossing_times.items():
            while q and q[0] < cutoff:
                q.popleft()
            per_zone_flow[zname] = round(len(q) * scale, 1)

        class_dist: Dict[str, int] = {
            "car": 0,
            "truck": 0,
            "bus": 0,
            "motorcycle": 0,
            "bicycle": len(self._non_motorized_ids),
        }
        for cname in self._unique_ids.values():
            class_dist[cname] = class_dist.get(cname, 0) + 1

        per_zone_crossings = {z: len(ids) for z, ids in self._zone_crossing_ids.items()}

        return CountingStats(
            total_unique_vehicles=len(self._unique_ids),
            current_in_view=motor_in_view,
            total_crossed=len(self._overall_crossed_ids),
            unassigned_in_view=unassigned_in_view,
            per_zone_current=per_zone_current,
            per_zone_unique_seen={z: len(ids) for z, ids in self._zone_seen_ids.items()},
            per_zone_entries=dict(self._zone_entries),
            per_zone_exits=dict(self._zone_exits),
            per_zone_crossings=per_zone_crossings,
            per_zone_flow_per_min=per_zone_flow,
            overall_flow_per_min=round(len(self._overall_crossing_times) * scale, 1),
            class_distribution=class_dist,
            non_motorized_in_view=non_motorized_in_view,
            non_motorized_unique=len(self._non_motorized_ids),
            flow_window_sec=round(window_duration, 1),
            crossings_in_window=len(self._overall_crossing_times),
        )
