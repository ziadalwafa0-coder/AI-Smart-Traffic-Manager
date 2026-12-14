import { useCallback, useEffect, useRef, useState } from 'react';
import { Activity, BarChart3, Cpu, GitCompare, Settings, TrafficCone } from 'lucide-react';
import { AnalyticsView } from './components/AnalyticsView';
import { BenchmarkView } from './components/BenchmarkView';
import { IntersectionView } from './components/IntersectionView';
import { MonitoringView } from './components/MonitoringView';
import { SettingsDocsView } from './components/SettingsDocsView';
import type {
  BenchmarkResult,
  CvTelemetry,
  EngineSettings,
  RoiConfig,
  SimulationState,
} from './types/traffic';

type TabKey = 'monitoring' | 'intersection' | 'analytics' | 'benchmark' | 'settings';

const NAV_ITEMS: { key: TabKey; label: string; icon: typeof Activity }[] = [
  { key: 'monitoring', label: 'Live Monitoring', icon: Activity },
  { key: 'intersection', label: 'Intersection Control', icon: TrafficCone },
  { key: 'analytics', label: 'Analytics', icon: BarChart3 },
  { key: 'benchmark', label: 'Benchmarking', icon: GitCompare },
  { key: 'settings', label: 'Settings & Docs', icon: Settings },
];

