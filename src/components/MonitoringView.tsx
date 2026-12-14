import React, { useEffect, useRef, useState } from 'react';
import {
  Camera,
  Download,
  Film,
  Pause,
  Play,
  Radio,
  RotateCcw,
  Sliders,
  Square,
  Upload,
} from 'lucide-react';
import type { ApproachName, CvTelemetry, RoiConfig, SignalMode } from '../types/traffic';
import {
  congestionTextColor,
  formatSeconds,
  formatSignalPhaseDisplay,
  signalTextColor,
  validateRoiConfig,
  validateVideoSourceInput,
} from '../utils/trafficMetrics';

interface MonitoringViewProps {
  telemetry: CvTelemetry | null;
  roiConfig: RoiConfig | null;
  onRefreshTelemetry: () => Promise<void>;
  onRefreshRoi: () => Promise<void>;
}

type SourceType = 'demo' | 'upload' | 'webcam' | 'stream';

const APPROACH_LIST: ApproachName[] = ['North', 'East', 'South', 'West'];

const ROI_PRESETS: Record<'intersection' | 'highway' | 'roundabout', RoiConfig> = {
  intersection: {
    video_width: 960,
    video_height: 540,
    description: 'Four-way intersection ROIs (Demo intersection)',
    approaches: {
      North: { color: '#38BDF8', polygon: [[410, 210], [740, 210], [740, 292], [410, 292]], counting_line: [[575, 212], [575, 290]], entry_direction: [-1, 0] },
      South: { color: '#34D399', polygon: [[275, 295], [740, 295], [740, 530], [275, 530]], counting_line: [[310, 395], [715, 395]], entry_direction: [0, -1] },
      East: { color: '#FBBF24', polygon: [[745, 220], [955, 220], [955, 365], [745, 365]], counting_line: [[820, 225], [820, 360]], entry_direction: [-1, 0] },
      West: { color: '#F472B6', polygon: [[5, 245], [270, 245], [270, 385], [5, 385]], counting_line: [[155, 248], [155, 382]], entry_direction: [1, 0] },
    },
  },
  roundabout: {
    video_width: 960,
    video_height: 540,
    description: 'Urban roundabout preset (excludes central monument & foreground crosswalk)',
    approaches: {
      North: { color: '#38BDF8', polygon: [[295, 210], [670, 210], [670, 272], [295, 272]], counting_line: [[465, 214], [465, 270]], entry_direction: [-1, 0] },
      South: { color: '#34D399', polygon: [[260, 278], [670, 278], [670, 415], [260, 415]], counting_line: [[290, 345], [645, 345]], entry_direction: [-1, 0] },
      East: { color: '#FBBF24', polygon: [[675, 225], [950, 225], [950, 395], [675, 395]], counting_line: [[785, 232], [785, 388]], entry_direction: [-1, 0] },
      West: { color: '#F472B6', polygon: [[90, 240], [285, 240], [285, 395], [90, 395]], counting_line: [[195, 245], [195, 390]], entry_direction: [1, 0] },
    },
  },
  highway: {
    video_width: 960,
    video_height: 540,
    description: 'Multi-lane highway preset covering full roadway carriageways',
    approaches: {
      North: { color: '#38BDF8', polygon: [[70, 95], [470, 95], [470, 305], [70, 305]], counting_line: [[85, 220], [455, 220]], entry_direction: [0, 1] },
      South: { color: '#34D399', polygon: [[70, 310], [470, 310], [470, 520], [70, 520]], counting_line: [[85, 405], [455, 405]], entry_direction: [0, 1] },
      East: { color: '#FBBF24', polygon: [[490, 95], [890, 95], [890, 305], [490, 305]], counting_line: [[505, 220], [875, 220]], entry_direction: [0, -1] },
      West: { color: '#F472B6', polygon: [[490, 310], [890, 310], [890, 520], [490, 520]], counting_line: [[505, 405], [875, 405]], entry_direction: [0, -1] },
    },
  },
};

