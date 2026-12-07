import { expect, test } from 'vitest';
import { decodeHeatmap } from '../src/map/heatmap/pack.ts';
import { busyLongTasks, namedLongTasks, syntheticHeatmap } from './perf-slider.mjs';

test('the perf fixture is a corridor-shaped 450-node heatmap with every level and UNKNOWN', () => {
  const fixture = syntheticHeatmap();
  const decoded = decodeHeatmap(fixture.heatmap);
  expect(decoded.nodeCount).toBe(450);
  expect(decoded.hourCount).toBe(49);
  expect(new Set(decoded.levels)).toEqual(new Set([0, 1, 2, 3, 4, 5]));
  const ring = fixture.heatmap.corridor.coordinates[0][0];
  const corners = ring.length - 1;
  expect(corners).toBeGreaterThan(200); // a corridor's outline, not a rectangle
  expect(decoded.indices.length).toBe(3 * (corners - 2 + 2 * corners)); // fill, then the fringe
  // Every node sits inside the outline (even-odd ray test).
  const { lat0, lon0, step_deg: step, i_min: iMin, j_min: jMin, cols } = fixture.heatmap.lattice;
  const inside = (lon, lat) =>
    ring.slice(1).reduce((odd, [x1, y1], k) => {
      const [x0, y0] = ring[k];
      return y0 > lat !== y1 > lat && lon < x0 + ((lat - y0) / (y1 - y0)) * (x1 - x0) ? !odd : odd;
    }, false);
  const nodes = Buffer.from(fixture.heatmap.nodes, 'base64');
  for (let k = 0; k < nodes.length; k += 2) {
    const cell = nodes.readUInt16LE(k);
    const [i, j] = [Math.floor(cell / cols) + iMin, (cell % cols) + jMin];
    expect(inside(lon0 + j * step, lat0 + i * step), `node ${k / 2}`).toBe(true);
  }
});

test('names a long main-thread task by the longest events inside it, with CPU times', () => {
  const thread = (tid, name) => ({ ph: 'M', name: 'thread_name', pid: 1, tid, args: { name } });
  const span = (tid, name, ts, dur, tdur, data) => ({
    ph: 'X',
    name,
    pid: 1,
    tid,
    ts,
    dur,
    ...(tdur === undefined ? {} : { tdur }),
    args: { data },
  });
  const events = [
    thread(1, 'CrRendererMain'),
    thread(2, 'Compositor'),
    span(1, 'RunTask', 0, 80_000, 6_000),
    span(1, 'ThreadControllerImpl::RunTask', 0, 80_000, 6_000),
    span(1, 'Commit', 10_000, 60_000, 300),
    span(1, 'FunctionCall', 1_000, 5_000, 4_800, { url: 'http://x/assets/maplibre-gl-1.js' }),
    span(1, 'RunTask', 100_000, 20_000, 20_000), // not long
    span(2, 'RunTask', 0, 90_000, 1_000), // not the main thread
    span(1, 'RunTask', 200_000, 70_000), // a trace without thread times
  ];
  expect(namedLongTasks(events)).toEqual([
    {
      durationMs: 80,
      cpuMs: 6,
      inside: ['Commit 60 ms (0.3 ms CPU)', 'FunctionCall maplibre-gl-1.js 5 ms (4.8 ms CPU)'],
    },
    { durationMs: 70, cpuMs: null, inside: [] },
  ]);
});

test('a cold run’s busy long tasks: 50 ms of CPU, no CPU time, or none named in the trace', () => {
  const waiting = { durationMs: 82, cpuMs: 5.2, inside: [] };
  const busy = { durationMs: 70, cpuMs: 55, inside: [] };
  const unknown = { durationMs: 60, cpuMs: null, inside: [] };
  const seen = (n) => Array.from({ length: n }, () => ({ start: 0, duration: 60 }));
  expect(busyLongTasks({ longTasks: seen(1), traceLongTasks: [waiting] })).toBe(0);
  expect(busyLongTasks({ longTasks: seen(3), traceLongTasks: [waiting, busy, unknown] })).toBe(2);
  expect(busyLongTasks({ longTasks: seen(2), traceLongTasks: [waiting] })).toBe(1);
});
