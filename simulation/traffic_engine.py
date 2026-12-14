"""Simulation engine coupling IntersectionSim with TrafficSignalController."""

from __future__ import annotations

from typing import Any, Dict, List, Optional

from core.signal_controller import ApproachDemand, ControlMode, TrafficSignalController
from .intersection import APPROACHES, IntersectionSim, SCENARIO_PRESETS


class TrafficSimulationEngine:
    """Drives the interactive 4-way intersection simulation with Fixed-Time or AI Adaptive control."""

    def __init__(
        self,
        seed: int = 42,
        mode: ControlMode = ControlMode.ADAPTIVE,
        scenario: str = "moderate",
        arrival_rates_per_min: Optional[Dict[str, float]] = None,
    ) -> None:
        rates = arrival_rates_per_min or SCENARIO_PRESETS.get(scenario, SCENARIO_PRESETS["moderate"])
        self.sim = IntersectionSim(seed=seed, arrival_rates_per_min=rates)
        self.controller = TrafficSignalController(mode=mode)
        self.history: List[Dict[str, Any]] = []

    def reset(self, seed: Optional[int] = None, scenario: Optional[str] = None) -> None:
        if scenario and scenario in SCENARIO_PRESETS:
            self.sim.set_arrival_rates(SCENARIO_PRESETS[scenario])
        self.sim.reset(seed=seed)
        self.controller.reset()
        self.history.clear()

    def step(
        self,
        dt_sec: float = 0.5,
        pre_generated_arrivals: Optional[Dict[str, List[str]]] = None,
    ) -> Dict[str, Any]:
        demands: Dict[str, ApproachDemand] = {}
        for a in APPROACHES:
            demands[a] = ApproachDemand(
                vehicle_count=self.sim.approach_vehicle_count(a),
                queue_length=self.sim.queue_count(a),
                arrival_rate_per_min=self.sim.arrival_rates_per_min.get(a, 0.0),
                avg_waiting_sec=self.sim.approach_avg_wait(a),
            )

        sig = self.controller.step(dt_sec, demands)
        self.sim.step(dt_sec, sig.approach_lights, pre_generated_arrivals=pre_generated_arrivals)

        if not self.history or (self.sim.sim_time_sec - self.history[-1]["sim_time_sec"]) >= 1.0:
            self.history.append(
                {
                    "sim_time_sec": round(self.sim.sim_time_sec, 1),
                    "total_served": self.sim.total_served,
                    "queues": {a: self.sim.queue_count(a) for a in APPROACHES},
                    "counts": {a: self.sim.approach_vehicle_count(a) for a in APPROACHES},
                    "active_approach": sig.active_approach,
                    "phase_state": sig.phase_state.value,
                }
            )
            if len(self.history) > 360:
                self.history = self.history[-360:]

        return self.get_state()

    def get_state(self) -> Dict[str, Any]:
        sig = self.controller.snapshot()
        all_waits = list(self.sim.served_wait_times)
        for a in APPROACHES:
            for v in self.sim.vehicles[a]:
                if v.position < self.sim.STOP_BAR_POS and v.waiting_time_sec > 0:
                    all_waits.append(v.waiting_time_sec)

        avg_wait = round(sum(all_waits) / len(all_waits), 2) if all_waits else 0.0
        max_wait = round(max(all_waits), 2) if all_waits else 0.0

        return {
            "data_source": "SIMULATION",
            "seed": self.sim.seed,
            "sim_time_sec": round(self.sim.sim_time_sec, 1),
            "total_spawned": self.sim.total_spawned,
            "total_served": self.sim.total_served,
            "avg_wait_sec": avg_wait,
            "max_wait_sec": max_wait,
            "arrival_rates": dict(self.sim.arrival_rates_per_min),
            "approaches": {
                a: {
                    "light": sig.approach_lights[a],
                    "vehicle_count": self.sim.approach_vehicle_count(a),
                    "queue_length": self.sim.queue_count(a),
                    "avg_wait_sec": self.sim.approach_avg_wait(a),
                    "demand_score": sig.demand_scores.get(a, 0.0),
                    "time_since_served_sec": sig.time_since_served_sec.get(a, 0.0),
                    "vehicles": [
                        {
                            "id": v.id,
                            "class": v.vehicle_class,
                            "position": round(v.position, 1),
                            "is_waiting": v.is_waiting,
                            "waiting_time_sec": round(v.waiting_time_sec, 1),
                        }
                        for v in self.sim.vehicles[a]
                    ],
                }
                for a in APPROACHES
            },
            "signal": {
                "mode": sig.mode.value,
                "active_approach": sig.active_approach,
                "phase_state": sig.phase_state.value,
                "next_approach": sig.next_approach,
                "remaining_in_state_sec": sig.remaining_in_state_sec,
                "decision_reason": sig.decision_reason,
                "cycle_count": sig.cycle_count,
            },
            "history": self.history[-120:],
        }
