"""Traffic density estimation, road occupancy ratio, queue length estimation, and congestion classification."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple

from .tracker import TrackedVehicle
from .vehicle_counter import CountingStats

Point = Tuple[float, float]


@dataclass
class ZoneCongestion:
    zone: str
    vehicle_count: int
    stationary_count: int
    estimated_queue_vehicles: int
    estimated_queue_length_m: float
    density_ratio: float
    occupancy_ratio: float
    avg_stationary_sec: float
    flow_per_min: float
    congestion_level: str
    estimated_wait_sec: float
    is_estimated: bool = True


@dataclass
class SystemCongestion:
    overall_density_ratio: float
    overall_level: str
    estimated_avg_wait_sec: float
    total_estimated_queue_vehicles: int
    zones: Dict[str, ZoneCongestion]
    frame_occupancy_ratio: float = 0.0
    unassigned_vehicles: int = 0
    is_estimated: bool = True
    estimation_basis: str = "image_space_uncalibrated"


def polygon_area(polygon: List[Point]) -> float:
    """Computes polygon area in pixels^2 via Shoelace formula."""
    if len(polygon) < 3:
        return 0.0
    area = 0.0
    n = len(polygon)
    for i in range(n):
        x1, y1 = polygon[i]
        x2, y2 = polygon[(i + 1) % n]
        area += x1 * y2 - x2 * y1
    return abs(area) * 0.5


def _bbox_clipped_area(bbox: tuple[float, float, float, float], polygon: Optional[List[Point]]) -> float:
    x1, y1, x2, y2 = bbox
    bx1, by1, bx2, by2 = min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2)
    if polygon and len(polygon) >= 3:
        pxs = [p[0] for p in polygon]
        pys = [p[1] for p in polygon]
        ix1 = max(bx1, min(pxs))
        iy1 = max(by1, min(pys))
        ix2 = min(bx2, max(pxs))
        iy2 = min(by2, max(pys))
        return max(0.0, ix2 - ix1) * max(0.0, iy2 - iy1)
    return max(0.0, bx2 - bx1) * max(0.0, by2 - by1)


def classify_congestion(density_ratio: float, moderate: float = 0.25, heavy: float = 0.55, severe: float = 0.80) -> str:
    if density_ratio >= severe:
        return "Severe"
    if density_ratio >= heavy:
        return "Heavy"
    if density_ratio >= moderate:
        return "Moderate"
    return "Free Flow"


class CongestionEstimator:
    """Computes uncalibrated image-space congestion from counts, road occupancy, queue, stationary duration, and flow."""

    def __init__(
        self,
        lane_capacity_vehicles: int = 8,
        moderate_threshold: float = 0.25,
        heavy_threshold: float = 0.55,
        severe_threshold: float = 0.80,
        assumed_vehicle_spacing_m: float = 6.0,
        jam_occupancy_ratio: float = 0.35,
    ) -> None:
        self.lane_capacity_vehicles = max(1, int(lane_capacity_vehicles))
        self.moderate_threshold = float(moderate_threshold)
        self.heavy_threshold = float(heavy_threshold)
        self.severe_threshold = float(severe_threshold)
        self.assumed_vehicle_spacing_m = float(assumed_vehicle_spacing_m)
        self.jam_occupancy_ratio = max(0.1, float(jam_occupancy_ratio))

    def update_thresholds(
        self,
        lane_capacity_vehicles: Optional[int] = None,
        moderate_threshold: Optional[float] = None,
        heavy_threshold: Optional[float] = None,
        severe_threshold: Optional[float] = None,
    ) -> None:
        if lane_capacity_vehicles is not None:
            self.lane_capacity_vehicles = max(1, int(lane_capacity_vehicles))
        if moderate_threshold is not None:
            self.moderate_threshold = max(0.05, min(0.9, float(moderate_threshold)))
        if heavy_threshold is not None:
            self.heavy_threshold = max(self.moderate_threshold + 0.05, min(0.95, float(heavy_threshold)))
        if severe_threshold is not None:
            self.severe_threshold = max(self.heavy_threshold + 0.05, min(1.0, float(severe_threshold)))

    def estimate(
        self,
        vehicles: List[TrackedVehicle],
        counting_stats: CountingStats,
        zone_names: List[str],
        zone_polygons: Optional[Dict[str, List[Point]]] = None,
        frame_area_px: Optional[float] = None,
    ) -> SystemCongestion:
        motor_vehicles = [v for v in vehicles if v.class_name != "bicycle"]
        zones_out: Dict[str, ZoneCongestion] = {}
        wait_times: List[float] = []
        total_queue = 0
        active_densities: List[float] = []

        for z in zone_names:
            z_vehicles = [v for v in motor_vehicles if v.zone == z]
            count = len(z_vehicles)
            stationary = sum(1 for v in z_vehicles if v.is_stationary)
            avg_stat_sec = (
                round(sum(v.stationary_duration_sec for v in z_vehicles) / count, 1)
                if count > 0
                else 0.0
            )

            slow = sum(1 for v in z_vehicles if not v.is_stationary and v.velocity_px_per_frame < 2.5)
            est_queue_veh = stationary + slow
            if count >= 3 and est_queue_veh == 0:
                est_queue_veh = max(1, count // 2)

            est_queue_m = round(est_queue_veh * self.assumed_vehicle_spacing_m, 1)

            poly = zone_polygons.get(z) if zone_polygons else None
            poly_area = polygon_area(poly) if poly else 0.0
            if poly_area > 0.0:
                veh_area = sum(_bbox_clipped_area(v.bbox, poly) for v in z_vehicles)
                occ_ratio = min(1.0, round(veh_area / poly_area, 3))
            else:
                occ_ratio = 0.0

            count_density = min(1.0, (count + 0.5 * stationary) / float(self.lane_capacity_vehicles))
            occ_density = min(1.0, occ_ratio / self.jam_occupancy_ratio) if poly_area > 0.0 else 0.0
            density = min(1.0, round(max(count_density, 0.7 * count_density + 0.3 * occ_density), 3))

            level = classify_congestion(
                density,
                self.moderate_threshold,
                self.heavy_threshold,
                self.severe_threshold,
            )
            flow = float(counting_stats.per_zone_flow_per_min.get(z, 0.0))
            flow_denom = max(1.0, flow) / 10.0 + 1.0
            est_wait = round(
                min(120.0, (est_queue_veh * 3.8) + (stationary * 4.5) + (avg_stat_sec * 0.4) + (count * 1.2 / flow_denom)),
                1,
            )

            zones_out[z] = ZoneCongestion(
                zone=z,
                vehicle_count=count,
                stationary_count=stationary,
                estimated_queue_vehicles=est_queue_veh,
                estimated_queue_length_m=est_queue_m,
                density_ratio=density,
                occupancy_ratio=occ_ratio,
                avg_stationary_sec=avg_stat_sec,
                flow_per_min=flow,
                congestion_level=level,
                estimated_wait_sec=est_wait,
                is_estimated=True,
            )
            if count > 0 or flow > 0.0:
                active_densities.append(density)
                wait_times.append(est_wait)
            total_queue += est_queue_veh

        if frame_area_px and frame_area_px > 0.0:
            total_bbox_area = sum(_bbox_clipped_area(v.bbox, None) for v in motor_vehicles)
            frame_occ = min(1.0, round(total_bbox_area / float(frame_area_px), 3))
        else:
            frame_occ = 0.0

        unassigned = [v for v in motor_vehicles if v.zone is None]
        if active_densities:
            max_d = max(active_densities)
            mean_d = sum(active_densities) / len(active_densities)
            overall_density = min(1.0, round(0.65 * max_d + 0.35 * mean_d, 3))
        else:
            overall_density = 0.0

        # If substantial traffic lies outside corner polygons (e.g., highway stream), blend image-wide density
        if unassigned:
            unassigned_stat = sum(1 for v in unassigned if v.is_stationary)
            unassigned_density = min(
                1.0,
                max(
                    (len(motor_vehicles) + 0.5 * unassigned_stat) / float(max(self.lane_capacity_vehicles * 2, 10)),
                    min(1.0, frame_occ / self.jam_occupancy_ratio),
                ),
            )
            overall_density = min(1.0, round(max(overall_density, unassigned_density), 3))
            if not wait_times:
                wait_times.append(round(min(90.0, len(unassigned) * 1.4 + unassigned_stat * 4.5), 1))
                total_queue = max(total_queue, sum(1 for v in unassigned if v.is_stationary or v.velocity_px_per_frame < 2.5))

        overall_level = classify_congestion(
            overall_density,
            self.moderate_threshold,
            self.heavy_threshold,
            self.severe_threshold,
        )
        avg_wait = round(sum(wait_times) / max(1, len(wait_times)), 1) if wait_times else 0.0

        return SystemCongestion(
            overall_density_ratio=overall_density,
            overall_level=overall_level,
            estimated_avg_wait_sec=avg_wait,
            total_estimated_queue_vehicles=total_queue,
            zones=zones_out,
            frame_occupancy_ratio=frame_occ,
            unassigned_vehicles=len(unassigned),
            is_estimated=True,
            estimation_basis="image_space_uncalibrated",
        )
