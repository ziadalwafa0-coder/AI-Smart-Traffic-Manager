"""Controlled A/B benchmark comparing Fixed-Time vs AI Adaptive signal control."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional
import random

import pandas as pd

from core.signal_controller import ControlMode
from .intersection import APPROACHES, SCENARIO_PRESETS
from .traffic_engine import TrafficSimulationEngine


@dataclass
class ModeMetrics:
    mode: str
    avg_wait_sec: float
    max_wait_sec: float
    total_served: int
    total_spawned: int
    avg_queue_length: float
    max_queue_length: int
    throughput_veh_per_min: float
    simulation_duration_sec: float


@dataclass
class BenchmarkComparison:
    scenario: str
    seed: int
    duration_sec: float
    arrival_rates: Dict[str, float]
    fixed: ModeMetrics
    adaptive: ModeMetrics
    improvements_pct: Dict[str, float]
    timeline: List[Dict[str, Any]]


def _generate_arrival_schedule(
    seed: int,
    duration_sec: float,
    dt_sec: float,
    arrival_rates_per_min: Dict[str, float],
) -> List[Dict[str, List[str]]]:
    """Generates an identical arrival schedule so Fixed-Time and Adaptive face the exact same traffic."""
    rng = random.Random(seed)
    class_choices = ["car", "car", "car", "car", "truck", "bus", "motorcycle"]
    steps = max(1, int(round(duration_sec / dt_sec)))
    schedule: List[Dict[str, List[str]]] = []
    for _ in range(steps):
        step_arrivals: Dict[str, List[str]] = {a: [] for a in APPROACHES}
        for a in APPROACHES:
            prob = (arrival_rates_per_min.get(a, 0.0) / 60.0) * dt_sec
            if rng.random() < prob:
                step_arrivals[a].append(rng.choice(class_choices))
        schedule.append(step_arrivals)
    return schedule


def _evaluate_mode(
    mode: ControlMode,
    seed: int,
    duration_sec: float,
    dt_sec: float,
    arrival_rates: Dict[str, float],
    schedule: List[Dict[str, List[str]]],
    fixed_green_sec: float = 25.0,
) -> tuple[ModeMetrics, List[Dict[str, Any]]]:
    engine = TrafficSimulationEngine(seed=seed, mode=mode, arrival_rates_per_min=arrival_rates)
    engine.controller.update_timing_params(fixed_green_sec=fixed_green_sec)

    timeline: List[Dict[str, Any]] = []
    all_step_queues: List[int] = []

    for idx, step_arrivals in enumerate(schedule):
        engine.step(dt_sec=dt_sec, pre_generated_arrivals=step_arrivals)
        total_q = sum(engine.sim.queue_count(a) for a in APPROACHES)
        all_step_queues.append(total_q)

        if idx % int(round(5.0 / dt_sec)) == 0 or idx == len(schedule) - 1:
            waits = list(engine.sim.served_wait_times)
            for a in APPROACHES:
                for v in engine.sim.vehicles[a]:
                    if v.position < engine.sim.STOP_BAR_POS and v.waiting_time_sec > 0:
                        waits.append(v.waiting_time_sec)
            timeline.append(
                {
                    "time_sec": round(engine.sim.sim_time_sec, 1),
                    "queue_total": total_q,
                    "avg_wait_sec": round(sum(waits) / len(waits), 2) if waits else 0.0,
                    "total_served": engine.sim.total_served,
                }
            )

    # Include unserved queued vehicles' accumulated wait times for fair accounting
    final_waits = list(engine.sim.served_wait_times)
    for a in APPROACHES:
        for v in engine.sim.vehicles[a]:
            if v.position < engine.sim.STOP_BAR_POS and v.waiting_time_sec > 0:
                final_waits.append(v.waiting_time_sec)

    avg_wait = round(sum(final_waits) / len(final_waits), 2) if final_waits else 0.0
    max_wait = round(max(final_waits), 2) if final_waits else 0.0
    avg_q = round(sum(all_step_queues) / max(1, len(all_step_queues)), 2)
    max_q = max(all_step_queues) if all_step_queues else 0
    throughput = round((engine.sim.total_served / max(1.0, duration_sec)) * 60.0, 2)

    metrics = ModeMetrics(
        mode=mode.value,
        avg_wait_sec=avg_wait,
        max_wait_sec=max_wait,
        total_served=engine.sim.total_served,
        total_spawned=engine.sim.total_spawned,
        avg_queue_length=avg_q,
        max_queue_length=max_q,
        throughput_veh_per_min=throughput,
        simulation_duration_sec=round(duration_sec, 1),
    )
    return metrics, timeline


def _pct_reduction(baseline: float, adaptive: float) -> float:
    if baseline <= 0:
        return 0.0
    return round(((baseline - adaptive) / baseline) * 100.0, 2)


def _pct_increase(baseline: float, adaptive: float) -> float:
    if baseline <= 0:
        return 0.0
    return round(((adaptive - baseline) / baseline) * 100.0, 2)


def run_controlled_benchmark(
    scenario: str = "asymmetric",
    seed: int = 42,
    duration_sec: float = 180.0,
    dt_sec: float = 0.5,
    custom_rates: Optional[Dict[str, float]] = None,
    fixed_green_sec: float = 25.0,
    export_csv_path: Optional[str | Path] = None,
) -> BenchmarkComparison:
    """Runs identical seeded arrivals through Fixed-Time and AI Adaptive controllers."""
    rates = dict(custom_rates or SCENARIO_PRESETS.get(scenario, SCENARIO_PRESETS["asymmetric"]))
    schedule = _generate_arrival_schedule(seed=seed, duration_sec=duration_sec, dt_sec=dt_sec, arrival_rates_per_min=rates)

    fixed_metrics, fixed_tl = _evaluate_mode(
        ControlMode.FIXED, seed, duration_sec, dt_sec, rates, schedule, fixed_green_sec=fixed_green_sec
    )
    adaptive_metrics, adaptive_tl = _evaluate_mode(
        ControlMode.ADAPTIVE, seed, duration_sec, dt_sec, rates, schedule, fixed_green_sec=fixed_green_sec
    )

    improvements = {
        "avg_wait_reduction_pct": _pct_reduction(fixed_metrics.avg_wait_sec, adaptive_metrics.avg_wait_sec),
        "max_wait_reduction_pct": _pct_reduction(fixed_metrics.max_wait_sec, adaptive_metrics.max_wait_sec),
        "avg_queue_reduction_pct": _pct_reduction(fixed_metrics.avg_queue_length, adaptive_metrics.avg_queue_length),
        "max_queue_reduction_pct": _pct_reduction(float(fixed_metrics.max_queue_length), float(adaptive_metrics.max_queue_length)),
        "throughput_gain_pct": _pct_increase(fixed_metrics.throughput_veh_per_min, adaptive_metrics.throughput_veh_per_min),
        "served_gain_pct": _pct_increase(float(fixed_metrics.total_served), float(adaptive_metrics.total_served)),
    }

    combined_timeline: List[Dict[str, Any]] = []
    for f_pt, a_pt in zip(fixed_tl, adaptive_tl):
        combined_timeline.append(
            {
                "time_sec": f_pt["time_sec"],
                "fixed_queue": f_pt["queue_total"],
                "adaptive_queue": a_pt["queue_total"],
                "fixed_avg_wait": f_pt["avg_wait_sec"],
                "adaptive_avg_wait": a_pt["avg_wait_sec"],
                "fixed_served": f_pt["total_served"],
                "adaptive_served": a_pt["total_served"],
            }
        )

    result = BenchmarkComparison(
        scenario=scenario,
        seed=seed,
        duration_sec=duration_sec,
        arrival_rates=rates,
        fixed=fixed_metrics,
        adaptive=adaptive_metrics,
        improvements_pct=improvements,
        timeline=combined_timeline,
    )

    if export_csv_path:
        p = Path(export_csv_path)
        p.parent.mkdir(parents=True, exist_ok=True)
        rows = [
            {"metric": "Average Wait Time (s)", "fixed_time": fixed_metrics.avg_wait_sec, "ai_adaptive": adaptive_metrics.avg_wait_sec, "improvement_pct": improvements["avg_wait_reduction_pct"]},
            {"metric": "Max Wait Time (s)", "fixed_time": fixed_metrics.max_wait_sec, "ai_adaptive": adaptive_metrics.max_wait_sec, "improvement_pct": improvements["max_wait_reduction_pct"]},
            {"metric": "Total Vehicles Served", "fixed_time": fixed_metrics.total_served, "ai_adaptive": adaptive_metrics.total_served, "improvement_pct": improvements["served_gain_pct"]},
            {"metric": "Average Queue Length (veh)", "fixed_time": fixed_metrics.avg_queue_length, "ai_adaptive": adaptive_metrics.avg_queue_length, "improvement_pct": improvements["avg_queue_reduction_pct"]},
            {"metric": "Max Queue Length (veh)", "fixed_time": fixed_metrics.max_queue_length, "ai_adaptive": adaptive_metrics.max_queue_length, "improvement_pct": improvements["max_queue_reduction_pct"]},
            {"metric": "Throughput (veh/min)", "fixed_time": fixed_metrics.throughput_veh_per_min, "ai_adaptive": adaptive_metrics.throughput_veh_per_min, "improvement_pct": improvements["throughput_gain_pct"]},
            {"metric": "Simulation Duration (s)", "fixed_time": fixed_metrics.simulation_duration_sec, "ai_adaptive": adaptive_metrics.simulation_duration_sec, "improvement_pct": 0.0},
        ]
        pd.DataFrame(rows).to_csv(p, index=False)

    return result
