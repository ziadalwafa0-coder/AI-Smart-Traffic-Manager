import React from 'react';
import type { CvTelemetry } from '../types/traffic';
import { congestionTextColor } from '../utils/trafficMetrics';

interface AnalyticsViewProps {
  telemetry: CvTelemetry | null;
}

export const AnalyticsView: React.FC<AnalyticsViewProps> = ({ telemetry }) => {
  const history = telemetry?.history ?? [];
  const classDist = telemetry?.counting?.class_distribution ?? {
    car: 0,
    truck: 0,
    bus: 0,
    motorcycle: 0,
    bicycle: 0,
  };
  const vehicles = telemetry?.vehicles ?? [];
  const totalClassCount = Math.max(1, Object.values(classDist).reduce((a, b) => a + b, 0));
  const perf = telemetry?.performance;
  const conf = perf?.confidence_stats;

  return (
    <div className="space-y-6">
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-3">
        <div className="rounded-xl border border-slate-800 bg-[#131C2E] px-4 py-3">
          <div className="text-[11px] font-medium text-slate-400">Detection Speed</div>
          <div className="mt-1 text-lg font-semibold font-mono-num text-sky-300">
            {(perf?.detection_fps ?? 0).toFixed(1)} FPS
          </div>
          <div className="mt-0.5 text-[11px] text-slate-500 font-mono-num">
            {(perf?.detection_latency_ms ?? 0).toFixed(1)} ms / frame
          </div>
        </div>
        <div className="rounded-xl border border-slate-800 bg-[#131C2E] px-4 py-3">
          <div className="text-[11px] font-medium text-slate-400">ByteTrack Speed</div>
          <div className="mt-1 text-lg font-semibold font-mono-num text-emerald-300">
            {(perf?.tracking_fps ?? 0).toFixed(1)} FPS
          </div>
          <div className="mt-0.5 text-[11px] text-slate-500 font-mono-num">
            {(perf?.tracking_latency_ms ?? 0).toFixed(1)} ms / frame
          </div>
        </div>
        <div className="rounded-xl border border-slate-800 bg-[#131C2E] px-4 py-3">
          <div className="text-[11px] font-medium text-slate-400">Pipeline Latency</div>
          <div className="mt-1 text-lg font-semibold font-mono-num text-slate-100">
            {(perf?.processing_latency_ms ?? 0).toFixed(1)} ms
          </div>
          <div className="mt-0.5 text-[11px] text-slate-500 font-mono-num">
            {perf?.active_tracks ?? vehicles.length} active tracks
          </div>
        </div>
        <div className="rounded-xl border border-slate-800 bg-[#131C2E] px-4 py-3">
          <div className="text-[11px] font-medium text-slate-400">Confidence Stats</div>
          <div className="mt-1 text-lg font-semibold font-mono-num text-slate-100">
            {conf?.count ? `${(conf.mean * 100).toFixed(0)}% mean` : '—'}
          </div>
          <div className="mt-0.5 text-[11px] text-slate-500 font-mono-num">
            {conf?.count ? `Min ${(conf.min * 100).toFixed(0)}% · Max ${(conf.max * 100).toFixed(0)}%` : 'No detections yet'}
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <LineChartCard
          title="Vehicle Count Over Time"
          subtitle="Total unique ByteTrack vehicles vs active in-frame vehicles"
          emptyText="Start Computer Vision analysis on the Live Monitoring tab to stream real vehicle time-series."
          series={[
            {
              label: 'Unique Vehicles',
              color: '#38BDF8',
              values: history.map((h) => h.total_unique),
            },
            {
              label: 'In View',
              color: '#34D399',
              values: history.map((h) => h.in_view),
            },
          ]}
          xLabels={history.map((h) => `${h.timestamp_sec.toFixed(0)}s`)}
        />

        <LineChartCard
          title="Traffic Density & Estimated Queue Length"
          subtitle="Normalized lane density (%) and estimated queued vehicles"
          emptyText="No traffic density samples recorded yet."
          series={[
            {
              label: 'Density (%)',
              color: '#FBBF24',
              values: history.map((h) => Math.round(h.density_ratio * 100)),
            },
            {
              label: 'Est. Queue (veh)',
              color: '#F472B6',
              values: history.map((h) => h.estimated_queue_vehicles),
            },
          ]}
          xLabels={history.map((h) => `${h.timestamp_sec.toFixed(0)}s`)}
        />
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Vehicle Distribution by Class */}
        <section className="lg:col-span-5 rounded-xl border border-slate-800 bg-[#131C2E] p-5">
          <h2 className="text-sm font-semibold text-slate-100">Vehicle Distribution by Class</h2>
          <p className="text-xs text-slate-400 mt-0.5 mb-4">Unique ByteTrack IDs classified by YOLO</p>

          <div className="space-y-3">
            {(['car', 'truck', 'bus', 'motorcycle', 'bicycle'] as const).map((cls) => {
              const count = classDist[cls] ?? 0;
              const pct = Object.values(classDist).reduce((a, b) => a + b, 0) > 0 ? Math.round((count / totalClassCount) * 100) : 0;
              const barColor =
                cls === 'car'
                  ? 'bg-sky-400'
                  : cls === 'truck'
                    ? 'bg-amber-400'
                    : cls === 'bus'
                      ? 'bg-emerald-400'
                      : cls === 'motorcycle'
                        ? 'bg-pink-400'
                        : 'bg-lime-400';

              return (
                <div key={cls}>
                  <div className="flex items-center justify-between text-xs mb-1">
                    <span className="capitalize font-medium text-slate-200">
                      {cls}{cls === 'bicycle' ? ' (non-motorized)' : ''}
                    </span>
                    <span className="font-mono-num text-slate-300">
                      {count} ({pct}%)
                    </span>
                  </div>
                  <div className="h-2 rounded-full bg-[#0B1120] overflow-hidden">
                    <div className={`h-full rounded-full ${barColor} transition-all`} style={{ width: `${pct}%` }} />
                  </div>
                </div>
              );
            })}
          </div>
        </section>

        {/* Congestion History Summary */}
        <section className="lg:col-span-7 rounded-xl border border-slate-800 bg-[#131C2E] p-5">
          <h2 className="text-sm font-semibold text-slate-100">Congestion & Flow History</h2>
          <p className="text-xs text-slate-400 mt-0.5 mb-4">Recent sampled frames from real Computer Vision inference</p>

          {history.length === 0 ? (
            <div className="rounded-lg border border-slate-800 bg-[#0B1120] p-6 text-center text-xs text-slate-400">
              Start CV analysis to populate frame-by-frame congestion history.
            </div>
          ) : (
            <div className="overflow-x-auto max-h-60 overflow-y-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-800 text-slate-400 sticky top-0 bg-[#131C2E]">
                  <tr>
                    <th className="py-2 pr-3 font-medium">Video Time</th>
                    <th className="py-2 px-2 font-medium text-right">In View</th>
                    <th className="py-2 px-2 font-medium text-right">Flow / min</th>
                    <th className="py-2 px-2 font-medium text-right">Est. Wait</th>
                    <th className="py-2 px-2 font-medium">Congestion</th>
                    <th className="py-2 pl-2 font-medium">Active Phase</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {[...history].reverse().slice(0, 15).map((pt, idx) => (
                    <tr key={`${pt.frame_idx}-${idx}`}>
                      <td className="py-2 pr-3 font-mono-num text-slate-300">{pt.timestamp_sec.toFixed(1)}s</td>
                      <td className="py-2 px-2 text-right font-mono-num text-slate-200">{pt.in_view}</td>
                      <td className="py-2 px-2 text-right font-mono-num text-slate-200">{pt.flow_per_min.toFixed(1)}</td>
                      <td className="py-2 px-2 text-right font-mono-num text-slate-300">{pt.estimated_avg_wait_sec.toFixed(1)}s</td>
                      <td className={`py-2 px-2 font-medium ${congestionTextColor(pt.congestion_level)}`}>{pt.congestion_level}</td>
                      <td className="py-2 pl-2 font-mono-num text-slate-300">
                        {pt.phase_state === 'ALL_RED' ? 'ALL_RED clearance' : `${pt.active_approach} ${pt.phase_state}`}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </section>
      </div>

      {/* Live Tracked Vehicles Table */}
      <section className="rounded-xl border border-slate-800 bg-[#131C2E] overflow-hidden">
        <div className="border-b border-slate-800 px-5 py-3.5 flex items-center justify-between">
          <div>
            <h2 className="text-sm font-semibold text-slate-100">Active ByteTrack Vehicles</h2>
            <p className="text-xs text-slate-400">Real-time detections currently tracked across ROI polygons</p>
          </div>
          <span className="text-xs font-mono-num text-slate-400">{vehicles.length} active objects</span>
        </div>
        {vehicles.length === 0 ? (
          <div className="p-6 text-center text-xs text-slate-400">
            No active vehicles in current frame. Start CV analysis to inspect tracked IDs.
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 bg-[#0B1120]/60 text-slate-400">
                <tr>
                  <th className="px-4 py-2.5 font-medium">Track ID</th>
                  <th className="px-4 py-2.5 font-medium">Class</th>
                  <th className="px-4 py-2.5 font-medium text-right">Confidence</th>
                  <th className="px-4 py-2.5 font-medium">Approach Zone</th>
                  <th className="px-4 py-2.5 font-medium">Movement Direction</th>
                  <th className="px-4 py-2.5 font-medium text-right">Frames Tracked</th>
                  <th className="px-4 py-2.5 font-medium">Motion State</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {vehicles.map((v) => (
                  <tr key={v.track_id} className="hover:bg-slate-800/30">
                    <td className="px-4 py-2 font-mono-num text-sky-300">#{v.track_id}</td>
                    <td className="px-4 py-2 capitalize text-slate-200">{v.class_name}</td>
                    <td className="px-4 py-2 text-right font-mono-num text-slate-200">{(v.confidence * 100).toFixed(0)}%</td>
                    <td className="px-4 py-2 text-slate-300">{v.zone}</td>
                    <td className="px-4 py-2 text-slate-200">{v.direction}</td>
                    <td className="px-4 py-2 text-right font-mono-num text-slate-300">{v.frames_seen}</td>
                    <td className="px-4 py-2">
                      <span className={v.is_stationary ? 'text-amber-400' : 'text-emerald-400'}>
                        {v.is_stationary
                          ? `Stationary (${(v.stationary_duration_sec ?? 0).toFixed(1)}s)`
                          : 'Moving'}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  );
};

interface LineSeries {
  label: string;
  color: string;
  values: number[];
}

interface LineChartCardProps {
  title: string;
  subtitle: string;
  emptyText: string;
  series: LineSeries[];
  xLabels: string[];
}

const LineChartCard: React.FC<LineChartCardProps> = ({ title, subtitle, emptyText, series, xLabels }) => {
  const count = series[0]?.values.length ?? 0;
  const maxVal = Math.max(1, ...series.flatMap((s) => s.values));
  const W = 540;
  const H = 200;
  const padL = 36;
  const padR = 14;
  const padT = 14;
  const padB = 26;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  return (
    <section className="rounded-xl border border-slate-800 bg-[#131C2E] p-5">
      <div className="flex flex-wrap items-start justify-between gap-2 mb-3">
        <div>
          <h2 className="text-sm font-semibold text-slate-100">{title}</h2>
          <p className="text-xs text-slate-400 mt-0.5">{subtitle}</p>
        </div>
        <div className="flex items-center gap-3 text-[11px] text-slate-300">
          {series.map((s) => (
            <span key={s.label} className="flex items-center gap-1.5">
              <span className="inline-block h-2 w-2 rounded-full" style={{ backgroundColor: s.color }} />
              {s.label}
            </span>
          ))}
        </div>
      </div>

      {count < 2 ? (
        <div className="h-[200px] flex items-center justify-center rounded-lg border border-slate-800 bg-[#0B1120] px-4 text-center text-xs text-slate-400">
          {emptyText}
        </div>
      ) : (
        <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-[200px]">
          {[0, 0.25, 0.5, 0.75, 1].map((frac) => {
            const y = padT + plotH * (1 - frac);
            const label = Math.round(maxVal * frac);
            return (
              <g key={frac}>
                <line x1={padL} y1={y} x2={W - padR} y2={y} stroke="#1E293B" strokeWidth={1} />
                <text x={padL - 6} y={y + 4} textAnchor="end" fill="#64748B" fontSize="10" fontFamily="JetBrains Mono">
                  {label}
                </text>
              </g>
            );
          })}

          {series.map((s) => {
            const pts = s.values
              .map((v, idx) => {
                const x = padL + (idx / Math.max(1, count - 1)) * plotW;
                const y = padT + plotH * (1 - v / maxVal);
                return `${x.toFixed(1)},${y.toFixed(1)}`;
              })
              .join(' ');
            return <polyline key={s.label} fill="none" stroke={s.color} strokeWidth={2.2} points={pts} />;
          })}

          {xLabels.length > 0 && (
            <>
              <text x={padL} y={H - 6} fill="#64748B" fontSize="10" fontFamily="JetBrains Mono">
                {xLabels[0]}
              </text>
              <text x={W - padR} y={H - 6} textAnchor="end" fill="#64748B" fontSize="10" fontFamily="JetBrains Mono">
                {xLabels[xLabels.length - 1]}
              </text>
            </>
          )}
        </svg>
      )}
    </section>
  );
};
