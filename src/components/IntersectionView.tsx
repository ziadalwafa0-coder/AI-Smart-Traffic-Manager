import React, { useEffect, useRef, useState } from 'react';
import { Pause, Play, RotateCcw, StepForward } from 'lucide-react';
import type { ApproachName, SignalMode, SimulationState } from '../types/traffic';
import { formatSeconds, signalTextColor } from '../utils/trafficMetrics';

interface IntersectionViewProps {
  simState: SimulationState | null;
  onRefreshSim: () => Promise<void>;
}

const APPROACHES: ApproachName[] = ['North', 'East', 'South', 'West'];

const CLASS_COLOR: Record<string, string> = {
  car: '#38BDF8',
  truck: '#FBBF24',
  bus: '#34D399',
  motorcycle: '#F472B6',
};

export const IntersectionView: React.FC<IntersectionViewProps> = ({ simState, onRefreshSim }) => {
  const canvasRef = useRef<HTMLCanvasElement | null>(null);
  const [seedInput, setSeedInput] = useState(42);
  const [scenario, setScenario] = useState<'light' | 'moderate' | 'heavy' | 'asymmetric'>('moderate');
  const [rates, setRates] = useState<Record<ApproachName, number>>({
    North: 10,
    East: 9,
    South: 10,
    West: 8,
  });

  useEffect(() => {
    if (simState?.arrival_rates) {
      setRates(simState.arrival_rates);
    }
  }, [simState?.seed, simState?.arrival_rates?.North, simState?.arrival_rates?.East, simState?.arrival_rates?.South, simState?.arrival_rates?.West]);

  useEffect(() => {
    if (!simState?.sim_running) return;
    const timer = window.setInterval(() => {
      onRefreshSim();
    }, 260);
    return () => window.clearInterval(timer);
  }, [simState?.sim_running, onRefreshSim]);

  // Draw top-down 4-way intersection on HTML5 canvas
  useEffect(() => {
    const canvas = canvasRef.current;
    if (!canvas || !simState) return;
    const ctx = canvas.getContext('2d');
    if (!ctx) return;

    const W = canvas.width;
    const H = canvas.height;
    const cx = W / 2;
    const cy = H / 2;
    const roadHalf = 68;

    ctx.clearRect(0, 0, W, H);

    // Background terrain
    ctx.fillStyle = '#0B1120';
    ctx.fillRect(0, 0, W, H);

    // Subtle grid
    ctx.strokeStyle = 'rgba(148, 163, 184, 0.06)';
    ctx.lineWidth = 1;
    for (let x = 0; x < W; x += 36) {
      ctx.beginPath();
      ctx.moveTo(x, 0);
      ctx.lineTo(x, H);
      ctx.stroke();
    }
    for (let y = 0; y < H; y += 36) {
      ctx.beginPath();
      ctx.moveTo(0, y);
      ctx.lineTo(W, y);
      ctx.stroke();
    }

    // Road asphalt
    ctx.fillStyle = '#1E293B';
    ctx.fillRect(cx - roadHalf, 0, roadHalf * 2, H);
    ctx.fillRect(0, cy - roadHalf, W, roadHalf * 2);

    // Center intersection box
    ctx.fillStyle = '#263449';
    ctx.fillRect(cx - roadHalf, cy - roadHalf, roadHalf * 2, roadHalf * 2);

    // Road borders
    ctx.strokeStyle = '#475569';
    ctx.lineWidth = 2;
    ctx.strokeRect(cx - roadHalf, -2, roadHalf * 2, cy - roadHalf + 2);
    ctx.strokeRect(cx - roadHalf, cy + roadHalf, roadHalf * 2, H - (cy + roadHalf) + 2);
    ctx.strokeRect(-2, cy - roadHalf, cx - roadHalf + 2, roadHalf * 2);
    ctx.strokeRect(cx + roadHalf, cy - roadHalf, W - (cx + roadHalf) + 2, roadHalf * 2);

    // Dashed center yellow lines
    ctx.strokeStyle = 'rgba(251, 191, 36, 0.65)';
    ctx.setLineDash([12, 10]);
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.moveTo(cx, 0);
    ctx.lineTo(cx, cy - roadHalf);
    ctx.moveTo(cx, cy + roadHalf);
    ctx.lineTo(cx, H);
    ctx.moveTo(0, cy);
    ctx.lineTo(cx - roadHalf, cy);
    ctx.moveTo(cx + roadHalf, cy);
    ctx.lineTo(W, cy);
    ctx.stroke();
    ctx.setLineDash([]);

    // Stop bars
    ctx.strokeStyle = '#F8FAFC';
    ctx.lineWidth = 3;
    // North incoming (top-left lane moving down)
    ctx.beginPath();
    ctx.moveTo(cx - roadHalf + 6, cy - roadHalf - 6);
    ctx.lineTo(cx - 4, cy - roadHalf - 6);
    // South incoming (bottom-right lane moving up)
    ctx.moveTo(cx + 4, cy + roadHalf + 6);
    ctx.lineTo(cx + roadHalf - 6, cy + roadHalf + 6);
    // West incoming (left-bottom lane moving right)
    ctx.moveTo(cx - roadHalf - 6, cy + 4);
    ctx.lineTo(cx - roadHalf - 6, cy + roadHalf - 6);
    // East incoming (right-top lane moving left)
    ctx.moveTo(cx + roadHalf + 6, cy - roadHalf + 6);
    ctx.lineTo(cx + roadHalf + 6, cy - 4);
    ctx.stroke();

    // Draw vehicles per approach
    const drawVehicleRect = (x: number, y: number, w: number, h: number, color: string, isWaiting: boolean) => {
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.roundRect(x - w / 2, y - h / 2, w, h, 4);
      ctx.fill();
      if (isWaiting) {
        ctx.strokeStyle = '#EF4444';
        ctx.lineWidth = 2;
        ctx.stroke();
      }
    };

    // North (pos 0 -> 100 maps y: 12 -> cy - roadHalf - 10, 100 -> 180 maps across box)
    const northDist = cy - roadHalf - 16;
    for (const v of simState.approaches.North.vehicles) {
      const y =
        v.position <= 100
          ? 12 + (v.position / 100) * northDist
          : cy - roadHalf + ((v.position - 100) / 80) * (roadHalf * 2 + 120);
      const len = v.class === 'bus' || v.class === 'truck' ? 24 : 18;
      drawVehicleRect(cx - roadHalf * 0.5, y, 12, len, CLASS_COLOR[v.class] || '#38BDF8', v.is_waiting);
    }

    // South (pos 0 -> 100 maps y: H-12 -> cy + roadHalf + 10)
    const southDist = H - 16 - (cy + roadHalf);
    for (const v of simState.approaches.South.vehicles) {
      const y =
        v.position <= 100
          ? H - 12 - (v.position / 100) * southDist
          : cy + roadHalf - ((v.position - 100) / 80) * (roadHalf * 2 + 120);
      const len = v.class === 'bus' || v.class === 'truck' ? 24 : 18;
      drawVehicleRect(cx + roadHalf * 0.5, y, 12, len, CLASS_COLOR[v.class] || '#38BDF8', v.is_waiting);
    }

    // West (pos 0 -> 100 maps x: 12 -> cx - roadHalf - 10)
    const westDist = cx - roadHalf - 16;
    for (const v of simState.approaches.West.vehicles) {
      const x =
        v.position <= 100
          ? 12 + (v.position / 100) * westDist
          : cx - roadHalf + ((v.position - 100) / 80) * (roadHalf * 2 + 140);
      const len = v.class === 'bus' || v.class === 'truck' ? 24 : 18;
      drawVehicleRect(x, cy + roadHalf * 0.5, len, 12, CLASS_COLOR[v.class] || '#38BDF8', v.is_waiting);
    }

    // East (pos 0 -> 100 maps x: W-12 -> cx + roadHalf + 10)
    const eastDist = W - 16 - (cx + roadHalf);
    for (const v of simState.approaches.East.vehicles) {
      const x =
        v.position <= 100
          ? W - 12 - (v.position / 100) * eastDist
          : cx + roadHalf - ((v.position - 100) / 80) * (roadHalf * 2 + 140);
      const len = v.class === 'bus' || v.class === 'truck' ? 24 : 18;
      drawVehicleRect(x, cy - roadHalf * 0.5, len, 12, CLASS_COLOR[v.class] || '#38BDF8', v.is_waiting);
    }

    // Draw Signal Heads & Labels
    const signalPositions: Record<ApproachName, { x: number; y: number }> = {
      North: { x: cx - roadHalf - 56, y: cy - roadHalf - 56 },
      East: { x: cx + roadHalf + 56, y: cy - roadHalf - 56 },
      South: { x: cx + roadHalf + 56, y: cy + roadHalf + 56 },
      West: { x: cx - roadHalf - 56, y: cy + roadHalf + 56 },
    };

    for (const a of APPROACHES) {
      const pos = signalPositions[a];
      const ap = simState.approaches[a];
      const light = ap.light;
      const color = light === 'GREEN' ? '#22C55E' : light === 'YELLOW' ? '#F59E0B' : '#EF4444';

      ctx.fillStyle = '#131C2E';
      ctx.strokeStyle = '#334155';
      ctx.lineWidth = 1.5;
      ctx.beginPath();
      ctx.roundRect(pos.x - 46, pos.y - 26, 92, 52, 8);
      ctx.fill();
      ctx.stroke();

      // Light lamp circle
      ctx.fillStyle = color;
      ctx.beginPath();
      ctx.arc(pos.x - 26, pos.y - 4, 8, 0, Math.PI * 2);
      ctx.fill();

      // Label
      ctx.fillStyle = '#F8FAFC';
      ctx.font = '600 12px "Plus Jakarta Sans", sans-serif';
      ctx.fillText(a, pos.x - 10, pos.y - 8);

      ctx.fillStyle = '#94A3B8';
      ctx.font = '500 11px "JetBrains Mono", monospace';
      ctx.fillText(`Q:${ap.queue_length} V:${ap.vehicle_count}`, pos.x - 34, pos.y + 16);
    }

    // Center Phase Countdown Badge
    const sig = simState.signal;
    ctx.fillStyle = '#0B1120';
    ctx.strokeStyle = '#334155';
    ctx.beginPath();
    ctx.roundRect(cx - 52, cy - 24, 104, 48, 8);
    ctx.fill();
    ctx.stroke();

    ctx.fillStyle = sig.phase_state === 'GREEN' ? '#34D399' : sig.phase_state === 'YELLOW' ? '#FBBF24' : '#F87171';
    ctx.font = '600 11px "JetBrains Mono", monospace';
    ctx.textAlign = 'center';
    const badgeTop = sig.phase_state === 'ALL_RED' && sig.next_approach ? `NEXT: ${sig.next_approach.toUpperCase()}` : sig.active_approach.toUpperCase();
    ctx.fillText(badgeTop, cx, cy - 4);
    ctx.fillStyle = '#F8FAFC';
    ctx.font = '600 13px "JetBrains Mono", monospace';
    ctx.fillText(`${sig.phase_state} ${sig.remaining_in_state_sec.toFixed(1)}s`, cx, cy + 14);
    ctx.textAlign = 'left';
  }, [simState]);

  async function simPost(action: string, payload?: Record<string, unknown>) {
    await fetch(`/api/sim/${action}`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload || {}),
    });
    await onRefreshSim();
  }

  async function handleScenarioChange(nextScenario: 'light' | 'moderate' | 'heavy' | 'asymmetric') {
    setScenario(nextScenario);
    await simPost('reset', { scenario: nextScenario, seed: seedInput });
  }

  async function handleRateChange(approach: ApproachName, value: number) {
    const next = { ...rates, [approach]: value };
    setRates(next);
    await simPost('config', { arrival_rates: next });
  }

  const running = Boolean(simState?.sim_running);

  return (
    <div className="space-y-6">
      {/* Clear distinction notice */}
      <div className="rounded-xl border border-slate-800 bg-[#131C2E] px-4 py-3 flex flex-wrap items-center justify-between gap-3">
        <div className="text-xs text-slate-300">
          <span className="font-semibold text-amber-300">Simulated Intersection Environment</span>
          <span aria-hidden="true" className="mx-2 text-slate-600">·</span>
          <span>Stochastic arrival stream (Seed {simState?.seed ?? seedInput}) isolated from real CV camera detections.</span>
        </div>
        <div className="flex items-center gap-2 text-xs font-mono-num text-slate-300">
          <span>Sim Time: {formatSeconds(simState?.sim_time_sec ?? 0)}</span>
          <span aria-hidden="true" className="text-slate-600">·</span>
          <span>Served: {simState?.total_served ?? 0}</span>
          <span aria-hidden="true" className="text-slate-600">·</span>
          <span>Avg Wait: {(simState?.avg_wait_sec ?? 0).toFixed(1)}s</span>
        </div>
      </div>

      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
        {/* Canvas */}
        <section className="xl:col-span-7 rounded-xl border border-slate-800 bg-[#131C2E] overflow-hidden">
          <div className="border-b border-slate-800 px-4 py-3 flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-sm font-semibold text-slate-100">Four-Way Intersection Visualization</h2>
            <div className="flex items-center gap-2">
              {!running ? (
                <button
                  type="button"
                  onClick={() => simPost('start')}
                  className="flex items-center gap-1.5 rounded-lg bg-sky-500 px-3.5 py-1.5 text-xs font-semibold text-slate-950 hover:bg-sky-400 whitespace-nowrap"
                >
                  <Play className="h-3.5 w-3.5" />
                  Start Simulation
                </button>
              ) : (
                <button
                  type="button"
                  onClick={() => simPost('pause')}
                  className="flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3.5 py-1.5 text-xs font-medium text-slate-100 hover:bg-slate-700 whitespace-nowrap"
                >
                  <Pause className="h-3.5 w-3.5" />
                  Pause
                </button>
              )}
              <button
                type="button"
                onClick={() => simPost('step', { steps: 4 })}
                className="flex items-center gap-1.5 rounded-lg border border-slate-700 bg-[#0B1120] px-3 py-1.5 text-xs font-medium text-slate-300 hover:text-white whitespace-nowrap"
              >
                <StepForward className="h-3.5 w-3.5" />
                Step +2s
              </button>
              <button
                type="button"
                onClick={() => simPost('reset', { seed: seedInput, scenario })}
                className="flex items-center gap-1.5 rounded-lg border border-slate-700 bg-[#0B1120] px-3 py-1.5 text-xs font-medium text-slate-300 hover:text-white whitespace-nowrap"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                Reset
              </button>
            </div>
          </div>

          <div className="p-4 flex justify-center bg-[#0B1120]">
            <canvas
              ref={canvasRef}
              width={640}
              height={460}
              data-testid="intersection-canvas"
              className="w-full max-w-[640px] rounded-lg border border-slate-800"
            />
          </div>

          <div className="border-t border-slate-800 px-4 py-2.5 flex flex-wrap items-center justify-between gap-2 text-xs text-slate-400">
            <div className="flex items-center gap-4">
              <span className="flex items-center gap-1.5"><span className="inline-block h-2.5 w-2.5 rounded-sm bg-[#38BDF8]" />Car</span>
              <span className="flex items-center gap-1.5"><span className="inline-block h-2.5 w-2.5 rounded-sm bg-[#FBBF24]" />Truck</span>
              <span className="flex items-center gap-1.5"><span className="inline-block h-2.5 w-2.5 rounded-sm bg-[#34D399]" />Bus</span>
              <span className="flex items-center gap-1.5"><span className="inline-block h-2.5 w-2.5 rounded-sm bg-[#F472B6]" />Motorcycle</span>
            </div>
            <span>Red outline = queued at stop bar</span>
          </div>
        </section>

        {/* Controls */}
        <aside className="xl:col-span-5 space-y-4">
          <div className="rounded-xl border border-slate-800 bg-[#131C2E] p-4 space-y-4">
            <div className="flex items-center justify-between gap-2">
              <h2 className="text-sm font-semibold text-slate-100">Control Mode & Scenario</h2>
              <div className="flex items-center gap-1 rounded-lg bg-[#0B1120] p-1 border border-slate-800">
                {(['fixed', 'adaptive'] as SignalMode[]).map((m) => (
                  <button
                    key={m}
                    type="button"
                    onClick={() => simPost('config', { mode: m })}
                    className={`rounded-md px-2.5 py-1 text-xs font-medium whitespace-nowrap ${
                      simState?.signal.mode === m ? 'bg-sky-500 text-slate-950' : 'text-slate-400 hover:text-white'
                    }`}
                  >
                    {m === 'fixed' ? 'Fixed-Time' : 'AI Adaptive'}
                  </button>
                ))}
              </div>
            </div>

            <div className="grid grid-cols-4 gap-1.5">
              {(['light', 'moderate', 'heavy', 'asymmetric'] as const).map((sc) => (
                <button
                  key={sc}
                  type="button"
                  onClick={() => handleScenarioChange(sc)}
                  className={`rounded-lg border px-2 py-1.5 text-xs font-medium capitalize transition-colors ${
                    scenario === sc
                      ? 'border-sky-500 bg-sky-500/15 text-sky-300'
                      : 'border-slate-700 bg-[#0B1120] text-slate-300 hover:text-white'
                  }`}
                >
                  {sc}
                </button>
              ))}
            </div>

            <div className="flex items-center justify-between gap-3 pt-1">
              <label className="text-xs text-slate-300" htmlFor="sim-seed">Reproducible Seed</label>
              <div className="flex items-center gap-2">
                <input
                  id="sim-seed"
                  type="number"
                  value={seedInput}
                  onChange={(e) => setSeedInput(Number(e.target.value) || 42)}
                  className="w-24 rounded-lg border border-slate-700 bg-[#0B1120] px-2.5 py-1 text-xs font-mono-num text-slate-100"
                />
                <button
                  type="button"
                  onClick={() => simPost('reset', { seed: seedInput, scenario })}
                  className="rounded-lg border border-slate-700 bg-slate-800 px-2.5 py-1 text-xs text-slate-200 hover:bg-slate-700"
                >
                  Apply
                </button>
              </div>
            </div>

            <div className="border-t border-slate-800 pt-3 space-y-2.5">
              <div className="text-xs font-medium text-slate-300">Approach Arrival Rates (veh/min)</div>
              {APPROACHES.map((a) => (
                <div key={a} className="space-y-1">
                  <div className="flex items-center justify-between text-xs">
                    <span className="text-slate-300">{a}</span>
                    <span className="font-mono-num text-slate-200">{rates[a].toFixed(0)} veh/min</span>
                  </div>
                  <input
                    type="range"
                    min={0}
                    max={40}
                    step={1}
                    value={rates[a]}
                    aria-label={`${a} arrival rate`}
                    onChange={(e) => handleRateChange(a, Number(e.target.value))}
                    className="w-full accent-sky-500"
                  />
                </div>
              ))}
            </div>

            <div className="border-t border-slate-800 pt-3">
              <div className="text-xs font-medium text-slate-300 mb-2">Manual Safe Phase Override (Yellow + All-Red Clearance)</div>
              <div className="grid grid-cols-4 gap-2">
                {APPROACHES.map((a) => (
                  <button
                    key={a}
                    type="button"
                    onClick={() => simPost('config', { force_approach: a })}
                    className="rounded-lg border border-slate-700 bg-[#0B1120] py-1.5 text-xs font-medium text-slate-200 hover:border-sky-500 hover:text-sky-300"
                  >
                    {a}
                  </button>
                ))}
              </div>
            </div>

            <div className="rounded-lg border border-slate-800 bg-[#0B1120] p-3 text-xs text-slate-400">
              <span className="font-medium text-slate-200">Decision Log: </span>
              {simState?.signal.decision_reason ?? 'Ready'}
            </div>
          </div>

          <div className="rounded-xl border border-slate-800 bg-[#131C2E] overflow-hidden">
            <table className="w-full text-left text-xs">
              <thead className="border-b border-slate-800 bg-[#0B1120]/60 text-slate-400">
                <tr>
                  <th className="px-3 py-2 font-medium">Approach</th>
                  <th className="px-2 py-2 font-medium">Signal</th>
                  <th className="px-2 py-2 font-medium text-right">Queue</th>
                  <th className="px-2 py-2 font-medium text-right">Avg Wait</th>
                  <th className="px-3 py-2 font-medium text-right">Score</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-800/70">
                {APPROACHES.map((a) => {
                  const ap = simState?.approaches[a];
                  return (
                    <tr key={a}>
                      <td className="px-3 py-2 font-medium text-slate-200">{a}</td>
                      <td className={`px-2 py-2 font-mono-num font-semibold ${signalTextColor(ap?.light ?? 'RED')}`}>
                        {ap?.light ?? 'RED'}
                      </td>
                      <td className="px-2 py-2 text-right font-mono-num text-slate-200">{ap?.queue_length ?? 0}</td>
                      <td className="px-2 py-2 text-right font-mono-num text-slate-200">{(ap?.avg_wait_sec ?? 0).toFixed(1)}s</td>
                      <td className="px-3 py-2 text-right font-mono-num text-slate-300">{(ap?.demand_score ?? 0).toFixed(1)}</td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </aside>
      </div>
    </div>
  );
};
