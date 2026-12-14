"""Automated unit tests for CV counting, ROI math, signal sync & FSM, congestion, simulation isolation, and benchmarks."""

from pathlib import Path
import tempfile

import numpy as np

from core.congestion import CongestionEstimator, classify_congestion
from core.detector import Detection
from core.signal_controller import (
    APPROACHES,
    ApproachDemand,
    ControlMode,
    SignalPhaseState,
    TrafficSignalController,
)
from core.tracker import VehicleTracker
from core.vehicle_counter import VehicleCounter, ZoneConfig, point_in_polygon, segments_intersect
from core.video_processor import VideoTrafficProcessor, validate_video_source
from simulation.benchmark import run_controlled_benchmark
from simulation.traffic_engine import TrafficSimulationEngine


def _build_counter() -> VehicleCounter:
    zones = {
        "North": ZoneConfig(
            name="North",
            polygon=[(0, 0), (200, 0), (200, 200), (0, 200)],
            counting_line=((0, 100), (200, 100)),
            entry_direction=(0, 1),
        ),
        "East": ZoneConfig(
            name="East",
            polygon=[(460, 0), (660, 0), (660, 200), (460, 200)],
            counting_line=((460, 100), (660, 100)),
            entry_direction=(-1, 0),
        ),
        "South": ZoneConfig(
            name="South",
            polygon=[(250, 0), (450, 0), (450, 200), (250, 200)],
            counting_line=((250, 100), (450, 100)),
            entry_direction=(0, -1),
        ),
        "West": ZoneConfig(
            name="West",
            polygon=[(670, 0), (870, 0), (870, 200), (670, 200)],
            counting_line=((670, 100), (870, 100)),
            entry_direction=(1, 0),
        ),
    }
    return VehicleCounter(zones, track_loss_grace_sec=3.0)


def test_roi_assignment_and_counting_line_crossings():
    assert point_in_polygon((50, 50), [(0, 0), (100, 0), (100, 100), (0, 100)]) is True
    assert point_in_polygon((150, 50), [(0, 0), (100, 0), (100, 100), (0, 100)]) is False
    assert segments_intersect((50, 80), (50, 120), (0, 100), (100, 100)) is True
    assert segments_intersect((50, 20), (50, 80), (0, 100), (100, 100)) is False

    tracker = VehicleTracker()
    counter = _build_counter()

    # Frame 1: Vehicle #1 in North above line
    v1 = tracker.update([Detection((40, 60, 80, 90), 2, "car", 0.9, track_id=1)], frame_idx=1)
    s1 = counter.process_frame(v1, timestamp_sec=0.1)
    assert s1.per_zone_current["North"] == 1
    assert s1.per_zone_crossings["North"] == 0
    assert s1.total_crossed == 0

    # Frame 2: Vehicle #1 crosses North line downward (entry_direction = (0, 1))
    v2 = tracker.update([Detection((40, 110, 80, 140), 2, "car", 0.9, track_id=1)], frame_idx=2)
    s2 = counter.process_frame(v2, timestamp_sec=0.2)
    assert s2.per_zone_crossings["North"] == 1
    assert s2.total_crossed == 1
    assert s2.per_zone_entries["North"] == 1
    assert s2.per_zone_exits["North"] == 0


def test_duplicate_count_prevention_and_track_loss_recovery():
    tracker = VehicleTracker()
    counter = _build_counter()

    t1 = tracker.update([Detection((40, 70, 80, 90), 2, "car", 0.9, track_id=7)], frame_idx=1)
    counter.process_frame(t1, 0.1)
    t2 = tracker.update([Detection((40, 110, 80, 130), 2, "car", 0.9, track_id=7)], frame_idx=2)
    counter.process_frame(t2, 0.2)

    # Oscillate back across the line -> must NOT increment again
    t3 = tracker.update([Detection((40, 70, 80, 90), 2, "car", 0.9, track_id=7)], frame_idx=3)
    counter.process_frame(t3, 0.3)
    t4 = tracker.update([Detection((40, 115, 80, 135), 2, "car", 0.9, track_id=7)], frame_idx=4)
    s4 = counter.process_frame(t4, 0.4)
    assert s4.per_zone_crossings["North"] == 1
    assert s4.total_unique_vehicles == 1


