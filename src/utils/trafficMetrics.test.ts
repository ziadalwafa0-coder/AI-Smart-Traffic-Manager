import test from 'node:test';
import assert from 'node:assert/strict';
import {
  computePercentageDelta,
  formatSeconds,
  formatSignalPhaseDisplay,
  validateRoiConfig,
  validateVideoSourceInput,
} from './trafficMetrics';
import type { RoiConfig } from '../types/traffic';

test('formatSeconds formats short and minute durations accurately', () => {
  assert.equal(formatSeconds(12.34), '12.3s');
  assert.equal(formatSeconds(75), '1m 15s');
  assert.equal(formatSeconds(-5), '0.0s');
});

test('formatSignalPhaseDisplay renders ALL_RED clearance target unambiguously', () => {
  assert.equal(formatSignalPhaseDisplay('North', 'GREEN', null), 'North GREEN');
  assert.equal(formatSignalPhaseDisplay('East', 'YELLOW', 'North'), 'East YELLOW');
  assert.equal(formatSignalPhaseDisplay('North', 'ALL_RED', 'East'), 'ALL_RED -> East');
  assert.equal(formatSignalPhaseDisplay('North', 'ALL_RED', null), 'ALL_RED (Clearance)');
});

test('computePercentageDelta calculates reduction and gain accurately', () => {
  assert.equal(computePercentageDelta(40, 24, true), 40);
  assert.equal(computePercentageDelta(20, 25, false), 25);
  assert.equal(computePercentageDelta(0, 10, true), 0);
});

test('validateVideoSourceInput validates stream URLs and webcam indices', () => {
  assert.equal(validateVideoSourceInput('demo', '').valid, true);
  assert.equal(validateVideoSourceInput('stream', '').valid, false);
  assert.equal(validateVideoSourceInput('stream', 'ftp://bad').valid, false);
  assert.equal(validateVideoSourceInput('stream', 'rtsp://192.168.1.10/live').valid, true);
  assert.equal(validateVideoSourceInput('webcam', 'abc').valid, false);
  assert.equal(validateVideoSourceInput('webcam', '0').valid, true);
});

test('validateRoiConfig checks polygon points and non-degenerate counting lines', () => {
  const validRoi: RoiConfig = {
    video_width: 960,
    video_height: 540,
    approaches: {
      North: { color: '#38BDF8', polygon: [[0, 0], [10, 0], [10, 10]], counting_line: [[0, 5], [10, 5]], entry_direction: [0, 1] },
      East: { color: '#FBBF24', polygon: [[0, 0], [10, 0], [10, 10]], counting_line: [[5, 0], [5, 10]], entry_direction: [-1, 0] },
      South: { color: '#34D399', polygon: [[0, 0], [10, 0], [10, 10]], counting_line: [[0, 5], [10, 5]], entry_direction: [0, -1] },
      West: { color: '#F472B6', polygon: [[0, 0], [10, 0], [10, 10]], counting_line: [[5, 0], [5, 10]], entry_direction: [1, 0] },
    },
  };
  assert.equal(validateRoiConfig(validRoi).valid, true);

  const badRoi: RoiConfig = structuredClone(validRoi);
  badRoi.approaches.North.counting_line = [[5, 5], [5, 5]];
  assert.equal(validateRoiConfig(badRoi).valid, false);
});
