import React, { useEffect, useState } from 'react';
import { BookOpen, Check, Save } from 'lucide-react';
import type { EngineSettings } from '../types/traffic';

interface SettingsDocsViewProps {
  settings: EngineSettings | null;
  onRefreshSettings: () => Promise<void>;
}

export const SettingsDocsView: React.FC<SettingsDocsViewProps> = ({ settings, onRefreshSettings }) => {
  const [form, setForm] = useState<EngineSettings>({
    confidence_threshold: 0.25,
    inference_resolution: 640,
    frame_skip: 1,
    device: 'auto',
    cuda_available: false,
    signal_mode: 'adaptive',
    min_green_sec: 10,
    max_green_sec: 60,
    yellow_sec: 3,
    all_red_sec: 2,
    fixed_green_sec: 25,
    max_wait_threshold_sec: 75,
    lane_capacity_vehicles: 8,
    moderate_density_threshold: 0.25,
    heavy_density_threshold: 0.55,
    severe_density_threshold: 0.8,
  });
  const [savedMsg, setSavedMsg] = useState<string | null>(null);
  const [docTab, setDocTab] = useState<'technical' | 'arabic' | 'license'>('technical');
  const [docContent, setDocContent] = useState<string>('Loading documentation...');

  useEffect(() => {
    if (settings) {
      setForm(settings);
    }
  }, [settings]);

  useEffect(() => {
    let active = true;
    fetch(`/api/docs/${docTab}`)
      .then((r) => r.json())
      .then((d) => {
        if (active) setDocContent(d.content || 'Documentation not available.');
      })
      .catch(() => {
        if (active) setDocContent('Failed to load documentation.');
      });
    return () => {
      active = false;
    };
  }, [docTab]);

  async function handleSave(e: React.FormEvent) {
    e.preventDefault();
    setSavedMsg(null);
    const res = await fetch('/api/cv/settings', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(form),
    });
    if (res.ok) {
      setSavedMsg('Settings saved and applied to CV & Signal engines.');
      await onRefreshSettings();
    }
  }

  return (
    <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
      {/* Configuration Form */}
      <form onSubmit={handleSave} className="xl:col-span-5 rounded-xl border border-slate-800 bg-[#131C2E] p-5 space-y-5">
        <div>
          <h2 className="text-sm font-semibold text-slate-100">Computer Vision & Signal Parameters</h2>
          <p className="text-xs text-slate-400 mt-0.5">Live parameters applied to YOLO inference and the Signal FSM</p>
        </div>

        <div className="space-y-3">
          <div>
            <div className="flex justify-between text-xs mb-1">
              <label htmlFor="cfg-conf" className="text-slate-300">Detection Confidence Threshold</label>
              <span className="font-mono-num text-slate-200">{form.confidence_threshold.toFixed(2)}</span>
            </div>
            <input
              id="cfg-conf"
              type="range"
              min={0.1}
              max={0.85}
              step={0.05}
              value={form.confidence_threshold}
              onChange={(e) => setForm({ ...form, confidence_threshold: Number(e.target.value) })}
              className="w-full accent-sky-500"
            />
          </div>

          <div className="grid grid-cols-3 gap-3">
            <div>
              <label htmlFor="cfg-res" className="block text-xs text-slate-300 mb-1">Inference Size</label>
              <select
                id="cfg-res"
                value={form.inference_resolution}
                onChange={(e) => setForm({ ...form, inference_resolution: Number(e.target.value) })}
                className="w-full rounded-lg border border-slate-700 bg-[#0B1120] px-2.5 py-1.5 text-xs font-mono-num text-slate-100"
              >
                <option value={320}>320 px</option>
                <option value={480}>480 px</option>
                <option value={640}>640 px</option>
                <option value={960}>960 px</option>
              </select>
            </div>

            <div>
              <label htmlFor="cfg-skip" className="block text-xs text-slate-300 mb-1">Frame Skip</label>
              <input
                id="cfg-skip"
                type="number"
                min={1}
                max={10}
                value={form.frame_skip}
                onChange={(e) => setForm({ ...form, frame_skip: Number(e.target.value) || 1 })}
                className="w-full rounded-lg border border-slate-700 bg-[#0B1120] px-2.5 py-1.5 text-xs font-mono-num text-slate-100"
              />
            </div>

            <div>
              <label htmlFor="cfg-dev" className="block text-xs text-slate-300 mb-1">Hardware</label>
              <select
                id="cfg-dev"
                value={form.device}
                onChange={(e) => setForm({ ...form, device: e.target.value })}
                className="w-full rounded-lg border border-slate-700 bg-[#0B1120] px-2.5 py-1.5 text-xs text-slate-100"
              >
                <option value="auto">Auto ({form.cuda_available ? 'CUDA' : 'CPU'})</option>
                <option value="cpu">CPU</option>
                {form.cuda_available && <option value="cuda">CUDA GPU</option>}
              </select>
            </div>
          </div>
        </div>

        <div className="border-t border-slate-800 pt-4 space-y-3">
          <div className="text-xs font-medium text-slate-300">Traffic Signal FSM Timings (seconds)</div>
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-3">
            <NumField label="Min Green (s)" id="cfg-ming" value={form.min_green_sec} onChange={(v) => setForm({ ...form, min_green_sec: v })} />
            <NumField label="Max Green (s)" id="cfg-maxg" value={form.max_green_sec} onChange={(v) => setForm({ ...form, max_green_sec: v })} />
            <NumField label="Yellow (s)" id="cfg-yel" value={form.yellow_sec} onChange={(v) => setForm({ ...form, yellow_sec: v })} />
            <NumField label="All-Red (s)" id="cfg-ar" value={form.all_red_sec} onChange={(v) => setForm({ ...form, all_red_sec: v })} />
            <NumField label="Fixed Green (s)" id="cfg-fg" value={form.fixed_green_sec} onChange={(v) => setForm({ ...form, fixed_green_sec: v })} />
            <NumField label="Max Wait (s)" id="cfg-mw" value={form.max_wait_threshold_sec} onChange={(v) => setForm({ ...form, max_wait_threshold_sec: v })} />
          </div>
        </div>

        <div className="border-t border-slate-800 pt-4 space-y-3">
          <div className="text-xs font-medium text-slate-300">Congestion Thresholds (Image-Space Ratio)</div>
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
            <NumField
              label="Lane Cap"
              id="cfg-cap"
              value={form.lane_capacity_vehicles ?? 8}
              onChange={(v) => setForm({ ...form, lane_capacity_vehicles: v })}
            />
            <NumField
              label="Moderate"
              id="cfg-mod"
              step={0.05}
              value={form.moderate_density_threshold ?? 0.25}
              onChange={(v) => setForm({ ...form, moderate_density_threshold: v })}
            />
            <NumField
              label="Heavy"
              id="cfg-hvy"
              step={0.05}
              value={form.heavy_density_threshold ?? 0.55}
              onChange={(v) => setForm({ ...form, heavy_density_threshold: v })}
            />
            <NumField
              label="Severe"
              id="cfg-sev"
              step={0.05}
              value={form.severe_density_threshold ?? 0.8}
              onChange={(v) => setForm({ ...form, severe_density_threshold: v })}
            />
          </div>
        </div>

        <div className="flex items-center justify-between gap-3 pt-2">
          <button
            type="submit"
            className="flex items-center gap-1.5 rounded-lg bg-sky-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-sky-400"
          >
            <Save className="h-3.5 w-3.5" />
            Apply Settings
          </button>
          {savedMsg && (
            <span className="flex items-center gap-1 text-xs text-emerald-400">
              <Check className="h-3.5 w-3.5" />
              {savedMsg}
            </span>
          )}
        </div>
      </form>

      {/* University Engineering Documentation & Arabic Presentation Guide */}
      <section className="xl:col-span-7 rounded-xl border border-slate-800 bg-[#131C2E] overflow-hidden">
        <div className="border-b border-slate-800 px-5 py-3 flex flex-wrap items-center justify-between gap-3">
          <div className="flex items-center gap-2 text-sm font-semibold text-slate-100">
            <BookOpen className="h-4 w-4 text-sky-400" />
            Project Documentation & Defense Guide
          </div>
          <div className="flex items-center gap-1 rounded-lg bg-[#0B1120] p-1 border border-slate-800">
            <button
              type="button"
              onClick={() => setDocTab('technical')}
              className={`rounded-md px-3 py-1 text-xs font-medium whitespace-nowrap ${
                docTab === 'technical' ? 'bg-sky-500 text-slate-950' : 'text-slate-300 hover:text-white'
              }`}
            >
              Technical Report (EN)
            </button>
            <button
              type="button"
              onClick={() => setDocTab('arabic')}
              className={`rounded-md px-3 py-1 text-xs font-medium whitespace-nowrap ${
                docTab === 'arabic' ? 'bg-sky-500 text-slate-950' : 'text-slate-300 hover:text-white'
              }`}
            >
              Arabic Defense Guide (AR)
            </button>
            <button
              type="button"
              onClick={() => setDocTab('license')}
              className={`rounded-md px-3 py-1 text-xs font-medium whitespace-nowrap ${
                docTab === 'license' ? 'bg-sky-500 text-slate-950' : 'text-slate-300 hover:text-white'
              }`}
            >
              Video License
            </button>
          </div>
        </div>

        <div
          dir={docTab === 'arabic' ? 'rtl' : 'ltr'}
          className="p-5 max-h-[620px] overflow-y-auto whitespace-pre-wrap text-xs leading-relaxed text-slate-300 font-sans"
        >
          {docContent}
        </div>
      </section>
    </div>
  );
};

const NumField: React.FC<{ label: string; id: string; value: number; step?: number; onChange: (v: number) => void }> = ({
  label,
  id,
  value,
  step = 1,
  onChange,
}) => (
  <div>
    <label htmlFor={id} className="block text-xs text-slate-300 mb-1">
      {label}
    </label>
    <input
      id={id}
      type="number"
      step={step}
      value={value}
      onChange={(e) => onChange(Number(e.target.value) || 0)}
      className="w-full rounded-lg border border-slate-700 bg-[#0B1120] px-2.5 py-1.5 text-xs font-mono-num text-slate-100"
    />
  </div>
);