def test_flow_rate_and_track_loss_spatial_recovery():
    tracker = VehicleTracker()
    counter = _build_counter()

    # Track #1 appears in North for 2 frames then drops ByteTrack ID on frame 4 (within spatial radius 75px)
    v1 = tracker.update([Detection((40, 40, 80, 70), 2, "car", 0.9, track_id=1)], frame_idx=1, dt_sec=0.1)
    counter.process_frame(v1, 0.1)
    v2 = tracker.update([Detection((40, 75, 80, 105), 2, "car", 0.9, track_id=1)], frame_idx=2, dt_sec=0.1)
    counter.process_frame(v2, 0.2)

    # Missing frame 3, re-detected frame 4 without ByteTrack ID -> spatially re-associated to #1 & crosses y=100
    tracker.update([], frame_idx=3, dt_sec=0.1)
    d4 = Detection((42, 120, 82, 150), 2, "car", 0.9, track_id=None)
    v4 = tracker.update([d4], frame_idx=4, dt_sec=0.1)
    assert v4[0].track_id == 1
    counter.process_frame(v4, 0.4)

    # Single-frame ghost without track_id is not counted in total_unique_vehicles until seen >=2 frames
    v5 = tracker.update(
        [Detection((44, 125, 84, 155), 2, "car", 0.9, track_id=1), Detection((300, 40, 340, 70), 2, "car", 0.5, track_id=None)],
        frame_idx=5,
        dt_sec=0.1,
    )
    stats = counter.process_frame(v5, 10.0)
    assert stats.current_in_view == 2
    assert stats.total_unique_vehicles == 1
    assert stats.total_crossed == 1
    assert stats.overall_flow_per_min == 6.0


def test_queue_estimation_and_congestion_tiers():
    assert classify_congestion(0.1) == "Free Flow"
    assert classify_congestion(0.3) == "Moderate"
    assert classify_congestion(0.6) == "Heavy"
    assert classify_congestion(0.85) == "Severe"

    tracker = VehicleTracker(stationary_displacement_px=8.0, stationary_window_frames=6)
    counter = _build_counter()
    for f in range(1, 8):
        dets = [
            Detection((20, 40, 60, 80), 2, "car", 0.9, track_id=10),
            Detection((90, 40, 130, 80), 7, "truck", 0.88, track_id=11),
        ]
        vehicles = tracker.update(dets, frame_idx=f, dt_sec=0.2)
        stats = counter.process_frame(vehicles, timestamp_sec=f * 0.2)

    zone_polys = {k: z.polygon for k, z in counter.zones.items()}
    cong = CongestionEstimator(lane_capacity_vehicles=8).estimate(
        vehicles, stats, list(counter.zones.keys()), zone_polygons=zone_polys, frame_area_px=960 * 540
    )
    assert cong.zones["North"].stationary_count == 2
    assert cong.zones["North"].avg_stationary_sec > 0.0
    assert cong.zones["North"].occupancy_ratio > 0.0
    assert cong.zones["North"].estimated_queue_vehicles == 2
    assert cong.zones["North"].estimated_queue_length_m == 12.0
    assert cong.is_estimated is True
    assert cong.estimation_basis == "image_space_uncalibrated"


