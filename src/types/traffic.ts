export type ApproachName = 'North' | 'East' | 'South' | 'West';

export type SignalMode = 'adaptive' | 'fixed';

export type PhaseState = 'GREEN' | 'YELLOW' | 'ALL_RED';

export interface CountingStats {
  total_unique_vehicles: number;
  current_in_view: number;
  total_crossed: number;
  unassigned_in_view: number;
  per_zone_current: Record<string, number>;
  per_zone_unique_seen: Record<string, number>;
  per_zone_entries: Record<string, number>;
  per_zone_exits: Record<string, number>;
  per_zone_crossings: Record<string, number>;
  per_zone_flow_per_min: Record<string, number>;
  overall_flow_per_min: number;
  class_distribution: Record<string, number>;
  non_motorized_in_view?: number;
  non_motorized_unique?: number;
  flow_window_sec?: number;
  crossings_in_window?: number;
}

export interface ZoneCongestion {
  zone: string;
  vehicle_count: number;
  stationary_count: number;
  estimated_queue_vehicles: number;
  estimated_queue_length_m: number;
  density_ratio: number;
  occupancy_ratio: number;
  avg_stationary_sec: number;
  flow_per_min: number;
  congestion_level: string;
  estimated_wait_sec: number;
  is_estimated: boolean;
}

export interface SystemCongestion {
  overall_density_ratio: number;
  overall_level: string;
  estimated_avg_wait_sec: number;
  total_estimated_queue_vehicles: number;
  frame_occupancy_ratio: number;
  unassigned_vehicles: number;
  is_estimated: boolean;
  estimation_basis: string;
  zones: Record<string, ZoneCongestion>;
}

export interface DecisionLogEntry {
  time_sec: number;
  approach: string;
  phase: string;
  reason: string;
  scores: Record<string, number>;
}

export interface SignalTelemetry {
  mode: SignalMode;
  active_approach: ApproachName;
  phase_state: PhaseState;
  next_approach: ApproachName | null;
  phase_label?: string;
  elapsed_in_state_sec: number;
  remaining_in_state_sec: number;
  approach_lights: Record<string, 'GREEN' | 'YELLOW' | 'RED'>;
  demand_scores: Record<string, number>;
  time_since_served_sec: Record<string, number>;
  decision_reason: string;
  cycle_count: number;
  state_version?: number;
  decision_log?: DecisionLogEntry[];
}

export interface ConfidenceStats {
  mean: number;
  min: number;
  max: number;
  count: number;
}

export interface PerformanceMetrics {
  processing_fps: number;
  detection_fps: number;
  tracking_fps: number;
  detection_latency_ms: number;
  tracking_latency_ms: number;
  processing_latency_ms: number;
  active_tracks: number;
  confidence_stats: ConfidenceStats;
}

export interface TrackedVehicleItem {
  track_id: number;
  class_name: string;
  confidence: number;
  zone: string;
  direction: string;
  is_stationary: boolean;
  stationary_duration_sec?: number;
  frames_seen: number;
}

export interface TelemetryHistoryPoint {
  timestamp_sec: number;
  frame_idx: number;
  total_unique: number;
  in_view: number;
  flow_per_min: number;
  density_ratio: number;
  congestion_level: string;
  estimated_avg_wait_sec: number;
  estimated_queue_vehicles: number;
  active_approach: string;
  phase_state: string;
  fps: number;
}

export interface CvTelemetry {
  data_source?: 'COMPUTER_VISION';
  telemetry_seq?: number;
  frame_idx: number;
  timestamp_sec: number;
  fps: number;
  performance?: PerformanceMetrics;
  model: string;
  device: string;
  cv_running: boolean;
  cv_paused: boolean;
  cv_error: string | null;
  source_label: string;
  cuda_available: boolean;
  counting: CountingStats | null;
  congestion: SystemCongestion | null;
  signal: SignalTelemetry | null;
  vehicles: TrackedVehicleItem[];
  history: TelemetryHistoryPoint[];
}

export interface RoiApproachConfig {
  color: string;
  polygon: [number, number][];
  counting_line: [[number, number], [number, number]];
  entry_direction: [number, number];
}

export interface RoiConfig {
  video_width: number;
  video_height: number;
  description?: string;
  approaches: Record<ApproachName, RoiApproachConfig>;
}

export interface SimVehicleItem {
  id: number;
  class: string;
  position: number;
  is_waiting: boolean;
  waiting_time_sec: number;
}

export interface SimApproachState {
  light: 'GREEN' | 'YELLOW' | 'RED';
  vehicle_count: number;
  queue_length: number;
  avg_wait_sec: number;
  demand_score: number;
  time_since_served_sec: number;
  vehicles: SimVehicleItem[];
}

export interface SimHistoryPoint {
  sim_time_sec: number;
  total_served: number;
  queues: Record<ApproachName, number>;
  counts: Record<ApproachName, number>;
  active_approach: ApproachName;
  phase_state: PhaseState;
}

export interface SimulationState {
  data_source: 'SIMULATION';
  seed: number;
  sim_time_sec: number;
  sim_running: boolean;
  total_spawned: number;
  total_served: number;
  avg_wait_sec: number;
  max_wait_sec: number;
  arrival_rates: Record<ApproachName, number>;
  approaches: Record<ApproachName, SimApproachState>;
  signal: {
    mode: SignalMode;
    active_approach: ApproachName;
    phase_state: PhaseState;
    next_approach: ApproachName | null;
    remaining_in_state_sec: number;
    decision_reason: string;
    cycle_count: number;
  };
  history: SimHistoryPoint[];
}

export interface ModeMetrics {
  mode: string;
  avg_wait_sec: number;
  max_wait_sec: number;
  total_served: number;
  total_spawned: number;
  avg_queue_length: number;
  max_queue_length: number;
  throughput_veh_per_min: number;
  simulation_duration_sec: number;
}

export interface BenchmarkTimelinePoint {
  time_sec: number;
  fixed_queue: number;
  adaptive_queue: number;
  fixed_avg_wait: number;
  adaptive_avg_wait: number;
  fixed_served: number;
  adaptive_served: number;
}

export interface BenchmarkResult {
  scenario: string;
  seed: number;
  duration_sec: number;
  arrival_rates: Record<ApproachName, number>;
  fixed: ModeMetrics;
  adaptive: ModeMetrics;
  improvements_pct: {
    avg_wait_reduction_pct: number;
    max_wait_reduction_pct: number;
    avg_queue_reduction_pct: number;
    max_queue_reduction_pct: number;
    throughput_gain_pct: number;
    served_gain_pct: number;
  };
  timeline: BenchmarkTimelinePoint[];
}

export interface EngineSettings {
  confidence_threshold: number;
  inference_resolution: number;
  frame_skip: number;
  device: string;
  cuda_available: boolean;
  signal_mode: SignalMode;
  min_green_sec: number;
  max_green_sec: number;
  yellow_sec: number;
  all_red_sec: number;
  fixed_green_sec: number;
  max_wait_threshold_sec: number;
  lane_capacity_vehicles?: number;
  moderate_density_threshold?: number;
  heavy_density_threshold?: number;
  severe_density_threshold?: number;
}
