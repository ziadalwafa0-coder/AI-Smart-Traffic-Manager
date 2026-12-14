"""4-way intersection state model with vehicles, queues, signal lights, and reproducible RNG."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List, Optional
import random


APPROACHES: List[str] = ["North", "East", "South", "West"]

SCENARIO_PRESETS: Dict[str, Dict[str, float]] = {
    "light": {"North": 4.0, "East": 4.0, "South": 4.0, "West": 4.0},
    "moderate": {"North": 10.0, "East": 9.0, "South": 10.0, "West": 8.0},
    "heavy": {"North": 18.0, "East": 16.0, "South": 17.0, "West": 16.0},
    "asymmetric": {"North": 24.0, "East": 5.0, "South": 20.0, "West": 4.0},
}


@dataclass
class SimVehicle:
    id: int
    approach: str
    vehicle_class: str
    spawn_time_sec: float
    position: float  # 0.0 (entry) -> 100.0 (stop bar) -> 180.0 (exit)
    speed: float
    waiting_time_sec: float = 0.0
    is_waiting: bool = False
    served: bool = False
    served_time_sec: Optional[float] = None


class IntersectionSim:
    """Models vehicle arrivals, stop-bar queuing, discharge dynamics, and wait-time accounting."""

    STOP_BAR_POS = 100.0
    EXIT_POS = 180.0
    VEHICLE_GAP = 10.5

    def __init__(self, seed: int = 42, arrival_rates_per_min: Optional[Dict[str, float]] = None) -> None:
        self.seed = int(seed)
        self.rng = random.Random(self.seed)
        self.arrival_rates_per_min: Dict[str, float] = dict(
            arrival_rates_per_min or SCENARIO_PRESETS["moderate"]
        )
        self.reset(seed=self.seed)

    def reset(self, seed: Optional[int] = None) -> None:
        if seed is not None:
            self.seed = int(seed)
        self.rng = random.Random(self.seed)
        self.sim_time_sec: float = 0.0
        self.next_vehicle_id: int = 1
        self.vehicles: Dict[str, List[SimVehicle]] = {a: [] for a in APPROACHES}
        self.served_wait_times: List[float] = []
        self.total_spawned: int = 0
        self.total_served: int = 0
        self.queue_history: Dict[str, List[int]] = {a: [] for a in APPROACHES}
        self._class_choices = ["car", "car", "car", "car", "truck", "bus", "motorcycle"]

    def set_arrival_rates(self, rates: Dict[str, float]) -> None:
        for a in APPROACHES:
            if a in rates:
                self.arrival_rates_per_min[a] = max(0.0, min(60.0, float(rates[a])))

    def _spawn_vehicle(self, approach: str, vclass: str) -> None:
        lane = self.vehicles[approach]
        spawn_pos = 0.0
        if lane:
            tail_pos = min(v.position for v in lane)
            if tail_pos < self.VEHICLE_GAP:
                spawn_pos = tail_pos - self.VEHICLE_GAP
        self.total_spawned += 1
        lane.append(
            SimVehicle(
                id=self.next_vehicle_id,
                approach=approach,
                vehicle_class=vclass,
                spawn_time_sec=self.sim_time_sec,
                position=spawn_pos,
                speed=26.0 if vclass in ("car", "motorcycle") else 20.0,
            )
        )
        self.next_vehicle_id += 1

    def step(
        self,
        dt_sec: float,
        approach_lights: Dict[str, str],
        pre_generated_arrivals: Optional[Dict[str, List[str]]] = None,
    ) -> None:
        self.sim_time_sec += dt_sec

        # 1. Spawn arrivals (either deterministic pre-generated list for fair benchmarking, or Poisson RNG)
        for a in APPROACHES:
            if pre_generated_arrivals is not None:
                for vclass in pre_generated_arrivals.get(a, []):
                    self._spawn_vehicle(a, vclass)
            else:
                rate_per_sec = self.arrival_rates_per_min.get(a, 0.0) / 60.0
                if self.rng.random() < (rate_per_sec * dt_sec):
                    self._spawn_vehicle(a, self.rng.choice(self._class_choices))

        # 2. Update kinematics and queueing per approach
        for a in APPROACHES:
            light = approach_lights.get(a, "RED")
            lane = self.vehicles[a]
            lane.sort(key=lambda v: -v.position)  # Lead vehicle first

            lead_pos = 9999.0
            surviving: List[SimVehicle] = []

            for v in lane:
                was_past_stop = v.position >= self.STOP_BAR_POS
                can_cross = (light == "GREEN") or (was_past_stop)

                max_allowed_pos = lead_pos - self.VEHICLE_GAP
                if not can_cross:
                    max_allowed_pos = min(max_allowed_pos, self.STOP_BAR_POS - 1.5)

                desired_pos = v.position + v.speed * dt_sec
                new_pos = min(desired_pos, max_allowed_pos)

                moved = new_pos - v.position
                v.position = max(v.position, new_pos)

                if not was_past_stop and v.position < self.STOP_BAR_POS and moved < (0.8 * dt_sec):
                    v.is_waiting = True
                    v.waiting_time_sec += dt_sec
                else:
                    v.is_waiting = False

                if not v.served and v.position >= self.STOP_BAR_POS:
                    v.served = True
                    v.served_time_sec = self.sim_time_sec
                    self.total_served += 1
                    self.served_wait_times.append(v.waiting_time_sec)

                lead_pos = v.position
                if v.position < self.EXIT_POS:
                    surviving.append(v)

            self.vehicles[a] = surviving

        # Record queue sample
        for a in APPROACHES:
            self.queue_history[a].append(self.queue_count(a))

    def queue_count(self, approach: str) -> int:
        return sum(1 for v in self.vehicles[approach] if v.position < self.STOP_BAR_POS and v.is_waiting)

    def approach_vehicle_count(self, approach: str) -> int:
        return sum(1 for v in self.vehicles[approach] if v.position < self.STOP_BAR_POS)

    def approach_avg_wait(self, approach: str) -> float:
        waits = [v.waiting_time_sec for v in self.vehicles[approach] if v.position < self.STOP_BAR_POS]
        return round(sum(waits) / len(waits), 2) if waits else 0.0