export default function App() {
  const [activeTab, setActiveTab] = useState<TabKey>('monitoring');
  const [telemetry, setTelemetry] = useState<CvTelemetry | null>(null);
  const [roiConfig, setRoiConfig] = useState<RoiConfig | null>(null);
  const [simState, setSimState] = useState<SimulationState | null>(null);
  const [benchmark, setBenchmark] = useState<BenchmarkResult | null>(null);
  const [settings, setSettings] = useState<EngineSettings | null>(null);
  const lastTelemetrySeqRef = useRef<number>(0);

  const applyTelemetry = useCallback((next: CvTelemetry) => {
    const seq = next.telemetry_seq ?? 0;
    if (seq > 0 && seq < lastTelemetrySeqRef.current) {
      return;
    }
    if (seq > 0) {
      lastTelemetrySeqRef.current = seq;
    }
    setTelemetry(next);
  }, []);

  const refreshTelemetry = useCallback(async () => {
    try {
      const res = await fetch('/api/cv/telemetry', { cache: 'no-store' });
      if (res.ok) applyTelemetry(await res.json());
    } catch {
      // ignore transient startup poll
    }
  }, [applyTelemetry]);

  const refreshRoi = useCallback(async () => {
    try {
      const res = await fetch('/api/cv/roi');
      if (res.ok) setRoiConfig(await res.json());
    } catch {
      // ignore
    }
  }, []);

  const refreshSim = useCallback(async () => {
    try {
      const res = await fetch('/api/sim/state');
      if (res.ok) setSimState(await res.json());
    } catch {
      // ignore
    }
  }, []);

  const refreshSettings = useCallback(async () => {
    try {
      const res = await fetch('/api/cv/settings');
      if (res.ok) setSettings(await res.json());
    } catch {
      // ignore
    }
  }, []);

  const handleRunBenchmark = useCallback(
    async (params: { scenario: string; seed: number; duration_sec: number; fixed_green_sec: number }) => {
      const res = await fetch('/api/benchmark/run', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(params),
      });
      if (res.ok) {
        setBenchmark(await res.json());
      }
    },
    [],
  );

  useEffect(() => {
    refreshTelemetry();
    refreshRoi();
    refreshSim();
    refreshSettings();
  }, [refreshTelemetry, refreshRoi, refreshSim, refreshSettings]);

  // Atomic real-time telemetry updates via SSE keep KPI cards, video overlay, and signal cards synchronized
  useEffect(() => {
    const es = new EventSource('/api/cv/events');
    es.onmessage = (evt) => {
      try {
        const parsed = JSON.parse(evt.data) as CvTelemetry;
        applyTelemetry(parsed);
      } catch {
        // ignore malformed event
      }
    };
    return () => {
      es.close();
    };
  }, [applyTelemetry]);

  useEffect(() => {
    const interval = telemetry?.cv_running ? 2000 : 4000;
    const id = window.setInterval(refreshTelemetry, interval);
    return () => window.clearInterval(id);
  }, [telemetry?.cv_running, refreshTelemetry]);

  const currentNav = NAV_ITEMS.find((n) => n.key === activeTab)!;

  return (
    <div className="min-h-screen bg-[#0B1120] text-slate-100 flex flex-col lg:flex-row">
      {/* Sidebar Navigation */}
      <aside className="lg:w-64 shrink-0 border-b lg:border-b-0 lg:border-r border-slate-800 bg-[#0F172A] flex flex-col justify-between">
        <div>
          <div className="px-5 py-4 border-b border-slate-800">
            <div className="flex items-center gap-2.5">
              <Cpu className="h-5 w-5 text-sky-400 shrink-0" />
              <span className="text-base font-bold tracking-tight text-slate-100 whitespace-nowrap">
                Smart Traffic Control
              </span>
            </div>
            <p className="mt-1 text-xs text-slate-400">Computer Vision & Adaptive Signal Lab</p>
          </div>

          <nav aria-label="Primary Navigation" className="p-3 flex lg:flex-col gap-1 overflow-x-auto">
            {NAV_ITEMS.map(({ key, label, icon: Icon }) => {
              const isActive = activeTab === key;
              return (
                <button
                  key={key}
                  type="button"
                  onClick={() => setActiveTab(key)}
                  className={`flex items-center gap-2.5 rounded-lg px-3 py-2.5 text-xs font-medium transition-colors whitespace-nowrap shrink-0 text-left ${
                    isActive
                      ? 'bg-sky-500/15 text-sky-300 border border-sky-500/30'
                      : 'text-slate-300 hover:bg-slate-800/60 hover:text-white border border-transparent'
                  }`}
                >
                  <Icon className="h-4 w-4 shrink-0" />
                  <span>{label}</span>
                </button>
              );
            })}
          </nav>
        </div>

        <div className="hidden lg:block p-4 border-t border-slate-800 text-xs text-slate-400 space-y-1">
          <div className="flex justify-between">
            <span>Detector</span>
            <span className="font-mono-num text-slate-300">{telemetry?.model?.split('/').pop() ?? 'yolo11n.pt'}</span>
          </div>
          <div className="flex justify-between">
            <span>Tracker</span>
            <span className="font-mono-num text-slate-300">ByteTrack</span>
          </div>
          <div className="flex justify-between">
            <span>Compute</span>
            <span className="font-mono-num text-slate-300">{(telemetry?.device ?? 'cpu').toUpperCase()}</span>
          </div>
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex-1 min-w-0 flex flex-col">
        <header className="border-b border-slate-800 bg-[#0F172A]/80 px-4 sm:px-6 py-3.5 flex items-center justify-between gap-4">
          <h1 className="text-base font-semibold text-slate-100 whitespace-nowrap shrink-0">
            {currentNav.label}
          </h1>

          <div className="flex items-center gap-3 text-xs text-slate-400 whitespace-nowrap shrink-0">
            <span>
              CV:{' '}
              <strong className={telemetry?.cv_running ? 'text-emerald-400 font-medium' : 'text-slate-300 font-medium'}>
                {telemetry?.cv_running ? (telemetry.cv_paused ? 'Paused' : 'Running') : 'Standby'}
              </strong>
            </span>
            <span aria-hidden="true" className="hidden sm:inline text-slate-700">·</span>
            <span className="hidden sm:inline">
              Signal:{' '}
              <strong className="text-sky-300 font-medium">
                {(telemetry?.signal?.mode ?? 'adaptive') === 'adaptive' ? 'AI Adaptive' : 'Fixed-Time'}
              </strong>
            </span>
          </div>
        </header>

        <main className="flex-1 p-6 max-w-[1440px] w-full mx-auto">
          {activeTab === 'monitoring' && (
            <MonitoringView
              telemetry={telemetry}
              roiConfig={roiConfig}
              onRefreshTelemetry={refreshTelemetry}
              onRefreshRoi={refreshRoi}
            />
          )}
          {activeTab === 'intersection' && (
            <IntersectionView simState={simState} onRefreshSim={refreshSim} />
          )}
          {activeTab === 'analytics' && <AnalyticsView telemetry={telemetry} />}
          {activeTab === 'benchmark' && (
            <BenchmarkView benchmark={benchmark} onRunBenchmark={handleRunBenchmark} />
          )}
          {activeTab === 'settings' && (
            <SettingsDocsView settings={settings} onRefreshSettings={refreshSettings} />
          )}
        </main>
      </div>
    </div>
  );
}
