// npm run perf:slider [-- --no-build] [-- --blank-basemap] [-- --uncapped]
//
// --uncapped turns off vsync and Chrome's frame-rate limit, so frame gaps are the frame's own
// cost, not the display's cadence (about 17.8 ms on the reference laptop).
//
// STORY-11 AC 6 and 7 (ARCHITECTURE §6, rule.md §10): on headed Chrome with the GPU, against
// the harness build under `vite preview`, records a Chrome trace while it
//   A. drags the hour slider 0 → 48 → 0, plays at 2 h/s, pans and zooms (reference fixture),
//      then repeats that from the same camera with the heatmap hidden: a control, reported
//      beside A and not gating, that shows the long tasks the map has without the layer;
//   B. lets a corridor-shaped 450-node heatmap arrive (worker decode, upload, first frame);
//   C. in 9 fresh browsers, zooms in from the cold first load (the shaders, tiles and symbol
//      placement the first zoom needs), each run paired with one with the heatmap hidden,
//      splitting each long task into MapLibre's render phases and, from the trace, into the
//      main thread's CPU time and its time waiting.
// A PerformanceObserver counts long tasks (> 50 ms) in each phase; any one outside the
// control fails the run. In C a long task fails the run only when the main thread was busy
// for 50 ms of it: on a shared machine a cold zoom's long task is the main thread waiting on
// the compositor and the GPU, which other processes' load stretches (README, perf:slider), so
// a gate on wall time there measures the machine, not the code. Wall-clock counts, heatmap on
// and hidden, are printed beside the machine's CPU and GPU load.
// Run it on the reference laptop: CI's software GL is not representative.
import { chromium } from '@playwright/test';
import { spawn, spawnSync } from 'node:child_process';
import { mkdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';

const ROOT = join(dirname(fileURLToPath(import.meta.url)), '..');
const OUT = join(ROOT, 'perf-results');
const PORT = 4175;
const HARNESS = `http://localhost:${PORT}/__dev/heatmap/`;
const SYNTHETIC = 'perf-450-nodes.json';
const FRAME_MS = 16;
const COLD_RUNS = 9;
// Chrome trace categories without the CPU sampler, which stretches the tasks it measures.
const TRACE_CATEGORIES = [
  'devtools.timeline',
  'disabled-by-default-devtools.timeline',
  'toplevel',
  'v8',
  'blink',
];
const WRAPPERS = new Set(['RunTask', 'ThreadControllerImpl::RunTask']);

/** Thread CPU time of a trace event in ms (one decimal), or null when the trace has none. */
const cpuMs = (e) => (e.tdur === undefined ? null : Math.round(e.tdur / 100) / 10);

/**
 * The renderer main thread's tasks over 50 ms in a Chrome trace, each with its thread CPU time
 * and named by the longest events inside it (`Commit`, `FunctionCall maplibre-gl.js`,
 * `MajorGC`…). A task far longer than its CPU time spent that time waiting, not computing.
 */
export function namedLongTasks(traceEvents, top = 4) {
  const threads = new Map();
  for (const e of traceEvents)
    if (e.ph === 'M' && e.name === 'thread_name') threads.set(`${e.pid}:${e.tid}`, e.args?.name);
  const sameThread = (a, b) => a.pid === b.pid && a.tid === b.tid;
  return traceEvents
    .filter(
      (e) =>
        e.ph === 'X' &&
        e.name === 'RunTask' &&
        e.dur > 50_000 &&
        threads.get(`${e.pid}:${e.tid}`) === 'CrRendererMain',
    )
    .map((task) => ({
      durationMs: Math.round(task.dur / 1000),
      cpuMs: cpuMs(task),
      inside: traceEvents
        .filter(
          (e) =>
            e.ph === 'X' &&
            !WRAPPERS.has(e.name) &&
            sameThread(e, task) &&
            e.ts >= task.ts &&
            e.ts + e.dur <= task.ts + task.dur,
        )
        .sort((a, b) => b.dur - a.dur)
        .slice(0, top)
        .map((e) => {
          const data = e.args?.data ?? {};
          const where = data.url
            ? ` ${data.url.split('/').pop()}`
            : data.type
              ? ` ${data.type}`
              : '';
          const cpu = cpuMs(e) === null ? '' : ` (${cpuMs(e)} ms CPU)`;
          return `${e.name}${where} ${Math.round(e.dur / 1000)} ms${cpu}`;
        }),
    }));
}

/**
 * A cold run's long tasks in which the main thread was busy for 50 ms or more: those with that
 * much CPU time, those the trace gives no CPU time for, and any the page saw but the trace
 * did not name. The rest waited for most of their length.
 */
export function busyLongTasks({ longTasks, traceLongTasks }) {
  const busy = traceLongTasks.filter((t) => t.cpuMs === null || t.cpuMs >= 50).length;
  return busy + Math.max(0, longTasks.length - traceLongTasks.length);
}

/**
 * Windows only: total CPU use and each process's use of the GPU's 3D engine, averaged over
 * 3 s, so a run says how shared the machine was. Null elsewhere or if the counters fail.
 */
export function machineLoad() {
  if (process.platform !== 'win32') return null;
  const script = `
$c = (Get-Counter '\\Processor(_Total)\\% Processor Time',
  '\\GPU Engine(*engtype_3D)\\Utilization Percentage' -SampleInterval 1 -MaxSamples 3).CounterSamples
$cpu = ($c | Where-Object Path -like '*processor(_total)*' | Measure-Object CookedValue -Average).Average
$gpu = @($c | Where-Object Path -like '*gpu engine*' |
  Group-Object { ($_.InstanceName -split '_')[1] } | ForEach-Object {
    $p = Get-Process -Id ([int]$_.Name) -ErrorAction SilentlyContinue
    $name = if ($p) { $p.ProcessName } else { 'pid ' + $_.Name }
    $pct = ($_.Group | Measure-Object CookedValue -Sum).Sum / 3
    [pscustomobject]@{ process = $name; percent = [math]::Round($pct, 1) }
  } | Where-Object percent -ge 0.5 | Sort-Object percent -Descending)
[pscustomobject]@{
  cpuPercent = [math]::Round($cpu, 1)
  gpu3dPercent = [math]::Round(($gpu | Measure-Object percent -Sum).Sum, 1)
  gpu3dByProcess = $gpu
} | ConvertTo-Json -Compress -Depth 3`;
  const result = spawnSync('powershell', ['-NoProfile', '-NonInteractive', '-Command', script], {
    encoding: 'utf8',
    timeout: 60_000,
  });
  try {
    return JSON.parse(result.stdout);
  } catch {
    return null;
  }
}

/**
 * A 450-node heatmap shaped like a route's corridor: a band 15 nodes tall that wanders over
 * 30 lattice columns, outlined by about 240 points as a real corridor is (not a rectangle,
 * so the worker's triangulation does real work), with weather that moves every hour.
 */
export function syntheticHeatmap(cols = 30, half = 7, hours = 49) {
  const [lat0, lon0, step, iMin, jMin] = [24, -125, 0.5, 15, 39];
  const swing = 3; // rows the corridor's centre line wanders to either side
  const centre = (x) => half + swing + swing * Math.sin((2 * Math.PI * x) / cols);
  const rows = 2 * (half + swing) + 1;
  const cells = [];
  for (let j = 0; j < cols; j++) {
    const middle = Math.round(centre(j));
    for (let i = middle - half; i <= middle + half; i++) cells.push([i, j]);
  }
  const n = cells.length;
  const levels = Buffer.alloc(4 * hours * n);
  const values = Buffer.alloc(4 * hours * n * 2);
  const nodes = Buffer.alloc(n * 2);
  for (const [k, [i, j]] of cells.entries()) nodes.writeUInt16LE(i * cols + j, 2 * k);
  for (let layer = 0; layer < 4; layer++) {
    for (let h = 0; h < hours; h++) {
      for (const [k, [i, j]] of cells.entries()) {
        const wave = Math.sin(i * 0.5 + h * 0.3 + layer) + Math.cos(j * 0.35 - h * 0.2);
        const level =
          (i * 7 + j * 3 + h) % 61 === 0 ? 5 : Math.max(0, Math.min(4, Math.round(wave + 2)));
        levels[(layer * hours + h) * n + k] = level;
        values.writeInt16LE(
          level === 5 ? -32768 : level * 97 + layer,
          2 * ((layer * hours + h) * n + k),
        );
      }
    }
  }
  // The band's edges half a cell beyond its outer nodes, sampled four times a column.
  const xs = Array.from({ length: 4 * cols + 1 }, (_, k) => k / 4 - 0.5);
  const at = (x, row) => [lon0 + (jMin + x) * step, lat0 + (iMin + row) * step];
  const ring = [
    ...xs.map((x) => at(x, centre(x) - half - 0.5)),
    ...xs.toReversed().map((x) => at(x, centre(x) + half + 0.5)),
  ];
  ring.push(ring[0]);
  return {
    routes: { routes: [{ id: 'A', coordinates: xs.map((x) => at(x, centre(x))) }] },
    heatmap: {
      lattice: { lat0, lon0, step_deg: step, i_min: iMin, j_min: jMin, rows, cols },
      nodes: nodes.toString('base64'),
      hours: Array.from({ length: hours }, (_, h) => ({
        offset_h: h,
        slot_start: new Date(Date.UTC(2026, 11, 8, 14 + h))
          .toISOString()
          .replace('.000Z', '+00:00'),
      })),
      levels: levels.toString('base64'),
      values: values.toString('base64'),
      corridor: { type: 'MultiPolygon', coordinates: [[ring]] },
      coverage: { nodes: n, unknown_nodes: 0, partial: false, retry_after_s: null },
      attribution: 'synthetic',
    },
  };
}

// Vite's own entry under this Node (no shell), so kill() stops the server itself.
const VITE = join(ROOT, 'node_modules', 'vite', 'bin', 'vite.js');

function build() {
  const result = spawnSync(process.execPath, [VITE, 'build', '--mode', 'harness'], {
    cwd: ROOT,
    stdio: 'inherit',
  });
  if (result.status !== 0) throw new Error('harness build failed');
}

async function startPreview() {
  const server = spawn(
    process.execPath,
    [VITE, 'preview', '--mode', 'harness', '--port', String(PORT), '--strictPort'],
    { cwd: ROOT, stdio: ['ignore', 'ignore', 'pipe'] },
  );
  let stderr = '';
  server.stderr.on('data', (chunk) => (stderr += chunk));
  for (let attempt = 0; attempt < 100 && server.exitCode === null; attempt++) {
    try {
      if ((await fetch(HARNESS)).ok) return server;
    } catch {
      // not listening yet
    }
    await new Promise((r) => setTimeout(r, 200));
  }
  server.kill();
  throw new Error(`vite preview did not answer on ${HARNESS}
${stderr}`);
}

/** Runs in the page before any script: long tasks and animation-frame gaps. */
function observe() {
  const w = /** @type {any} */ (window);
  w.__longTasks = [];
  w.__frames = [];
  new PerformanceObserver((list) => {
    for (const e of list.getEntries())
      w.__longTasks.push({ start: e.startTime, duration: e.duration });
  }).observe({ type: 'longtask', buffered: true });
  let last = 0;
  const tick = (t) => {
    if (last) w.__frames.push({ t, gap: t - last });
    last = t;
    requestAnimationFrame(tick);
  };
  requestAnimationFrame(tick);
}

const pause = (page, ms) => page.waitForTimeout(ms);

async function dragSlider(page) {
  const box = await page.getByLabel('Forecast hour').boundingBox();
  if (!box) throw new Error('no slider');
  const y = box.y + box.height / 2;
  const [left, right] = [box.x + 8, box.x + box.width - 8];
  await page.mouse.move(left, y);
  await page.mouse.down();
  for (const [from, to] of [
    [left, right],
    [right, left],
  ]) {
    for (let k = 1; k <= 96; k++) {
      await page.mouse.move(from + ((to - from) * k) / 96, y);
      await pause(page, FRAME_MS);
    }
  }
  await page.mouse.up();
}

async function play(page, ms) {
  const button = page.getByRole('button', { name: 'Play' });
  await button.click();
  await pause(page, ms);
  await page.getByRole('button', { name: 'Pause' }).click();
}

async function panAndZoom(page) {
  const viewport = page.viewportSize();
  const [cx, cy] = [viewport.width * 0.65, viewport.height * 0.45];
  for (const [dx, dy] of [
    [320, 0],
    [-320, 160],
    [0, -160],
  ]) {
    await page.mouse.move(cx, cy);
    await page.mouse.down();
    for (let k = 1; k <= 30; k++) {
      await page.mouse.move(cx + (dx * k) / 30, cy + (dy * k) / 30);
      await pause(page, FRAME_MS);
    }
    await page.mouse.up();
    await pause(page, 300);
  }
  await page.mouse.move(cx, cy);
  for (const delta of [-120, -120, -120, -120, -120, 120, 120, 120, 120, 120]) {
    await page.mouse.wheel(0, delta);
    await pause(page, 120);
  }
}

async function phase(page, name, body) {
  const start = await page.evaluate(() => performance.now());
  await body();
  await pause(page, 500); // let the last frames and any trailing work land in the window
  const end = await page.evaluate(() => performance.now());
  const { tasks, gaps } = await page.evaluate(
    ([s, e]) => {
      const w = /** @type {any} */ (window);
      return {
        tasks: w.__longTasks.filter((t) => t.start >= s && t.start <= e),
        gaps: w.__frames.filter((f) => f.t >= s && f.t <= e).map((f) => f.gap),
      };
    },
    [start, end],
  );
  gaps.sort((a, b) => a - b);
  const pct = (p) => gaps[Math.min(gaps.length - 1, Math.floor((p / 100) * gaps.length))] ?? 0;
  return {
    name,
    durationMs: Math.round(end - start),
    longTasks: tasks,
    frames: gaps.length,
    frameGapMs: { p50: pct(50), p95: pct(95), p99: pct(99), max: gaps.at(-1) ?? 0 },
    fpsMedian: gaps.length ? Math.round(1000 / pct(50)) : 0,
  };
}

/**
 * In the page: records the shader programs MapLibre links and times its render phases, so a
 * long task splits into render-loop work and the rest (worker replies, events, GC).
 * `draw` includes `heatmapLayer`; the other phases run one after another.
 */
function instrumentRender() {
  const w = /** @type {any} */ (window);
  const { map, heat } = w.__heatmapHarness.controller;
  w.__renders = [];
  w.__programs = [];
  let phases = null;
  const time = (obj, key, label) => {
    const original = obj[key].bind(obj);
    obj[key] = (...a) => {
      const t = performance.now();
      try {
        return original(...a);
      } finally {
        if (phases) phases[label] = (phases[label] ?? 0) + performance.now() - t;
      }
    };
  };
  time(map._renderTaskQueue, 'run', 'taskQueue');
  time(map.style, 'update', 'styleUpdate');
  time(map.style, '_updateSources', 'tileCover');
  time(map.style, '_updatePlacement', 'symbolPlacement');
  time(map.painter, 'render', 'draw');
  time(heat, 'render', 'heatmapLayer');
  const cache = map.painter.programCache;
  const getProgram = cache.getProgram.bind(cache);
  cache.getProgram = (variant) => {
    const before = cache.compiled.length;
    const program = getProgram(variant);
    if (cache.compiled.length > before) w.__programs.push(variant.name);
    return program;
  };
  const render = map._render.bind(map);
  map._render = (stamp) => {
    phases = {};
    const t = performance.now();
    try {
      return render(stamp);
    } finally {
      w.__renders.push({ start: t, duration: performance.now() - t, phases });
      phases = null;
    }
  };
}

/** In the page: the long tasks since `since`, each split into the render phases inside it. */
function attributeLongTasks(since) {
  const w = /** @type {any} */ (window);
  const round = (entries) => Object.fromEntries(entries.map(([k, v]) => [k, Math.round(v)]));
  return {
    programsLinked: w.__programs,
    longTasks: w.__longTasks
      .filter((t) => t.start >= since)
      .map((t) => {
        const renders = w.__renders.filter(
          (r) => r.start >= t.start && r.start < t.start + t.duration,
        );
        const ms = {};
        for (const r of renders)
          for (const [k, v] of Object.entries(r.phases)) ms[k] = (ms[k] ?? 0) + v;
        const inRender = renders.reduce((sum, r) => sum + r.duration, 0);
        ms.outsideRender = Math.max(0, t.duration - inRender);
        return {
          start: Math.round(t.start),
          duration: Math.round(t.duration),
          ms: round(Object.entries(ms)),
        };
      }),
  };
}

function launch(args) {
  const flags = ['--ignore-gpu-blocklist'];
  if (args.has('--uncapped')) flags.push('--disable-gpu-vsync', '--disable-frame-rate-limit');
  return chromium
    .launch({ headless: false, channel: process.env.PERF_CHANNEL ?? 'chrome', args: flags })
    .catch(() => chromium.launch({ headless: false, args: flags }));
}

/** Loads the harness in `page`, observed from its first script, and waits for its first frame. */
async function openHarness(page, args) {
  await page.addInitScript(observe);
  if (args.has('--blank-basemap')) {
    await page.route('https://tiles.openfreemap.org/**', (route) =>
      route.fulfill({ json: { version: 8, sources: {}, layers: [] } }),
    );
  }
  await page.goto(HARNESS);
  await page.waitForFunction(() => window.__heatmapHarness !== undefined, null, {
    timeout: 60_000,
  });
  await page.evaluate(
    () => new Promise((r) => window.__heatmapHarness.controller.map.once('idle', () => r())),
  );
}

/**
 * C: a fresh browser per run, so no shader program, tile or glyph is left from an earlier run,
 * then 20 wheel steps in at the map's centre (zoom ≈ 5 → 10, past the zoom 8 where positron's
 * dashed county boundaries start). Each run with the heatmap is followed by one with it hidden,
 * so the two see the same machine.
 */
async function coldZoom(args) {
  const runs = [];
  for (let k = 0; k < 2 * COLD_RUNS; k++) {
    const [run, heatmap] = [Math.floor(k / 2) + 1, k % 2 === 0];
    const browser = await launch(args);
    try {
      const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
      const page = await context.newPage();
      await openHarness(page, args);
      if (!heatmap) await page.getByLabel('Show heatmap').uncheck();
      await pause(page, 1_000); // the load's own trailing work is not the zoom's
      await page.evaluate(instrumentRender);
      const since = await page.evaluate(() => performance.now());
      const box = await page.locator('.maplibregl-canvas').boundingBox();
      if (!box) throw new Error('no map canvas');
      const tracePath = join(OUT, `cold-zoom-trace-${run}-${heatmap ? 'on' : 'hidden'}.json`);
      await browser.startTracing(page, { path: tracePath, categories: TRACE_CATEGORIES });
      await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2);
      for (let k = 0; k < 20; k++) {
        await page.mouse.wheel(0, -120);
        await pause(page, 40);
      }
      await pause(page, 1_500);
      await browser.stopTracing();
      const zoom = await page.evaluate(() => window.__heatmapHarness.controller.map.getZoom());
      runs.push({
        run,
        heatmap,
        zoom: Number(zoom.toFixed(1)),
        ...(await page.evaluate(attributeLongTasks, since)),
        traceLongTasks: namedLongTasks(JSON.parse(readFileSync(tracePath, 'utf8')).traceEvents),
      });
    } finally {
      await browser.close();
    }
  }
  return runs;
}