export const MonitoringView: React.FC<MonitoringViewProps> = ({
  telemetry,
  roiConfig,
  onRefreshTelemetry,
  onRefreshRoi,
}) => {
  const [sourceType, setSourceType] = useState<SourceType>('demo');
  const [webcamIndex, setWebcamIndex] = useState('0');
  const [streamUrl, setStreamUrl] = useState('');
  const [uploadedPath, setUploadedPath] = useState('');
  const [uploadedName, setUploadedName] = useState('');
  const [loopVideo, setLoopVideo] = useState(true);
  const [actionError, setActionError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [uploadState, setUploadState] = useState<{
    filename: string;
    loadedBytes: number;
    totalBytes: number;
    percent: number;
    phase: 'uploading' | 'validating' | 'starting';
  } | null>(null);

  const [frameUrl, setFrameUrl] = useState('/api/cv/frame?t=0');
  const [streamSession, setStreamSession] = useState(1);
  const [editRoiMode, setEditRoiMode] = useState(false);
  const [selectedApproach, setSelectedApproach] = useState<ApproachName>('North');
  const [draftRoi, setDraftRoi] = useState<RoiConfig | null>(null);
  const [dragTarget, setDragTarget] = useState<{ kind: 'poly' | 'line'; index: number } | null>(null);
  const [roiStatusMsg, setRoiStatusMsg] = useState<string | null>(null);

  const svgRef = useRef<SVGSVGElement | null>(null);
  const fileInputRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (roiConfig && !editRoiMode) {
      setDraftRoi(structuredClone(roiConfig));
    }
  }, [roiConfig, editRoiMode]);

  useEffect(() => {
    if (telemetry?.cv_running && !telemetry?.cv_paused) {
      return;
    }
    const timer = window.setInterval(() => {
      setFrameUrl(`/api/cv/frame?t=${Date.now()}`);
    }, 1200);
    return () => window.clearInterval(timer);
  }, [telemetry?.cv_running, telemetry?.cv_paused]);

  async function startCvSource(srcType: SourceType, srcValue: string) {
    const res = await fetch('/api/cv/start', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        source_type: srcType,
        source_value: srcValue,
        loop: loopVideo,
      }),
    });
    const data = await res.json();
    if (!res.ok) {
      setActionError(data.error || 'Failed to start video processing.');
      return false;
    }
    setStreamSession((s) => s + 1);
    setFrameUrl(`/api/cv/frame?t=${Date.now()}`);
    await onRefreshTelemetry();
    return true;
  }

  async function handleStartCv() {
    setActionError(null);
    const val =
      sourceType === 'webcam'
        ? webcamIndex
        : sourceType === 'stream'
          ? streamUrl
          : sourceType === 'upload'
            ? uploadedPath
            : '';

    const check = validateVideoSourceInput(sourceType, val);
    if (!check.valid) {
      setActionError(check.error || 'Invalid video source');
      return;
    }

    setBusy(true);
    try {
      await startCvSource(sourceType, val);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Network error starting CV engine.');
    } finally {
      setBusy(false);
    }
  }

  function uploadChunkWithProgress(uploadId: string, chunk: Blob, onProgress: (loadedInChunk: number) => void): Promise<void> {
    return new Promise((resolve, reject) => {
      const xhr = new XMLHttpRequest();
      xhr.open('POST', `/api/cv/upload-chunk?uploadId=${encodeURIComponent(uploadId)}`);
      xhr.setRequestHeader('Content-Type', 'application/octet-stream');
      xhr.upload.onprogress = (evt) => {
        if (evt.lengthComputable) {
          onProgress(evt.loaded);
        }
      };
      xhr.onload = () => {
        if (xhr.status >= 200 && xhr.status < 300) {
          resolve();
        } else {
          try {
            const parsed = JSON.parse(xhr.responseText || '{}');
            reject(new Error(parsed.error || `Chunk upload failed (${xhr.status})`));
          } catch {
            reject(new Error(`Chunk upload failed (${xhr.status})`));
          }
        }
      };
      xhr.onerror = () => reject(new Error('Network error while uploading video chunk.'));
      xhr.send(chunk);
    });
  }

  async function handleFileUpload(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    e.target.value = '';
    if (!file) return;
    setActionError(null);
    setBusy(true);
    setUploadState({
      filename: file.name,
      loadedBytes: 0,
      totalBytes: file.size,
      percent: 0,
      phase: 'uploading',
    });

    try {
      const initRes = await fetch('/api/cv/upload-init', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ filename: file.name, size: file.size }),
      });
      const initData = await initRes.json();
      if (!initRes.ok) {
        throw new Error(initData.error || 'Failed to initialize video upload.');
      }

      const uploadId: string = initData.uploadId;
      const chunkSize = 2 * 1024 * 1024; // 2 MB fast binary chunks
      let uploadedOffset = 0;

      while (uploadedOffset < file.size) {
        const end = Math.min(file.size, uploadedOffset + chunkSize);
        const slice = file.slice(uploadedOffset, end);
        const baseOffset = uploadedOffset;
        await uploadChunkWithProgress(uploadId, slice, (inChunk) => {
          const totalLoaded = Math.min(file.size, baseOffset + inChunk);
          const pct = Math.min(99, Math.round((totalLoaded / file.size) * 100));
          setUploadState({
            filename: file.name,
            loadedBytes: totalLoaded,
            totalBytes: file.size,
            percent: pct,
            phase: 'uploading',
          });
        });
        uploadedOffset = end;
        setUploadState({
          filename: file.name,
          loadedBytes: uploadedOffset,
          totalBytes: file.size,
          percent: Math.min(99, Math.round((uploadedOffset / file.size) * 100)),
          phase: 'uploading',
        });
      }

      setUploadState({
        filename: file.name,
        loadedBytes: file.size,
        totalBytes: file.size,
        percent: 100,
        phase: 'validating',
      });

      const compRes = await fetch('/api/cv/upload-complete', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ uploadId }),
      });
      const data = await compRes.json();
      if (!compRes.ok) {
        throw new Error(data.error || 'Failed to validate uploaded video.');
      }

      setUploadedPath(data.path);
      setUploadedName(data.filename);
      setSourceType('upload');

      setUploadState({
        filename: file.name,
        loadedBytes: file.size,
        totalBytes: file.size,
        percent: 100,
        phase: 'starting',
      });
      await startCvSource('upload', data.path);
    } catch (err) {
      setActionError(err instanceof Error ? err.message : 'Upload failed.');
    } finally {
      setUploadState(null);
      setBusy(false);
    }
  }

  async function handleControl(action: 'pause' | 'resume' | 'stop' | 'reset') {
    setActionError(null);
    await fetch(`/api/cv/control/${action}`, { method: 'POST' });
    setFrameUrl(`/api/cv/frame?t=${Date.now()}`);
    await onRefreshTelemetry();
  }

  async function handleSignalModeSwitch(mode: SignalMode) {
    await fetch('/api/cv/settings', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ signal_mode: mode }),
    });
    await onRefreshTelemetry();
  }

  function clientToVideoCoords(clientX: number, clientY: number): [number, number] {
    const svg = svgRef.current;
    if (!svg || !draftRoi) return [0, 0];
    const rect = svg.getBoundingClientRect();
    const x = Math.max(0, Math.min(draftRoi.video_width, Math.round(((clientX - rect.left) / rect.width) * draftRoi.video_width)));
    const y = Math.max(0, Math.min(draftRoi.video_height, Math.round(((clientY - rect.top) / rect.height) * draftRoi.video_height)));
    return [x, y];
  }

  function handleSvgPointerMove(e: React.PointerEvent<SVGSVGElement>) {
    if (!editRoiMode || !dragTarget || !draftRoi) return;
    const [x, y] = clientToVideoCoords(e.clientX, e.clientY);
    setDraftRoi((prev) => {
      if (!prev) return prev;
      const next = structuredClone(prev);
      const zone = next.approaches[selectedApproach];
      if (dragTarget.kind === 'poly') {
        zone.polygon[dragTarget.index] = [x, y];
      } else {
        zone.counting_line[dragTarget.index] = [x, y];
      }
      return next;
    });
  }

  async function handleSaveRoi() {
    if (!draftRoi) return;
    const check = validateRoiConfig(draftRoi);
    if (!check.valid) {
      setRoiStatusMsg(check.error || 'Invalid ROI geometry.');
      return;
    }
    const res = await fetch('/api/cv/roi', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(draftRoi),
    });
    if (res.ok) {
      setRoiStatusMsg('ROI polygons and counting lines updated.');
      setEditRoiMode(false);
      await onRefreshRoi();
      setFrameUrl(`/api/cv/frame?t=${Date.now()}`);
    } else {
      const d = await res.json();
      setRoiStatusMsg(d.error || 'Failed to save ROI.');
    }
  }

  const counting = telemetry?.counting;
  const congestion = telemetry?.congestion;
  const signal = telemetry?.signal;
  const activeApproach = signal?.active_approach ?? 'North';
  const activePhaseState = signal?.phase_state ?? 'GREEN';
  const nextApproach = signal?.next_approach ?? null;
  const phaseDisplay = signal?.phase_label || formatSignalPhaseDisplay(activeApproach, activePhaseState, nextApproach);
  const remainingSec = signal?.remaining_in_state_sec ?? 10;
  const approachLights = signal?.approach_lights ?? {
    North: 'GREEN',
    East: 'RED',
    South: 'RED',
    West: 'RED',
  };
  const isRunning = Boolean(telemetry?.cv_running);
  const isPaused = Boolean(telemetry?.cv_paused);

  return (
    <div className="space-y-6">
      {/* Top Control Strip */}
      <section className="rounded-xl border border-slate-800 bg-[#131C2E] p-4">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-medium text-slate-400 mr-1">Video Source</span>
            <div className="flex flex-wrap items-center gap-1 rounded-lg bg-[#0B1120] p-1 border border-slate-800">
              <button
                type="button"
                onClick={() => setSourceType('demo')}
                className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
                  sourceType === 'demo' ? 'bg-sky-500 text-slate-950' : 'text-slate-300 hover:text-white'
                }`}
              >
                <Film className="h-3.5 w-3.5" />
                Bundled Demo
              </button>
              <button
                type="button"
                onClick={() => setSourceType('upload')}
                className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
                  sourceType === 'upload' ? 'bg-sky-500 text-slate-950' : 'text-slate-300 hover:text-white'
                }`}
              >
                <Upload className="h-3.5 w-3.5" />
                Upload Video
              </button>
              <button
                type="button"
                onClick={() => setSourceType('webcam')}
                className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
                  sourceType === 'webcam' ? 'bg-sky-500 text-slate-950' : 'text-slate-300 hover:text-white'
                }`}
              >
                <Camera className="h-3.5 w-3.5" />
                Webcam
              </button>
              <button
                type="button"
                onClick={() => setSourceType('stream')}
                className={`flex items-center gap-1.5 rounded-md px-3 py-1.5 text-xs font-medium transition-colors whitespace-nowrap shrink-0 ${
                  sourceType === 'stream' ? 'bg-sky-500 text-slate-950' : 'text-slate-300 hover:text-white'
                }`}
              >
                <Radio className="h-3.5 w-3.5" />
                Stream URL
              </button>
            </div>

            {sourceType === 'upload' && (
              <div className="flex items-center gap-2">
                <input
                  ref={fileInputRef}
                  type="file"
                  accept=".mp4,.avi,.mov,.webm,.mkv"
                  onChange={handleFileUpload}
                  className="hidden"
                  aria-label="Upload traffic video file"
                />
                <button
                  type="button"
                  disabled={busy}
                  onClick={() => fileInputRef.current?.click()}
                  className="rounded-lg border border-slate-700 bg-slate-800 px-3 py-1.5 text-xs font-medium text-slate-200 hover:bg-slate-700 disabled:opacity-50 whitespace-nowrap"
                >
                  {uploadState
                    ? `Uploading ${uploadState.percent}%`
                    : uploadedName
                      ? `Selected: ${uploadedName}`
                      : 'Choose MP4 / AVI / MOV'}
                </button>
              </div>
            )}

            {sourceType === 'webcam' && (
              <label className="flex items-center gap-2 text-xs text-slate-300">
                <span>Camera Index</span>
                <input
                  type="text"
                  value={webcamIndex}
                  onChange={(e) => setWebcamIndex(e.target.value)}
                  className="w-14 rounded-lg border border-slate-700 bg-[#0B1120] px-2.5 py-1.5 text-xs font-mono-num text-slate-100"
                />
              </label>
            )}

            {sourceType === 'stream' && (
              <input
                type="text"
                value={streamUrl}
                onChange={(e) => setStreamUrl(e.target.value)}
                placeholder="rtsp:// or https:// stream URL"
                aria-label="Authorized stream URL"
                className="w-64 rounded-lg border border-slate-700 bg-[#0B1120] px-3 py-1.5 text-xs text-slate-100 placeholder:text-slate-500"
              />
            )}

            <label className="flex items-center gap-1.5 text-xs text-slate-300 ml-2 cursor-pointer">
              <input
                type="checkbox"
                checked={loopVideo}
                onChange={(e) => setLoopVideo(e.target.checked)}
                className="rounded border-slate-600 bg-slate-900 text-sky-500"
              />
              Loop playback
            </label>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            {!isRunning ? (
              <button
                type="button"
                disabled={busy}
                onClick={handleStartCv}
                className="flex items-center gap-1.5 rounded-lg bg-sky-500 px-4 py-2 text-xs font-semibold text-slate-950 hover:bg-sky-400 disabled:opacity-50 transition-colors whitespace-nowrap shrink-0"
              >
                <Play className="h-3.5 w-3.5" />
                {busy ? 'Starting...' : 'Start CV Analysis'}
              </button>
            ) : (
              <>
                <button
                  type="button"
                  onClick={() => handleControl(isPaused ? 'resume' : 'pause')}
                  className="flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-xs font-medium text-slate-100 hover:bg-slate-700 whitespace-nowrap"
                >
                  {isPaused ? <Play className="h-3.5 w-3.5" /> : <Pause className="h-3.5 w-3.5" />}
                  {isPaused ? 'Resume' : 'Pause'}
                </button>
                <button
                  type="button"
                  onClick={() => handleControl('stop')}
                  className="flex items-center gap-1.5 rounded-lg border border-slate-700 bg-slate-800 px-3 py-2 text-xs font-medium text-slate-100 hover:bg-slate-700 whitespace-nowrap"
                >
                  <Square className="h-3.5 w-3.5" />
                  Stop
                </button>
              </>
            )}
            <button
              type="button"
              onClick={() => handleControl('reset')}
              className="flex items-center gap-1.5 rounded-lg border border-slate-700 bg-[#0B1120] px-3 py-2 text-xs font-medium text-slate-300 hover:text-white whitespace-nowrap"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Reset
            </button>
            <a
              href="/api/cv/csv"
              className="flex items-center gap-1.5 rounded-lg border border-slate-700 bg-[#0B1120] px-3 py-2 text-xs font-medium text-slate-300 hover:text-white whitespace-nowrap"
            >
              <Download className="h-3.5 w-3.5" />
              Export CSV
            </a>
          </div>
        </div>

        {uploadState && (
          <div className="mt-3 rounded-lg border border-sky-500/30 bg-[#0B1120] px-3 py-2.5" data-testid="upload-progress">
            <div className="flex items-center justify-between text-xs text-slate-200 mb-1.5">
              <span className="truncate font-medium">
                {uploadState.phase === 'uploading'
                  ? `Uploading ${uploadState.filename}...`
                  : uploadState.phase === 'validating'
                    ? `Validating ${uploadState.filename}...`
                    : `Starting CV analysis on ${uploadState.filename}...`}
              </span>
              <span className="font-mono-num text-sky-400 shrink-0 ml-2">
                {uploadState.percent}% ({(uploadState.loadedBytes / (1024 * 1024)).toFixed(1)} /{' '}
                {(uploadState.totalBytes / (1024 * 1024)).toFixed(1)} MB)
              </span>
            </div>
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-slate-800">
              <div
                className="h-full bg-sky-500 transition-all duration-150"
                style={{ width: `${uploadState.percent}%` }}
              />
            </div>
          </div>
        )}

        {(actionError || telemetry?.cv_error) && (
          <div role="alert" className="mt-3 rounded-lg border border-red-500/40 bg-red-950/40 px-3 py-2 text-xs text-red-200">
            {actionError || telemetry?.cv_error}
          </div>
        )}
      </section>

      {/* 8 KPI Strip (4x2 grid so values and labels never truncate) */}
      <section className="grid grid-cols-2 md:grid-cols-4 gap-3">
        <KpiCard
          label="Total Unique Vehicles"
          value={String(counting?.total_unique_vehicles ?? 0)}
          sub={`Crossed: ${counting?.total_crossed ?? 0}${counting?.non_motorized_unique ? ` · Bicycles: ${counting.non_motorized_unique}` : ''}`}
        />
        <KpiCard
          label="Current in View"
          value={String(counting?.current_in_view ?? 0)}
          sub={`Motor vehicles · ${telemetry?.performance?.active_tracks ?? counting?.current_in_view ?? 0} tracks`}
        />
        <KpiCard
          label="Flow Rate"
          value={`${(counting?.overall_flow_per_min ?? 0).toFixed(1)}`}
          sub={`${counting?.crossings_in_window ?? 0} crossed / ${(counting?.flow_window_sec ?? 60).toFixed(0)}s (veh/min)`}
        />
        <KpiCard
          label="Est. Avg Waiting Time"
          value={formatSeconds(congestion?.estimated_avg_wait_sec ?? 0)}
          sub="Image-space estimate"
        />
        <KpiCard
          label="Congestion Level"
          value={congestion?.overall_level ?? 'Free Flow'}
          valueClass={congestionTextColor(congestion?.overall_level ?? 'Free Flow')}
          sub={`Density ${Math.round((congestion?.overall_density_ratio ?? 0) * 100)}% · Frame Occ ${Math.round((congestion?.frame_occupancy_ratio ?? 0) * 100)}%`}
        />
        <KpiCard
          label="Processing Speed"
          value={`${(telemetry?.fps ?? 0).toFixed(1)} FPS`}
          sub={`Det ${(telemetry?.performance?.detection_fps ?? 0).toFixed(0)} · Trk ${(telemetry?.performance?.tracking_fps ?? 0).toFixed(0)} FPS (${(telemetry?.performance?.processing_latency_ms ?? 0).toFixed(0)}ms)`}
        />
        <KpiCard
          label="Active Traffic Phase"
          value={phaseDisplay}
          valueClass={signalTextColor(activePhaseState === 'ALL_RED' ? 'RED' : activePhaseState)}
          sub={signal ? `${signal.mode.toUpperCase()} control` : 'ADAPTIVE control'}
          testId="kpi-active-phase"
        />
        <KpiCard
          label="Remaining Phase Time"
          value={formatSeconds(remainingSec)}
          sub={
            telemetry?.performance?.confidence_stats?.count
              ? `Conf ${(telemetry.performance.confidence_stats.mean * 100).toFixed(0)}% avg · ${signal?.next_approach ? `Next: ${signal.next_approach}` : 'Cycle active'}`
              : signal?.next_approach
                ? `Next: ${signal.next_approach}`
                : 'Cycle active'
          }
        />
      </section>

      {/* Video Feed + Approach Table Split */}
      <div className="grid grid-cols-1 xl:grid-cols-12 gap-6 items-start">
        {/* Live Annotated Video Viewport */}
        <section className="xl:col-span-8 rounded-xl border border-slate-800 bg-[#131C2E] overflow-hidden">
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-slate-800 px-4 py-3">
            <div className="flex items-center gap-3 text-xs text-slate-300">
              <span className="font-semibold text-slate-100">Live Computer Vision Feed</span>
              <span aria-hidden="true" className="text-slate-600">·</span>
              <span className="truncate max-w-xs">{telemetry?.source_label ?? 'Bundled Demo'}</span>
              <span aria-hidden="true" className="text-slate-600">·</span>
              <span className="font-mono-num">{telemetry?.model ?? 'yolo11n.pt'}</span>
            </div>

            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => {
                  setRoiStatusMsg(null);
                  setEditRoiMode((v) => !v);
                }}
                className={`flex items-center gap-1.5 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors whitespace-nowrap ${
                  editRoiMode
                    ? 'border-sky-500 bg-sky-500/15 text-sky-300'
                    : 'border-slate-700 bg-[#0B1120] text-slate-300 hover:text-white'
                }`}
              >
                <Sliders className="h-3.5 w-3.5" />
                {editRoiMode ? 'Close ROI Editor' : 'Configure ROIs & Lines'}
              </button>
            </div>
          </div>

          {editRoiMode && draftRoi && (
            <div className="border-b border-slate-800 bg-[#0B1120] px-4 py-2.5 flex flex-wrap items-center justify-between gap-3">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-xs text-slate-400">Editing Zone:</span>
                {APPROACH_LIST.map((name) => (
                  <button
                    key={name}
                    type="button"
                    onClick={() => setSelectedApproach(name)}
                    className={`rounded-md px-2.5 py-1 text-xs font-medium ${
                      selectedApproach === name ? 'bg-sky-500 text-slate-950' : 'bg-slate-800 text-slate-300 hover:text-white'
                    }`}
                  >
                    {name}
                  </button>
                ))}
                <span aria-hidden="true" className="text-slate-700">|</span>
                <button
                  type="button"
                  onClick={() => setDraftRoi(structuredClone(ROI_PRESETS.intersection))}
                  className="rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1 text-[11px] text-slate-300 hover:text-white"
                >
                  4-Way Preset
                </button>
                <button
                  type="button"
                  onClick={() => setDraftRoi(structuredClone(ROI_PRESETS.roundabout))}
                  className="rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1 text-[11px] text-slate-300 hover:text-white"
                >
                  Roundabout Preset
                </button>
                <button
                  type="button"
                  onClick={() => setDraftRoi(structuredClone(ROI_PRESETS.highway))}
                  className="rounded-md border border-slate-700 bg-slate-900 px-2.5 py-1 text-[11px] text-slate-300 hover:text-white"
                >
                  Highway Preset
                </button>
                <span className="text-xs text-slate-400 ml-1">Drag polygon corners or white line endpoints</span>
              </div>
              <button
                type="button"
                onClick={handleSaveRoi}
                className="rounded-md bg-emerald-500 px-3 py-1 text-xs font-semibold text-slate-950 hover:bg-emerald-400 whitespace-nowrap"
              >
                Save ROI Zones
              </button>
            </div>
          )}

          {roiStatusMsg && (
            <div className="border-b border-slate-800 bg-slate-900/80 px-4 py-2 text-xs text-sky-300">{roiStatusMsg}</div>
          )}

          <div className="relative bg-black aspect-video w-full flex items-center justify-center">
            <img
              src={isRunning && !isPaused ? `/api/cv/stream?s=${streamSession}` : frameUrl}
              alt="Annotated live traffic video feed with YOLO bounding boxes and ByteTrack IDs"
              className="w-full h-full object-contain select-none"
              data-testid="cv-video-frame"
            />
            <div
              data-testid="video-signal-overlay"
              className="pointer-events-none absolute top-2.5 right-2.5 rounded-lg border border-slate-700/80 bg-[#0B1120]/90 px-3 py-1.5 text-xs font-mono-num backdrop-blur-sm"
            >
              <span className="text-slate-400 mr-1.5">Sync Phase:</span>
              <span className={`font-semibold ${signalTextColor(activePhaseState === 'ALL_RED' ? 'RED' : activePhaseState)}`}>
                {phaseDisplay}
              </span>
              <span className="text-slate-400 ml-1.5">({formatSeconds(remainingSec)})</span>
            </div>
            {editRoiMode && draftRoi && (
              <svg
                ref={svgRef}
                viewBox={`0 0 ${draftRoi.video_width} ${draftRoi.video_height}`}
                className="absolute inset-0 w-full h-full cursor-crosshair touch-none"
                onPointerMove={handleSvgPointerMove}
                onPointerUp={() => setDragTarget(null)}
                onPointerLeave={() => setDragTarget(null)}
              >
                {APPROACH_LIST.map((name) => {
                  const zone = draftRoi.approaches[name];
                  const isSel = name === selectedApproach;
                  const ptsStr = zone.polygon.map((p) => `${p[0]},${p[1]}`).join(' ');
                  return (
                    <g key={name} opacity={isSel ? 1 : 0.4}>
                      <polygon
                        points={ptsStr}
                        fill={zone.color}
                        fillOpacity={isSel ? 0.18 : 0.08}
                        stroke={zone.color}
                        strokeWidth={isSel ? 2.5 : 1.5}
                      />
                      <line
                        x1={zone.counting_line[0][0]}
                        y1={zone.counting_line[0][1]}
                        x2={zone.counting_line[1][0]}
                        y2={zone.counting_line[1][1]}
                        stroke="#FFFFFF"
                        strokeWidth={isSel ? 3 : 1.5}
                        strokeDasharray="6 4"
                      />
                      {isSel &&
                        zone.polygon.map((pt, idx) => (
                          <circle
                            key={`p-${idx}`}
                            cx={pt[0]}
                            cy={pt[1]}
                            r={8}
                            fill={zone.color}
                            stroke="#0B1120"
                            strokeWidth={2}
                            className="cursor-grab"
                            onPointerDown={(e) => {
                              e.stopPropagation();
                              setDragTarget({ kind: 'poly', index: idx });
                            }}
                          />
                        ))}
                      {isSel &&
                        zone.counting_line.map((pt, idx) => (
                          <rect
                            key={`l-${idx}`}
                            x={pt[0] - 7}
                            y={pt[1] - 7}
                            width={14}
                            height={14}
                            rx={3}
                            fill="#FFFFFF"
                            stroke="#0B1120"
                            strokeWidth={2}
                            className="cursor-grab"
                            onPointerDown={(e) => {
                              e.stopPropagation();
                              setDragTarget({ kind: 'line', index: idx });
                            }}
                          />
                        ))}
                    </g>
                  );
                })}
              </svg>
            )}
          </div>
        </section>

        {/* Approach Breakdown & Signal Controller Panel */}
        <aside className="xl:col-span-4 space-y-4">
          <div className="rounded-xl border border-slate-800 bg-[#131C2E] p-4">
            <div className="flex items-center justify-between gap-2 mb-3">
              <h2 className="text-sm font-semibold text-slate-100">Traffic Signal Controller</h2>
              <div className="flex items-center gap-1 rounded-lg bg-[#0B1120] p-1 border border-slate-800">
                <button
                  type="button"
                  onClick={() => handleSignalModeSwitch('fixed')}
                  className={`rounded-md px-2.5 py-1 text-xs font-medium whitespace-nowrap ${
                    signal?.mode === 'fixed' ? 'bg-sky-500 text-slate-950' : 'text-slate-400 hover:text-white'
                  }`}
                >
                  Fixed-Time
                </button>
                <button
                  type="button"
                  onClick={() => handleSignalModeSwitch('adaptive')}
                  className={`rounded-md px-2.5 py-1 text-xs font-medium whitespace-nowrap ${
                    (signal?.mode ?? 'adaptive') === 'adaptive' ? 'bg-sky-500 text-slate-950' : 'text-slate-400 hover:text-white'
                  }`}
                >
                  AI Adaptive
                </button>
              </div>
            </div>
            <p className="text-xs text-slate-400 mb-3">
              {signal?.decision_reason ?? 'Evaluating approach queues and demand scores from live detections.'}
            </p>
            <div className="grid grid-cols-2 gap-2.5">
              {APPROACH_LIST.map((name) => {
                const light = approachLights[name] ?? 'RED';
                const score = signal?.demand_scores?.[name] ?? 0;
                const waited = signal?.time_since_served_sec?.[name] ?? 0;
                return (
                  <div key={name} className="rounded-lg border border-slate-800 bg-[#0B1120] px-3 py-2.5" data-testid={`signal-card-${name}`}>
                    <div className="flex items-center justify-between">
                      <span className="text-xs font-medium text-slate-200">{name}</span>
                      <span className={`text-xs font-mono-num font-semibold ${signalTextColor(light)}`}>{light}</span>
                    </div>
                    <div className="mt-1.5 flex items-center justify-between text-[11px] text-slate-400 font-mono-num">
                      <span>Score {score.toFixed(1)}</span>
                      <span>Unserved {waited.toFixed(0)}s</span>
                    </div>
                  </div>
                );
              })}
            </div>

            {signal?.decision_log && signal.decision_log.length > 0 && (
              <div className="mt-3 border-t border-slate-800 pt-2.5">
                <div className="text-[11px] font-medium text-slate-400 mb-1.5">Recent Decision Log</div>
                <div className="space-y-1 max-h-28 overflow-y-auto pr-1 text-[11px]">
                  {[...signal.decision_log].reverse().slice(0, 4).map((entry, idx) => (
                    <div key={`${entry.time_sec}-${idx}`} className="flex items-start gap-2 text-slate-300">
                      <span className="font-mono-num text-slate-500 shrink-0">{entry.time_sec.toFixed(1)}s</span>
                      <span className="text-slate-300 leading-snug">{entry.reason}</span>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </div>

          <div className="rounded-xl border border-slate-800 bg-[#131C2E] overflow-hidden">
            <div className="border-b border-slate-800 px-4 py-3 flex items-center justify-between">
              <h2 className="text-sm font-semibold text-slate-100">Approach ROI Metrics</h2>
              <span className="text-[11px] text-slate-400">Image-Space Est.</span>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-slate-800 text-slate-400 bg-[#0B1120]/60">
                  <tr>
                    <th className="px-3 py-2.5 font-medium">Zone</th>
                    <th className="px-2 py-2.5 font-medium text-right">Now</th>
                    <th className="px-2 py-2.5 font-medium text-right">Crossed</th>
                    <th className="px-2 py-2.5 font-medium text-right">Occ</th>
                    <th className="px-3 py-2.5 font-medium text-right">Est. Queue</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-800/70">
                  {APPROACH_LIST.map((name) => {
                    const curr = counting?.per_zone_current?.[name] ?? 0;
                    const cross = counting?.per_zone_crossings?.[name] ?? 0;
                    const zCong = congestion?.zones?.[name];
                    const occPct = Math.round((zCong?.occupancy_ratio ?? 0) * 100);
                    return (
                      <tr key={name} className="hover:bg-slate-800/30">
                        <td className="px-3 py-2.5 font-medium text-slate-200">
                          <div>{name}</div>
                          <div className={`text-[11px] ${congestionTextColor(zCong?.congestion_level ?? 'Free Flow')}`}>
                            {zCong?.congestion_level ?? 'Free Flow'}
                          </div>
                        </td>
                        <td className="px-2 py-2.5 text-right font-mono-num text-slate-100">{curr}</td>
                        <td className="px-2 py-2.5 text-right font-mono-num text-slate-200">{cross}</td>
                        <td className="px-2 py-2.5 text-right font-mono-num text-slate-200">{occPct}%</td>
                        <td className="px-3 py-2.5 text-right font-mono-num text-slate-300">
                          {zCong?.estimated_queue_vehicles ?? 0} veh ({zCong?.estimated_queue_length_m?.toFixed(0) ?? 0}m)
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </div>
        </aside>
      </div>
    </div>
  );
};

interface KpiCardProps {
  label: string;
  value: string;
  sub: string;
  valueClass?: string;
  testId?: string;
}

const KpiCard: React.FC<KpiCardProps> = ({ label, value, sub, valueClass = 'text-slate-100', testId }) => (
  <div className="rounded-xl border border-slate-800 bg-[#131C2E] px-3.5 py-3">
    <div className="text-[11px] font-medium text-slate-400 truncate">{label}</div>
    <div data-testid={testId} className={`mt-1 text-lg font-semibold font-mono-num truncate ${valueClass}`}>{value}</div>
    <div className="mt-0.5 text-[11px] text-slate-500 truncate">{sub}</div>
  </div>
);
