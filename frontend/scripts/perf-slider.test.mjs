import { expect, test } from 'vitest';
import { decodeHeatmap } from '../src/map/heatmap/pack.ts';
import { namedLongTasks, syntheticHeatmap } from './perf-slider.mjs';

test('the perf fixture is a valid 450-node heatmap with every level and UNKNOWN', () => {
  const fixture = syntheticHeatmap();
  const decoded = decodeHeatmap(fixture.heatmap);
  expect(decoded.nodeCount).toBe(450);
  expect(decoded.hourCount).toBe(49);
  expect(new Set(decoded.levels)).toEqual(new Set([0, 1, 2, 3, 4, 5]));
  expect(decoded.indices.length).toBe(3 * (2 + 8)); // one rectangle, then a fringe on each edge
});

test('names a long main-thread task by the longest events inside it', () => {
  const thread = (tid, name) => ({ ph: 'M', name: 'thread_name', pid: 1, tid, args: { name } });
  const span = (tid, name, ts, dur, data) => ({
    ph: 'X',
    name,
    pid: 1,
    tid,
    ts,
    dur,
    args: { data },
  });
  const events = [
    thread(1, 'CrRendererMain'),
    thread(2, 'Compositor'),
    span(1, 'RunTask', 0, 80_000),
    span(1, 'ThreadControllerImpl::RunTask', 0, 80_000),
    span(1, 'Commit', 10_000, 60_000),
    span(1, 'FunctionCall', 1_000, 5_000, { url: 'http://x/assets/maplibre-gl-1.js' }),
    span(1, 'RunTask', 100_000, 20_000), // not long
    span(2, 'RunTask', 0, 90_000), // not the main thread
  ];
  expect(namedLongTasks(events)).toEqual([
    { durationMs: 80, inside: ['Commit 60 ms', 'FunctionCall maplibre-gl-1.js 5 ms'] },
  ]);
});