async function main() {
  const args = new Set(process.argv.slice(2));
  if (!args.has('--no-build')) build();
  mkdirSync(OUT, { recursive: true });
  const loadBefore = machineLoad();
  const server = await startPreview();
  const browser = await launch(args);
  try {
    const context = await browser.newContext({ viewport: { width: 1440, height: 900 } });
    const page = await context.newPage();
    // The display's own frame cadence on an empty page, to read the fps numbers against.
    const baseline = await page.evaluate(
      () =>
        new Promise((resolve) => {
          const gaps = [];
          let last = 0;
          const tick = (t) => {
            if (last) gaps.push(t - last);
            last = t;
            if (gaps.length < 120) requestAnimationFrame(tick);
            else resolve(gaps.sort((a, b) => a - b)[60]);
          };
          requestAnimationFrame(tick);
        }),
    );
    const synthetic = JSON.stringify(syntheticHeatmap());
    await page.route(`**/${SYNTHETIC}`, (route) =>
      route.fulfill({ body: synthetic, contentType: 'application/json' }),
    );
    await openHarness(page, args);
    const gpu = await page.evaluate(() => {
      const gl = window.__heatmapHarness.controller.map.painter.context.gl;
      const info = gl.getExtension('WEBGL_debug_renderer_info');
      return info ? gl.getParameter(info.UNMASKED_RENDERER_WEBGL) : gl.getParameter(gl.RENDERER);
    });

    const tracePath = join(OUT, 'slider-trace.json');
    const camera = await page.evaluate(() => {
      const map = window.__heatmapHarness.controller.map;
      return { center: map.getCenter().toArray(), zoom: map.getZoom() };
    });
    const scrubAndMove = async () => {
      await dragSlider(page);
      await play(page, 6_000);
      await panAndZoom(page);
    };
    await browser.startTracing(page, { path: tracePath, screenshots: true });
    const phases = [];
    phases.push(await phase(page, 'slider drag 0→48→0, play at 2 h/s, pan and zoom', scrubAndMove));
    // The control runs second, with the tiles already cached: it errs toward fewer long tasks,
    // so a heatmap phase that matches it is not hiding a cost the layer adds.
    const toggle = page.getByLabel('Show heatmap');
    await toggle.uncheck();
    await page.evaluate(
      (view) =>
        new Promise((resolve) => {
          const map = window.__heatmapHarness.controller.map;
          map.jumpTo(view);
          map.once('idle', () => resolve());
        }),
      camera,
    );
    const control = await phase(page, 'control: the same with the heatmap hidden', scrubAndMove);
    await toggle.check();
    phases.push(
      await phase(
        page,
        'corridor-shaped 450-node heatmap arrives (worker decode, upload, first frame)',
        async () => {
          await page.evaluate((src) => window.__heatmapHarness.load(src), `/${SYNTHETIC}`);
          await page.evaluate(
            () => new Promise((r) => requestAnimationFrame(() => requestAnimationFrame(r))),
          );
        },
      ),
    );
    phases.push(
      await phase(page, 'slider drag 0→48→0 on the 450-node heatmap', () => dragSlider(page)),
    );
    await browser.stopTracing();
    const userAgent = await page.evaluate(() => navigator.userAgent);
    await context.close(); // nothing left drawing while the cold runs measure
    const cold = await coldZoom(args);
    const loadAfter = machineLoad();

    const summary = {
      date: new Date().toISOString(),
      gpu,
      userAgent,
      idlePageFrameGapMs: baseline,
      phases,
      control,
      coldZoom: cold,
      machineLoad: { before: loadBefore, after: loadAfter },
      trace: tracePath,
    };
    writeFileSync(
      join(OUT, 'summary.json'),
      `${JSON.stringify(summary, null, 2)}
`,
    );
    console.log(
      `GPU: ${gpu}; empty-page frame gap ${baseline.toFixed(1)} ms (${Math.round(1000 / baseline)} fps)`,
    );
    const report = (verdict, p) => {
      console.log(
        `${verdict}  ${p.name}: ${p.longTasks.length} long tasks` +
          ` | ${p.frames} frames, median ${p.fpsMedian} fps, gap p95 ${p.frameGapMs.p95.toFixed(1)} ms,` +
          ` max ${p.frameGapMs.max.toFixed(1)} ms`,
      );
      for (const t of p.longTasks)
        console.log(`      long task at ${t.start.toFixed(0)} ms: ${t.duration.toFixed(0)} ms`);
    };
    for (const [k, p] of phases.entries()) {
      report(p.longTasks.length === 0 ? 'PASS' : 'FAIL', p);
      if (k === 0) report('BASE', control); // the first phase again, heatmap hidden
    }
    const withHeatmap = cold.filter((r) => r.heatmap);
    const busyRuns = withHeatmap.filter((r) => busyLongTasks(r) > 0).length;
    const programs = cold.reduce((n, r) => n + r.programsLinked.length, 0);
    const longRuns = (on) => cold.filter((r) => r.heatmap === on && r.longTasks.length > 0).length;
    const coldPass = busyRuns === 0 && programs === 0;
    console.log(
      `${coldPass ? 'PASS' : 'FAIL'}  first zoom-in after a cold load, ${COLD_RUNS} fresh browsers:` +
        ` a busy long task (50 ms of main-thread CPU) in ${busyRuns} runs | programs linked` +
        ` during the zooms: ${programs}`,
    );
    console.log(
      `INFO  the same runs by wall clock: long tasks in ${longRuns(true)} of ${COLD_RUNS} with the` +
        ` heatmap, ${longRuns(false)} of ${COLD_RUNS} with it hidden (paired, run for run)`,
    );
    const load = (l) =>
      l === null
        ? 'not measured'
        : `CPU ${l.cpuPercent}%, GPU 3D ${l.gpu3dPercent}%` +
          (l.gpu3dByProcess.length
            ? ` (${l.gpu3dByProcess.map((p) => `${p.process} ${p.percent}`).join(', ')})`
            : '');
    console.log(`LOAD  before the run: ${load(loadBefore)}; after: ${load(loadAfter)}`);
    const label = (r) => `${r.run} ${r.heatmap ? 'heatmap on' : 'heatmap hidden'}`;
    for (const r of cold) {
      for (const t of r.longTasks) {
        const split = Object.entries(t.ms)
          .filter(([, v]) => v > 0)
          .map(([k, v]) => `${k} ${v}`)
          .join(', ');
        console.log(`      run ${label(r)} (zoom ${r.zoom}): ${t.duration} ms (${split})`);
      }
      for (const t of r.traceLongTasks) {
        const cpu =
          t.cpuMs === null
            ? 'no CPU time in the trace'
            : `${t.cpuMs} ms CPU, ${Math.max(0, t.durationMs - Math.round(t.cpuMs))} ms waiting`;
        console.log(
          `      run ${label(r)} trace: ${t.durationMs} ms task (${cpu}): ${t.inside.join(' | ')}`,
        );
      }
      if (r.programsLinked.length)
        console.log(`      run ${label(r)} linked: ${r.programsLinked.join(', ')}`);
    }
    console.log(`Trace: ${tracePath} (open in Chrome DevTools > Performance)`);
    process.exitCode = phases.every((p) => p.longTasks.length === 0) && coldPass ? 0 : 1;
  } finally {
    await browser.close();
    server.kill();
  }
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  await main();
}
