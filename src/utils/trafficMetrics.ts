import type { ApproachName, RoiConfig } from '../types/traffic';

export function formatSeconds(sec: number): string {
  if (!Number.isFinite(sec) || sec < 0) return '0.0s';
  if (sec < 60) return `${sec.toFixed(1)}s`;
  const mins = Math.floor(sec / 60);
  const rem = sec % 60;
  return `${mins}m ${rem.toFixed(0)}s`;
}

export function congestionTextColor(level: string): string {
  switch (level) {
    case 'Severe':
      return 'text-red-400';
    case 'Heavy':
      return 'text-orange-400';
    case 'Moderate':
      return 'text-amber-400';
    default:
      return 'text-emerald-400';
  }
}

export function signalTextColor(light: string): string {
  if (light === 'GREEN') return 'text-emerald-400';
  if (light === 'YELLOW') return 'text-amber-400';
  return 'text-red-400';
}

export function formatSignalPhaseDisplay(
  activeApproach: string,
  phaseState: string,
  nextApproach?: string | null,
): string {
  if (phaseState === 'ALL_RED') {
    return nextApproach ? `ALL_RED -> ${nextApproach}` : 'ALL_RED (Clearance)';
  }
  return `${activeApproach} ${phaseState}`;
}

export function validateRoiConfig(roi: RoiConfig): { valid: boolean; error?: string } {
  const required: ApproachName[] = ['North', 'East', 'South', 'West'];
  if (!roi || !roi.approaches) {
    return { valid: false, error: 'ROI configuration is missing approaches.' };
  }
  for (const name of required) {
    const zone = roi.approaches[name];
    if (!zone) {
      return { valid: false, error: `Missing ${name} approach zone.` };
    }
    if (!Array.isArray(zone.polygon) || zone.polygon.length < 3) {
      return { valid: false, error: `${name} polygon must contain at least 3 points.` };
    }
    if (!Array.isArray(zone.counting_line) || zone.counting_line.length !== 2) {
      return { valid: false, error: `${name} counting line must have 2 endpoints.` };
    }
    const [p1, p2] = zone.counting_line;
    if (p1[0] === p2[0] && p1[1] === p2[1]) {
      return { valid: false, error: `${name} counting line endpoints cannot be identical.` };
    }
  }
  return { valid: true };
}

export function validateVideoSourceInput(
  sourceType: 'demo' | 'upload' | 'webcam' | 'stream',
  sourceValue: string,
): { valid: boolean; error?: string } {
  if (sourceType === 'demo') return { valid: true };
  const trimmed = sourceValue.trim();
  if (sourceType === 'upload' && !trimmed) {
    return { valid: false, error: 'Please select an MP4, AVI, or MOV video file to upload.' };
  }
  if (sourceType === 'webcam') {
    if (!/^\d+$/.test(trimmed || '0')) {
      return { valid: false, error: 'Webcam index must be a non-negative integer (e.g. 0).' };
    }
    return { valid: true };
  }
  if (sourceType === 'stream') {
    if (!trimmed) {
      return { valid: false, error: 'Enter an authorized HTTP, HTTPS, or RTSP stream URL.' };
    }
    if (!/^(https?|rtsp):\/\/\S+/i.test(trimmed)) {
      return { valid: false, error: 'Stream URL must start with http://, https://, or rtsp://.' };
    }
    return { valid: true };
  }
  return { valid: true };
}

export function computePercentageDelta(baseline: number, improved: number, lowerIsBetter = true): number {
  if (!Number.isFinite(baseline) || baseline <= 0) return 0;
  const raw = lowerIsBetter
    ? ((baseline - improved) / baseline) * 100
    : ((improved - baseline) / baseline) * 100;
  return Math.round(raw * 100) / 100;
}
