"""Interactive 4-way traffic intersection simulation and Fixed vs AI Adaptive benchmarking."""

from .intersection import IntersectionSim, SimVehicle, APPROACHES, SCENARIO_PRESETS
from .traffic_engine import TrafficSimulationEngine
from .benchmark import run_controlled_benchmark, BenchmarkComparison

__all__ = [
    "IntersectionSim",
    "SimVehicle",
    "APPROACHES",
    "SCENARIO_PRESETS",
    "TrafficSimulationEngine",
    "run_controlled_benchmark",
    "BenchmarkComparison",
]
