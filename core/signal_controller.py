"""Explicit Finite-State Machine (FSM) Traffic Signal Controller (Fixed-Time & AI Adaptive)."""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional


APPROACHES: List[str] = ["North", "East", "South", "West"]


class ControlMode(str, Enum):
    FIXED = "fixed"
    ADAPTIVE = "adaptive"


class SignalPhaseState(str, Enum):
    GREEN = "GREEN"
    YELLOW = "YELLOW"
    ALL_RED = "ALL_RED"


@dataclass
class ApproachDemand:
    vehicle_count: int = 0
    queue_length: int = 0
    arrival_rate_per_min: float = 0.0
    avg_waiting_sec: float = 0.0


@dataclass
class SignalSnapshot:
    mode: ControlMode
    active_approach: str
    phase_state: SignalPhaseState
    next_approach: Optional[str]
    elapsed_in_state_sec: float
    remaining_in_state_sec: float
    approach_lights: Dict[str, str]
    demand_scores: Dict[str, float]
    time_since_served_sec: Dict[str, float]
    decision_reason: str
    cycle_count: int
    state_version: int = 0
    phase_label: str = "North GREEN"
    decision_log: List[Dict[str, Any]] = field(default_factory=list)


def format_phase_label(active_approach: str, phase_state: SignalPhaseState | str, next_approach: Optional[str]) -> str:
    state_val = phase_state.value if isinstance(phase_state, SignalPhaseState) else str(phase_state)
    if state_val == SignalPhaseState.ALL_RED.value:
        return f"ALL_RED -> {next_approach}" if next_approach else "ALL_RED (Clearance)"
    return f"{active_approach} {state_val}"