def test_crowded_approach_and_highway_congestion_not_diluted_to_free_flow():
    tracker = VehicleTracker(stationary_displacement_px=8.0, stationary_window_frames=6)
    counter = _build_counter()
    # 5 vehicles packed in North while East/South/West remain empty -> bottleneck density >= Moderate
    dets = [Detection((15 + i * 34, 25, 45 + i * 34, 75), 2, "car", 0.85, track_id=100 + i) for i in range(5)]
    for f in range(1, 8):
        vehicles = tracker.update(dets, frame_idx=f, dt_sec=0.2)
        stats = counter.process_frame(vehicles, f * 0.2)

    zone_polys = {k: z.polygon for k, z in counter.zones.items()}
    cong = CongestionEstimator(lane_capacity_vehicles=8).estimate(
        vehicles, stats, ["North", "East", "South", "West"], zone_polygons=zone_polys, frame_area_px=960 * 540
    )
    assert cong.overall_density_ratio >= 0.25
    assert cong.overall_level in ("Moderate", "Heavy", "Severe")

    # 12 highway vehicles outside intersection corner ROIs -> unassigned fallback still flags congestion
    hw_dets = [
        Detection((40 + (i % 6) * 140, 260 + (i // 6) * 120, 150 + (i % 6) * 140, 355 + (i // 6) * 120), 2, "car", 0.8, track_id=200 + i)
        for i in range(12)
    ]
    hw_vehicles = tracker.update(hw_dets, frame_idx=9, dt_sec=0.2)
    hw_stats = counter.process_frame(hw_vehicles, 2.0)
    hw_cong = CongestionEstimator(lane_capacity_vehicles=8).estimate(
        hw_vehicles, hw_stats, ["North", "East", "South", "West"], zone_polygons=zone_polys, frame_area_px=960 * 540
    )
    assert hw_cong.unassigned_vehicles == 12
    assert hw_cong.frame_occupancy_ratio > 0.2
    assert hw_cong.overall_level in ("Heavy", "Severe")


def test_signal_fsm_transitions_limits_and_mutual_exclusion():
    ctrl = TrafficSignalController(
        mode=ControlMode.ADAPTIVE,
        min_green_sec=10.0,
        max_green_sec=60.0,
        yellow_sec=3.0,
        all_red_sec=2.0,
    )
    heavy_east = {
        "North": ApproachDemand(vehicle_count=0, queue_length=0),
        "East": ApproachDemand(vehicle_count=10, queue_length=8, avg_waiting_sec=20.0),
        "South": ApproachDemand(vehicle_count=0, queue_length=0),
        "West": ApproachDemand(vehicle_count=0, queue_length=0),
    }

    for _ in range(9):
        snap = ctrl.step(1.0, heavy_east)
        assert snap.active_approach == "North"
        assert snap.phase_state == SignalPhaseState.GREEN
        green_count = sum(1 for v in snap.approach_lights.values() if v in ("GREEN", "YELLOW"))
        assert green_count <= 1

    snap = ctrl.step(1.0, heavy_east)
    assert snap.phase_state == SignalPhaseState.YELLOW
    assert snap.next_approach == "East"
    for _ in range(3):
        snap = ctrl.step(1.0, heavy_east)
    assert snap.phase_state == SignalPhaseState.ALL_RED
    assert all(light == "RED" for light in snap.approach_lights.values())

    for _ in range(2):
        snap = ctrl.step(1.0, heavy_east)
    assert snap.phase_state == SignalPhaseState.GREEN
    assert snap.active_approach == "East"

    both_busy = {
        "North": ApproachDemand(vehicle_count=0, queue_length=0),
        "East": ApproachDemand(vehicle_count=15, queue_length=12, avg_waiting_sec=30.0),
        "South": ApproachDemand(vehicle_count=0, queue_length=0),
        "West": ApproachDemand(vehicle_count=5, queue_length=4, avg_waiting_sec=25.0),
    }
    switched = False
    for _ in range(62):
        snap = ctrl.step(1.0, both_busy)
        green_or_yellow = [k for k, v in snap.approach_lights.items() if v in ("GREEN", "YELLOW")]
        assert len(green_or_yellow) <= 1
        if snap.phase_state != SignalPhaseState.GREEN or snap.active_approach != "East":
            switched = True
            break
    assert switched is True


def test_adaptive_priority_shift_north_vs_south_scenario_and_decision_log():
    # Mirrors North=8.2, East=9.3, South=10.5, West=1.9 scenario
    ctrl = TrafficSignalController(mode=ControlMode.ADAPTIVE, min_green_sec=10.0, max_green_sec=60.0)
    demands = {
        "North": ApproachDemand(vehicle_count=4, queue_length=2, avg_waiting_sec=2.4),
        "East": ApproachDemand(vehicle_count=5, queue_length=2, avg_waiting_sec=2.8),
        "South": ApproachDemand(vehicle_count=6, queue_length=2, avg_waiting_sec=3.6),
        "West": ApproachDemand(vehicle_count=1, queue_length=0, avg_waiting_sec=3.6),
    }
    # Before min_green_sec = 10s, North is safely held with explainable reason
    for _ in range(9):
        snap = ctrl.step(1.0, demands)
        assert snap.active_approach == "North"
        assert "min green 10s" in snap.decision_reason.lower()

    # Once min_green_sec elapses, highest-demand South (10.5 vs North 8.2) wins via Yellow -> All-Red -> South GREEN
    snap = ctrl.step(1.0, demands)
    assert snap.phase_state == SignalPhaseState.YELLOW
    assert snap.next_approach == "South"
    assert len(snap.decision_log) >= 2
    for _ in range(5):
        snap = ctrl.step(1.0, demands)
    assert snap.active_approach == "South"
    assert snap.phase_state == SignalPhaseState.GREEN


def test_signal_starvation_prevention():
    ctrl = TrafficSignalController(
        mode=ControlMode.ADAPTIVE,
        min_green_sec=10.0,
        max_green_sec=60.0,
        max_wait_threshold_sec=30.0,
    )
    demands = {
        "North": ApproachDemand(vehicle_count=12, queue_length=10, avg_waiting_sec=10.0),
        "East": ApproachDemand(vehicle_count=1, queue_length=1, avg_waiting_sec=40.0),
        "South": ApproachDemand(vehicle_count=0, queue_length=0),
        "West": ApproachDemand(vehicle_count=0, queue_length=0),
    }
    served_east = False
    for _ in range(45):
        snap = ctrl.step(1.0, demands)
        if snap.active_approach == "East" and snap.phase_state == SignalPhaseState.GREEN:
            served_east = True
            break
    assert served_east is True


def test_authoritative_signal_sync_and_cv_simulation_isolation():
    proc = VideoTrafficProcessor(settings_path="config/settings.yaml", roi_path="config/roi.json")
    t0 = proc.build_telemetry_payload()
    assert t0["data_source"] == "COMPUTER_VISION"
    assert t0["signal"]["active_approach"] == "North"
    assert t0["signal"]["approach_lights"]["North"] == "GREEN"

    # Mutate mode directly on controller -> build_telemetry_payload always reflects live authoritative state
    proc.signal_controller.set_mode(ControlMode.FIXED)
    t1 = proc.build_telemetry_payload()
    assert t1["signal"]["mode"] == "fixed"
    assert t1["signal"]["state_version"] > t0["signal"]["state_version"]

    # Force phase switch to East -> telemetry and snapshot match atomically without stale North GREEN
    proc.signal_controller.force_phase_switch("East")
    snap = proc.signal_controller.snapshot()
    t2 = proc.build_telemetry_payload()
    assert t2["signal"]["phase_state"] == snap.phase_state.value == "YELLOW"
    assert t2["signal"]["next_approach"] == snap.next_approach == "East"
    assert t2["signal"]["approach_lights"] == snap.approach_lights

    # Stepping Simulation engine must remain strictly isolated from CV telemetry
    sim = TrafficSimulationEngine(seed=7, mode=ControlMode.ADAPTIVE, scenario="heavy")
    for _ in range(10):
        sim_state = sim.step(dt_sec=0.5)
    assert sim_state["data_source"] == "SIMULATION"
    assert proc.build_telemetry_payload()["counting"] is None


def test_simulation_reproducibility_and_benchmark_calculations():
    e1 = TrafficSimulationEngine(seed=123, mode=ControlMode.ADAPTIVE, scenario="asymmetric")
    e2 = TrafficSimulationEngine(seed=123, mode=ControlMode.ADAPTIVE, scenario="asymmetric")
    for _ in range(40):
        s1 = e1.step(dt_sec=0.5)
        s2 = e2.step(dt_sec=0.5)
    assert s1["total_served"] == s2["total_served"]
    assert s1["avg_wait_sec"] == s2["avg_wait_sec"]
    assert s1["signal"] == s2["signal"]

    with tempfile.TemporaryDirectory() as tmpdir:
        csv_out = Path(tmpdir) / "bench.csv"
        comp = run_controlled_benchmark(
            scenario="asymmetric",
            seed=42,
            duration_sec=120.0,
            export_csv_path=csv_out,
        )
        assert comp.fixed.total_spawned == comp.adaptive.total_spawned
        assert comp.fixed.simulation_duration_sec == 120.0
        assert comp.adaptive.avg_wait_sec < comp.fixed.avg_wait_sec
        assert csv_out.exists()
        assert "Average Wait Time" in csv_out.read_text(encoding="utf-8")


def test_invalid_video_input_and_rtsp_disconnect_handling():
    ok1, msg1, _ = validate_video_source("nonexistent_video_file_12345.mp4")
    assert ok1 is False
    assert "not found" in msg1.lower()

    ok2, msg2, _ = validate_video_source("")
    assert ok2 is False
    assert "empty" in msg2.lower()

    ok3, msg3, _ = validate_video_source("rtsp://127.0.0.1:59999/unavailable_stream")
    assert ok3 is False
    assert "unable to open" in msg3.lower() or "failed" in msg3.lower()

    with tempfile.NamedTemporaryFile(suffix=".mp4") as empty_file:
        ok4, msg4, _ = validate_video_source(empty_file.name)
        assert ok4 is False
        assert "empty" in msg4.lower()


def test_bicycle_excluded_from_motor_flow_and_cross_zone_deduplication():
    tracker = VehicleTracker()
    counter = _build_counter()

    # Frame 1 & 2: bicycle crosses North line + car #55 crosses North line, then car #55 later crosses South line
    for f_idx, t_sec, cy_bike, cx_car, cy_car in [
        (1, 1.0, 70, 50, 70),
        (2, 2.0, 130, 50, 130),
        (3, 5.0, 140, 260, 70),
        (4, 10.0, 150, 350, 130),
    ]:
        dets = [
            Detection((10, cy_bike - 15, 40, cy_bike + 15), 1, "bicycle", 0.72, track_id=901),
            Detection((cx_car - 20, cy_car - 15, cx_car + 20, cy_car + 15), 2, "car", 0.85, track_id=55),
        ]
        vehicles = tracker.update(dets, frame_idx=f_idx, dt_sec=1.0)
        stats = counter.process_frame(vehicles, timestamp_sec=t_sec)

    # Bicycle is recorded in class_distribution & non_motorized_unique, NOT in motor vehicle counts/flow
    assert stats.class_distribution["bicycle"] == 1
    assert stats.non_motorized_unique == 1
    assert stats.non_motorized_in_view == 1
    assert stats.total_unique_vehicles == 1
    assert stats.current_in_view == 1
    # Car #55 crossed North and South lines, but intersection total_crossed & flow count unique crossing #55 once
    assert stats.total_crossed == 1
    assert stats.overall_flow_per_min == 6.0


def test_bytetrack_id_churn_stitching_and_occ_density_clamp():
    tracker = VehicleTracker()
    # Car #10 moves across frames 1..2, disappears frame 3, re-appears frame 4 under churned ByteTrack ID #99
    v1 = tracker.update([Detection((100, 100, 160, 150), 2, "car", 0.8, track_id=10)], frame_idx=1, dt_sec=0.1)
    v2 = tracker.update([Detection((112, 100, 172, 150), 2, "car", 0.8, track_id=10)], frame_idx=2, dt_sec=0.1)
    tracker.update([], frame_idx=3, dt_sec=0.1)
    v4 = tracker.update([Detection((135, 100, 195, 150), 7, "truck", 0.55, track_id=99)], frame_idx=4, dt_sec=0.1)
    assert v4[0].track_id == 10
    assert v4[0].frames_seen == 3

    # Congestion: 2 stationary motor vehicles filling most of a small polygon must have occ_density clamped <= 1.0
    counter = _build_counter()
    for f in range(1, 8):
        veh = tracker.update(
            [
                Detection((5, 5, 190, 190), 2, "car", 0.9, track_id=10),
                Detection((10, 10, 180, 180), 2, "car", 0.85, track_id=11),
            ],
            frame_idx=f,
            dt_sec=0.2,
        )
        stats = counter.process_frame(veh, timestamp_sec=f * 0.2)
    polys = {k: z.polygon for k, z in counter.zones.items()}
    cong = CongestionEstimator(lane_capacity_vehicles=8).estimate(
        veh, stats, list(counter.zones.keys()), zone_polygons=polys, frame_area_px=960 * 540
    )
    # Clamped occ_density=1.0 -> density <= 0.7*(3/8) + 0.3*(1.0) = 0.5625 (not inflated to 0.95+ Severe)
    assert cong.zones["North"].density_ratio < 0.65


def test_all_red_phase_label_explicitly_identifies_target():
    ctrl = TrafficSignalController(min_green_sec=5.0, yellow_sec=2.0, all_red_sec=2.0)
    demands = {
        "North": ApproachDemand(vehicle_count=0, queue_length=0),
        "East": ApproachDemand(vehicle_count=6, queue_length=4, avg_waiting_sec=10.0),
        "South": ApproachDemand(vehicle_count=0, queue_length=0),
        "West": ApproachDemand(vehicle_count=0, queue_length=0),
    }
    for _ in range(5):
        ctrl.step(1.0, demands)
    snap_y = ctrl.snapshot()
    assert snap_y.phase_state == SignalPhaseState.YELLOW
    assert snap_y.phase_label == "North YELLOW"
    ctrl.step(2.0, demands)
    snap_ar = ctrl.snapshot()
    assert snap_ar.phase_state == SignalPhaseState.ALL_RED
    assert snap_ar.phase_label == "ALL_RED -> East"
    assert all(light == "RED" for light in snap_ar.approach_lights.values())

