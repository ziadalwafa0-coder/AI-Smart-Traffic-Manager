import React, { useState } from 'react';
import { Download, Play } from 'lucide-react';
import type { BenchmarkResult } from '../types/traffic';

interface BenchmarkViewProps {
  benchmark: BenchmarkResult | null;
  onRunBenchmark: (params: {
    scenario: string;
    seed: number;
    duration_sec: number;
    fixed_green_sec: number;
  }) => Promise<void>;
}

export const BenchmarkView: React.FC<BenchmarkViewProps> = ({ benchmark, onRunBenchmark }) => {
  const [scenario, setScenario] = useState<'light' | 'moderate' | 'heavy' | 'asymmetric'>('asymmetric');
  const [seed, setSeed] = useState(42);
  const [durationSec, setDurationSec] = useState(180);
  const [fixedGreenSec, setFixedGreenSec] = useState(25);
  const [running, setRunning] = useState(false);

  async function handleRun() {
    setRunning(true);
    try {
      await onRunBenchmark({
        scenario,
        seed,
        duration_sec: durationSec,
        fixed_green_sec: fixedGreenSec,
      });
    } finally {
      setRunning(false);
    }
  }

  const rows = benchmark
    ? [
        {
          label: 'Average Vehicle Waiting Time',
          unit: 's',
          fixed: benchmark.fixed.avg_wait_sec.toFixed(2),
          adaptive: benchmark.adaptive.avg_wait_sec.toFixed(2),
          pct: benchmark.improvements_pct.avg_wait_reduction_pct,
          suffix: 'reduction',
        },
        {
          label: 'Maximum Waiting Time',
          unit: 's',
          fixed: benchmark.fixed.max_wait_sec.toFixed(2),
          adaptive: benchmark.adaptive.max_wait_sec.toFixed(2),
          pct: benchmark.improvements_pct.max_wait_reduction_pct,
          suffix: 'reduction',
        },
        {
          label: 'Total Vehicles Served',
          unit: 'veh',
          fixed: String(benchmark.fixed.total_served),
          adaptive: String(benchmark.adaptive.total_served),
          pct: benchmark.improvements_pct.served_gain_pct,
          suffix: 'gain',
        },
        {
          label: 'Average Queue Length',
          unit: 'veh',
          fixed: benchmark.fixed.avg_queue_length.toFixed(2),
          adaptive: benchmark.adaptive.avg_queue_length.toFixed(2),
          pct: benchmark.improvements_pct.avg_queue_reduction_pct,
          suffix: 'reduction',
        },
        {
          label: 'Maximum Queue Length',
          unit: 'veh',
          fixed: String(benchmark.fixed.max_queue_length),
          adaptive: String(benchmark.adaptive.max_queue_length),
          pct: benchmark.improvements_pct.max_queue_reduction_pct,
          suffix: 'reduction',
        },
        {
          label: 'Traffic Throughput',
          unit: 'veh/min',
          fixed: benchmark.fixed.throughput_veh_per_min.toFixed(2),
          adaptive: benchmark.adaptive.throughput_veh_per_min.toFixed(2),
          pct: benchmark.improvements_pct.throughput_gain_pct,
          suffix: 'gain',
        },
        {
          label: 'Simulation Duration',
          unit: 's',
          fixed: benchmark.fixed.simulation_duration_sec.toFixed(1),
          adaptive: benchmark.adaptive.simulation_duration_sec.toFixed(1),
          pct: 0,
          suffix: 'identical',
        },
      ]
    : [];

  return (
    <div className="space-y-6">
      {/* Experiment Configuration */}
      <section className="rounded-xl border border-slate-800 bg-[#131C2E] p-5">
        <div className="flex flex-wrap items-end justify-between gap-4">
          <div className="flex flex-wrap items-end gap-4">
            <div>
              <label htmlFor="bench-scenario" className="block text-xs font-medium text-slate-400 mb-1">
                Traffic Arrival Scenario
              </label>
              <select
                id="bench-scenario"
                value={scenario}
                onChange={(e) => setScenario(e.target.value as typeof scenario)}
                className="rounded-lg border border-slate-700 bg-[#0B1120] px-3 py-2 text-xs text-slate-100"
              >
                <option value="asymmetric">Asymmetric (N:24, S:20, E:5, W:4 veh/min)</option>
                <option value="heavy">Heavy (N:18, S:17, E:16, W:16 veh/min)</option>
                <option value="moderate">Moderate (N:10, S:10, E:9, W:8 veh/min)</option>
                <option value="light">Light (4 veh/min all approaches)</option>
              </select>
            </div>

            <div>
              <label htmlFor="bench-seed" className="block text-xs font-medium text-slate-400 mb-1">
                RNG Seed
              </label>
              <input
                id="bench-seed"
                type="number"
                value={seed}
                onChange={(e) => setSeed(Number(e.target.value) || 42)}
                className="w-24 rounded-lg border border-slate-700 bg-[#0B1120] px-3 py-2 text-xs font-mono-num text-slate-100"
              />
            </div>

            <div>
              <label htmlFor="bench-duration" className="block text-xs font-medium text-slate-400 mb-1">
                Duration (s)
              </label>
              <input
                id="bench-duration"
                type="number"
                min={60}
                max={600}
                step={30}
                value={durationSec}
                onChange={(e) => setDurationSec(Number(e.target.value) || 180)}
                className="w-24 rounded-lg border border-slate-700 bg-[#0B1120] px-3 py-2 text-xs font-mono-num text-slate-100"
              />
            </div>

            <div>
              <label htmlFor="bench-fixed-green" className="block text-xs font-medium text-slate-400 mb-1">
                Fixed Green (s)
              </label>
              <input
                id="bench-fixed-green"
                type="number"
                min={10}
                max={60}
                value={fixedGreenSec}
                onChange={(e) => setFixedGreenSec(Number(e.target.value) || 25)}
                className="w-24 rounded-lg border border-slate-700 bg-[#0B1120] px-3 py-2 text-xs font-mono-num text-slate-100"
              />
            </div>
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={running}
              onClick={handleRun}
              className="flex items-center gap-1.5 rounded-lg bg-sky-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-sky-400 disabled:opacity-50 whitespace-nowrap"
            >
              <Play className="h-3.5 w-3.5" />
              {running ? 'Running Experiment...' : 'Run Controlled Benchmark'}
            </button>
            <a
              href="/api/benchmark/csv"
              className="flex items-center gap-1.5 rounded-lg border border-slate-700 bg-[#0B1120] px-3.5 py-2 text-xs font-medium text-slate-200 hover:text-white whitespace-nowrap"
            >
              <Download className="h-3.5 w-3.5" />
              Export CSV
            </a>
          </div>
        </div>
      </section>

      {!benchmark ? (
        <div className="rounded-xl border border-slate-800 bg-[#131C2E] p-10 text-center text-sm text-slate-400">
          Click <span className="text-slate-200 font-medium">Run Controlled Benchmark</span> to evaluate Fixed-Time vs AI Adaptive control over identical seeded arrival streams.
        </div>
      ) : (
        <>
          {/* Summary KPI strip */}
          <section className="grid grid-cols-1 sm:grid-cols-3 gap-4">
            <div className="rounded-xl border border-slate-800 bg-[#131C2E] p-4">
              <div className="text-xs text-slate-400">Measured Avg Wait Change</div>
              <div className={`mt-1 text-2xl font-bold font-mono-num ${benchmark.improvements_pct.avg_wait_reduction_pct >= 0 ? 'text-emerald-400' : 'text-amber-400'}`}>
                {benchmark.improvements_pct.avg_wait_reduction_pct >= 0 ? '-' : '+'}
                {Math.abs(benchmark.improvements_pct.avg_wait_reduction_pct).toFixed(1)}%
              </div>
              <div className="mt-1 text-xs text-slate-400 font-mono-num">
                {benchmark.fixed.avg_wait_sec.toFixed(1)}s Fixed vs {benchmark.adaptive.avg_wait_sec.toFixed(1)}s Adaptive
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-[#131C2E] p-4">
              <div className="text-xs text-slate-400">Measured Avg Queue Change</div>
              <div className={`mt-1 text-2xl font-bold font-mono-num ${benchmark.improvements_pct.avg_queue_reduction_pct >= 0 ? 'text-emerald-400' : 'text-amber-400'}`}>
                {benchmark.improvements_pct.avg_queue_reduction_pct >= 0 ? '-' : '+'}
                {Math.abs(benchmark.improvements_pct.avg_queue_reduction_pct).toFixed(1)}%
              </div>
              <div className="mt-1 text-xs text-slate-400 font-mono-num">
                {benchmark.fixed.avg_queue_length.toFixed(1)} Fixed vs {benchmark.adaptive.avg_queue_length.toFixed(1)} Adaptive
              </div>
            </div>

            <div className="rounded-xl border border-slate-800 bg-[#131C2E] p-4">
              <div className="text-xs text-slate-400">Measured Throughput Change</div>
              <div className={`mt-1 text-2xl font-bold font-mono-num ${benchmark.improvements_pct.throughput_gain_pct >= 0 ? 'text-emerald-400' : 'text-amber-400'}`}>
                {benchmark.improvements_pct.throughput_gain_pct >= 0 ? '+' : ''}
                {benchmark.improvements_pct.throughput_gain_pct.toFixed(1)}%
              </div>
              <div className="mt-1 text-xs text-slate-400 font-mono-num">
                {benchmark.fixed.throughput_veh_per_min.toFixed(1)} vs {benchmark.adaptive.throughput_veh_per_min.toFixed(1)} veh/min
              </div>
            </div>
          </section>

          {/* Comparison Table + Queue Over Time Chart */}
          <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
            <section className="xl:col-span-6 rounded-xl border border-slate-800 bg-[#131C2E] overflow-hidden">
              <div className="border-b border-slate-800 px-5 py-3.5">
                <h2 className="text-sm font-semibold text-slate-100">
                  Measured Experiment Results ({benchmark.scenario}, Seed {benchmark.seed})
                </h2>
              </div>
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-800 bg-[#0B1120]/60 text-slate-400">
                  <tr>
                    <th className="px-4 py-2.5 font-medium">Metric</th>
                    <th className="px-3 py-2.5 font-medium text-right">Fixed-Time</th>
                    <th className="px-3 py-2.5 font-medium text-right">AI Adaptive</th>
                    <th className="px-4 py-2.5 font-medium text-right">Measured Delta</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {rows.map((r) => {
                    const signedText =
                      r.suffix === 'identical'
                        ? '0.0%'
                        : r.suffix === 'reduction'
                          ? `${r.pct >= 0 ? '-' : '+'}${Math.abs(r.pct).toFixed(1)}%`
                          : `${r.pct >= 0 ? '+' : ''}${r.pct.toFixed(1)}%`;
                    return (
                      <tr key={r.label} className="hover:bg-slate-800/30">
                        <td className="px-4 py-2.5 text-slate-200">{r.label}</td>
                        <td className="px-3 py-2.5 text-right font-mono-num text-slate-300 whitespace-nowrap">
                          {r.fixed} {r.unit}
                        </td>
                        <td className="px-3 py-2.5 text-right font-mono-num text-sky-300 whitespace-nowrap">
                          {r.adaptive} {r.unit}
                        </td>
                        <td
                          className={`px-4 py-2.5 text-right font-mono-num font-medium whitespace-nowrap ${
                            r.pct > 0 ? 'text-emerald-400' : r.pct < 0 ? 'text-amber-400' : 'text-slate-400'
                          }`}
                        >
                          {signedText}
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </section>

            <section className="xl:col-span-6 space-y-6">
              <div className="rounded-xl border border-slate-800 bg-[#131C2E] p-5">
                <div className="flex items-center justify-between gap-2 mb-3">
                  <div>
                    <h2 className="text-sm font-semibold text-slate-100">Total Queue Length Over Time</h2>
                    <p className="text-xs text-slate-400">Identical vehicle arrivals across both controllers</p>
                  </div>
                  <div className="flex items-center gap-3 text-xs">
                    <span className="flex items-center gap-1.5 text-amber-300">
                      <span className="inline-block h-2 w-2 rounded-full bg-amber-400" />
                      Fixed-Time
                    </span>
                    <span className="flex items-center gap-1.5 text-sky-300">
                      <span className="inline-block h-2 w-2 rounded-full bg-sky-400" />
                      AI Adaptive
                    </span>
                  </div>
                </div>
                <BenchmarkTimelineChart points={benchmark.timeline} />
              </div>

              <div className="rounded-xl border border-slate-800 bg-[#131C2E] p-5">
                <h2 className="text-sm font-semibold text-slate-100 mb-3">Side-by-Side Metric Comparison</h2>
                <div className="space-y-3">
                  {[
                    {
                      label: 'Avg Wait (s)',
                      fixed: benchmark.fixed.avg_wait_sec,
                      adaptive: benchmark.adaptive.avg_wait_sec,
                    },
                    {
                      label: 'Avg Queue (veh)',
                      fixed: benchmark.fixed.avg_queue_length,
                      adaptive: benchmark.adaptive.avg_queue_length,
                    },
                    {
                      label: 'Throughput (veh/m)',
                      fixed: benchmark.fixed.throughput_veh_per_min,
                      adaptive: benchmark.adaptive.throughput_veh_per_min,
                    },
                  ].map((item) => {
                    const maxV = Math.max(1, item.fixed, item.adaptive);
                    return (
                      <div key={item.label} className="space-y-1">
                        <div className="flex justify-between text-xs text-slate-300">
                          <span>{item.label}</span>
                          <span className="font-mono-num">
                            Fixed {item.fixed.toFixed(1)} vs Adaptive {item.adaptive.toFixed(1)}
                          </span>
                        </div>
                        <div className="grid grid-cols-2 gap-2">
                          <div className="h-2 rounded-full bg-[#0B1120] overflow-hidden">
                            <div className="h-full bg-amber-400 rounded-full" style={{ width: `${(item.fixed / maxV) * 100}%` }} />
                          </div>
                          <div className="h-2 rounded-full bg-[#0B1120] overflow-hidden">
                            <div className="h-full bg-sky-400 rounded-full" style={{ width: `${(item.adaptive / maxV) * 100}%` }} />
                          </div>
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            </section>
          </div>
        </>
      )}
    </div>
  );
};

const BenchmarkTimelineChart: React.FC<{ points: BenchmarkResult['timeline'] }> = ({ points }) => {
  if (!points || points.length < 2) return null;
  const maxQ = Math.max(1, ...points.flatMap((p) => [p.fixed_queue, p.adaptive_queue]));
  const W = 540;
  const H = 220;
  const padL = 34;
  const padR = 14;
  const padT = 14;
  const padB = 26;
  const plotW = W - padL - padR;
  const plotH = H - padT - padB;

  const toPoints = (getter: (p: BenchmarkResult['timeline'][number]) => number) =>
    points
      .map((p, i) => {
        const x = padL + (i / (points.length - 1)) * plotW;
        const y = padT + plotH * (1 - getter(p) / maxQ);
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(' ');

  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="w-full h-[220px]">
      {[0, 0.25, 0.5, 0.75, 1].map((frac) => {
        const y = padT + plotH * (1 - frac);
        return (
          <g key={frac}>
            <line x1={padL} y1={y} x2={W - padR} y2={y} stroke="#1E293B" strokeWidth={1} />
            <text x={padL - 6} y={y + 4} textAnchor="end" fill="#64748B" fontSize="10" fontFamily="JetBrains Mono">
              {Math.round(maxQ * frac)}
            </text>
          </g>
        );
      })}
      <polyline fill="none" stroke="#FBBF24" strokeWidth={2.2} points={toPoints((p) => p.fixed_queue)} />
      <polyline fill="none" stroke="#38BDF8" strokeWidth={2.5} points={toPoints((p) => p.adaptive_queue)} />
      <text x={padL} y={H - 6} fill="#64748B" fontSize="10" fontFamily="JetBrains Mono">
        {points[0].time_sec.toFixed(0)}s
      </text>
      <text x={W - padR} y={H - 6} textAnchor="end" fill="#64748B" fontSize="10" fontFamily="JetBrains Mono">
        {points[points.length - 1].time_sec.toFixed(0)}s
      </text>
    </svg>
  );
};