class TrafficSignalController:
    """
    Mutually exclusive 4-approach Finite-State Machine traffic controller.

    Valid transition sequence:
        GREEN (min_green..max_green) -> YELLOW (yellow_sec) -> ALL_RED (all_red_sec) -> NEXT_APPROACH GREEN

    Invariant:
        At any time t, at most ONE approach can be GREEN or YELLOW. All other approaches are RED.
    """

    def __init__(
        self,
        mode: ControlMode = ControlMode.ADAPTIVE,
        min_green_sec: float = 10.0,
        max_green_sec: float = 60.0,
        yellow_sec: float = 3.0,
        all_red_sec: float = 2.0,
        fixed_green_sec: float = 25.0,
        max_wait_threshold_sec: float = 75.0,
        w_vehicle_count: float = 1.0,
        w_queue_length: float = 1.8,
        w_arrival_rate: float = 0.8,
        w_waiting_time: float = 0.25,
    ) -> None:
        self.mode = ControlMode(mode)
        self.min_green_sec = max(5.0, float(min_green_sec))
        self.max_green_sec = max(self.min_green_sec, float(max_green_sec))
        self.yellow_sec = max(1.0, float(yellow_sec))
        self.all_red_sec = max(1.0, float(all_red_sec))
        self.fixed_green_sec = max(self.min_green_sec, min(self.max_green_sec, float(fixed_green_sec)))
        self.max_wait_threshold_sec = max(self.min_green_sec, float(max_wait_threshold_sec))

        self.w_vehicle_count = float(w_vehicle_count)
        self.w_queue_length = float(w_queue_length)
        self.w_arrival_rate = float(w_arrival_rate)
        self.w_waiting_time = float(w_waiting_time)

        self.reset()

    def reset(self) -> None:
        self.active_approach: str = APPROACHES[0]
        self.phase_state: SignalPhaseState = SignalPhaseState.GREEN
        self.next_approach: Optional[str] = None
        self.elapsed_in_state: float = 0.0
        self.total_sim_time: float = 0.0
        self.target_green_duration: float = (
            self.fixed_green_sec if self.mode == ControlMode.FIXED else self.min_green_sec
        )
        self.time_since_served: Dict[str, float] = {a: 0.0 for a in APPROACHES}
        self.last_scores: Dict[str, float] = {a: 0.0 for a in APPROACHES}
        self.decision_reason: str = f"Initial {APPROACHES[0]} green phase (min {self.min_green_sec:.0f}s)"
        self.cycle_count: int = 0
        self.state_version: int = 1
        self.decision_log: List[Dict[str, Any]] = [
            {
                "time_sec": 0.0,
                "approach": self.active_approach,
                "phase": self.phase_state.value,
                "reason": self.decision_reason,
                "scores": dict(self.last_scores),
            }
        ]

    def _append_log(self, reason: str, approach: Optional[str] = None, phase: Optional[SignalPhaseState] = None) -> None:
        self.decision_log.append(
            {
                "time_sec": round(self.total_sim_time, 1),
                "approach": approach or self.active_approach,
                "phase": (phase or self.phase_state).value,
                "reason": reason,
                "scores": {k: round(v, 1) for k, v in self.last_scores.items()},
            }
        )
        if len(self.decision_log) > 30:
            self.decision_log = self.decision_log[-30:]

    def set_mode(self, mode: ControlMode) -> None:
        self.mode = ControlMode(mode)
        self.state_version += 1
        if self.mode == ControlMode.FIXED and self.phase_state == SignalPhaseState.GREEN:
            self.target_green_duration = self.fixed_green_sec
            self.decision_reason = f"Switched to Fixed-Time cycle ({self.fixed_green_sec:.0f}s per phase)"
        elif self.mode == ControlMode.ADAPTIVE and self.phase_state == SignalPhaseState.GREEN:
            self.decision_reason = "Switched to AI Adaptive demand scoring"
        self._append_log(self.decision_reason)

    def update_timing_params(
        self,
        min_green_sec: Optional[float] = None,
        max_green_sec: Optional[float] = None,
        yellow_sec: Optional[float] = None,
        all_red_sec: Optional[float] = None,
        fixed_green_sec: Optional[float] = None,
        max_wait_threshold_sec: Optional[float] = None,
    ) -> None:
        if min_green_sec is not None:
            self.min_green_sec = max(5.0, float(min_green_sec))
        if max_green_sec is not None:
            self.max_green_sec = max(self.min_green_sec, float(max_green_sec))
        if yellow_sec is not None:
            self.yellow_sec = max(1.0, float(yellow_sec))
        if all_red_sec is not None:
            self.all_red_sec = max(1.0, float(all_red_sec))
        if fixed_green_sec is not None:
            self.fixed_green_sec = max(self.min_green_sec, min(self.max_green_sec, float(fixed_green_sec)))
        if max_wait_threshold_sec is not None:
            self.max_wait_threshold_sec = max(self.min_green_sec, float(max_wait_threshold_sec))
        self.state_version += 1

    def compute_demand_score(self, approach: str, demand: ApproachDemand) -> float:
        wait_factor = max(demand.avg_waiting_sec, self.time_since_served.get(approach, 0.0) * 0.4)
        score = (
            self.w_vehicle_count * demand.vehicle_count
            + self.w_queue_length * demand.queue_length
            + self.w_arrival_rate * (demand.arrival_rate_per_min / 10.0)
            + self.w_waiting_time * wait_factor
        )
        return round(max(0.0, score), 3)

    def _next_round_robin(self, current: str) -> str:
        idx = APPROACHES.index(current)
        return APPROACHES[(idx + 1) % len(APPROACHES)]

    def _select_next_adaptive_approach(self, demands: Dict[str, ApproachDemand], scores: Dict[str, float]) -> tuple[str, str]:
        others = [a for a in APPROACHES if a != self.active_approach]
        starved = [
            a
            for a in others
            if self.time_since_served[a] >= self.max_wait_threshold_sec
            and (demands[a].vehicle_count > 0 or demands[a].queue_length > 0 or demands[a].avg_waiting_sec > 0)
        ]
        if starved:
            chosen = max(starved, key=lambda a: (self.time_since_served[a], scores[a]))
            return chosen, f"Starvation override for {chosen} (waited {self.time_since_served[chosen]:.0f}s)"

        best = max(others, key=lambda a: (scores[a], self.time_since_served[a]))
        if scores[best] > 0:
            return best, f"Highest demand score on {best} ({scores[best]:.1f})"

        rr = self._next_round_robin(self.active_approach)
        return rr, f"Idle round-robin rotation to {rr}"

    def force_phase_switch(self, target_approach: str) -> bool:
        """Requests an immediate safe transition (respecting YELLOW and ALL_RED clearance) to target_approach."""
        if target_approach not in APPROACHES or target_approach == self.active_approach:
            return False
        if self.phase_state == SignalPhaseState.GREEN:
            self.next_approach = target_approach
            self.phase_state = SignalPhaseState.YELLOW
            self.elapsed_in_state = 0.0
            self.decision_reason = f"Manual switch requested -> {target_approach} (clearing via Yellow/All-Red)"
            self.state_version += 1
            self._append_log(self.decision_reason)
            return True
        if self.phase_state in (SignalPhaseState.YELLOW, SignalPhaseState.ALL_RED):
            self.next_approach = target_approach
            self.decision_reason = f"Manual target updated -> {target_approach}"
            self.state_version += 1
            self._append_log(self.decision_reason)
            return True
        return False

    def step(self, dt_sec: float, demands: Dict[str, ApproachDemand]) -> SignalSnapshot:
        """Advances the FSM by dt_sec seconds using current per-approach demand."""
        dt = max(0.0, float(dt_sec))
        self.elapsed_in_state += dt
        self.total_sim_time += dt
        self.state_version += 1

        for a in APPROACHES:
            if a == self.active_approach and self.phase_state == SignalPhaseState.GREEN:
                self.time_since_served[a] = 0.0
            else:
                self.time_since_served[a] += dt

        scores = {a: self.compute_demand_score(a, demands.get(a, ApproachDemand())) for a in APPROACHES}
        self.last_scores = scores

        if self.phase_state == SignalPhaseState.GREEN:
            if self.mode == ControlMode.FIXED:
                self.target_green_duration = self.fixed_green_sec
                if self.elapsed_in_state >= self.fixed_green_sec:
                    self.next_approach = self._next_round_robin(self.active_approach)
                    self.phase_state = SignalPhaseState.YELLOW
                    self.elapsed_in_state = 0.0
                    self.decision_reason = f"Fixed cycle ({self.fixed_green_sec:.0f}s) elapsed -> {self.next_approach}"
                    self._append_log(self.decision_reason)
                else:
                    rem = max(0.0, self.fixed_green_sec - self.elapsed_in_state)
                    self.decision_reason = f"Fixed cycle active on {self.active_approach} ({rem:.1f}s remaining)"
            else:
                active_score = scores[self.active_approach]
                active_demand = demands.get(self.active_approach, ApproachDemand())
                other_best, reason = self._select_next_adaptive_approach(demands, scores)
                other_score = scores[other_best]

                suggested_green = min(
                    self.max_green_sec,
                    max(
                        self.min_green_sec,
                        self.min_green_sec + active_demand.queue_length * 3.0 + active_demand.vehicle_count * 1.5,
                    ),
                )
                self.target_green_duration = suggested_green

                if self.elapsed_in_state < self.min_green_sec:
                    min_left = max(0.0, self.min_green_sec - self.elapsed_in_state)
                    self.decision_reason = (
                        f"Holding {self.active_approach} GREEN (min green {self.min_green_sec:.0f}s: "
                        f"{min_left:.1f}s left; top waiting: {other_best} {other_score:.1f})"
                    )
                else:
                    starved_exists = any(
                        self.time_since_served[a] >= self.max_wait_threshold_sec
                        and (demands.get(a, ApproachDemand()).vehicle_count > 0 or demands.get(a, ApproachDemand()).queue_length > 0)
                        for a in APPROACHES
                        if a != self.active_approach
                    )
                    should_switch = False
                    switch_reason = reason

                    if self.elapsed_in_state >= self.max_green_sec:
                        should_switch = True
                        switch_reason = f"Max green ({self.max_green_sec:.0f}s) reached; {reason}"
                    elif starved_exists:
                        should_switch = True
                    elif active_score <= 0.1 and other_score > 0.1:
                        should_switch = True
                        switch_reason = f"{self.active_approach} cleared; {reason}"
                    elif other_score >= max(active_score * 1.25, active_score + 1.5) and other_score > 1.0:
                        should_switch = True
                        switch_reason = (
                            f"Demand priority shift -> {other_best} ({other_score:.1f} vs "
                            f"{self.active_approach} {active_score:.1f})"
                        )
                    elif self.elapsed_in_state >= suggested_green and other_score > 0:
                        should_switch = True
                        switch_reason = f"Adaptive window ({suggested_green:.0f}s) complete; {reason}"

                    if should_switch:
                        self.next_approach = other_best
                        self.phase_state = SignalPhaseState.YELLOW
                        self.elapsed_in_state = 0.0
                        self.decision_reason = switch_reason
                        self._append_log(switch_reason)
                    else:
                        rem = max(0.0, suggested_green - self.elapsed_in_state)
                        self.decision_reason = (
                            f"Extending {self.active_approach} GREEN ({active_score:.1f} vs "
                            f"{other_best}: {other_score:.1f}; {rem:.1f}s window left)"
                        )

        elif self.phase_state == SignalPhaseState.YELLOW:
            if self.elapsed_in_state >= self.yellow_sec:
                self.phase_state = SignalPhaseState.ALL_RED
                self.elapsed_in_state = 0.0
                self.decision_reason = f"All-red clearance ({self.all_red_sec:.0f}s) before {self.next_approach}"
                self._append_log(self.decision_reason)

        elif self.phase_state == SignalPhaseState.ALL_RED:
            if self.elapsed_in_state >= self.all_red_sec:
                target = self.next_approach or self._next_round_robin(self.active_approach)
                self.active_approach = target
                self.next_approach = None
                self.phase_state = SignalPhaseState.GREEN
                self.elapsed_in_state = 0.0
                self.cycle_count += 1
                self.time_since_served[target] = 0.0
                self.decision_reason = f"Green granted to {target} (score {scores.get(target, 0.0):.1f})"
                self._append_log(self.decision_reason)

        return self.snapshot()

    def snapshot(self) -> SignalSnapshot:
        # Enforce mutual exclusion invariant explicitly in approach_lights
        lights = {a: "RED" for a in APPROACHES}
        if self.phase_state == SignalPhaseState.GREEN:
            lights[self.active_approach] = "GREEN"
            remaining = max(0.0, self.target_green_duration - self.elapsed_in_state)
        elif self.phase_state == SignalPhaseState.YELLOW:
            lights[self.active_approach] = "YELLOW"
            remaining = max(0.0, self.yellow_sec - self.elapsed_in_state)
        else:
            remaining = max(0.0, self.all_red_sec - self.elapsed_in_state)

        return SignalSnapshot(
            mode=self.mode,
            active_approach=self.active_approach,
            phase_state=self.phase_state,
            next_approach=self.next_approach,
            elapsed_in_state_sec=round(self.elapsed_in_state, 2),
            remaining_in_state_sec=round(remaining, 2),
            approach_lights=lights,
            demand_scores=dict(self.last_scores),
            time_since_served_sec={k: round(v, 1) for k, v in self.time_since_served.items()},
            decision_reason=self.decision_reason,
            cycle_count=self.cycle_count,
            state_version=self.state_version,
            phase_label=format_phase_label(self.active_approach, self.phase_state, self.next_approach),
            decision_log=list(self.decision_log),
        )
