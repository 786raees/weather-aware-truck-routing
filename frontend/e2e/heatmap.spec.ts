import { expect, test, type Page, type Route } from '@playwright/test';
import { readFileSync } from 'node:fs';
import { tokens } from '../src/design/tokens.ts';
import { mapTokens } from '../src/map/mapTokens.ts';
import {
  BACKGROUND,
  BLANK_STYLE,
  cellCentre,
  centreOn,
  contrastRatio,
  deltaE,
  distance,
  distanceToMix,
  distanceToNoTravel,
  HARNESS_URL,
  hideRoutes,
  isHeadlessReadbackNotice,
  noTravelDot,
  openHarness,
  overBackground,
  parseColour,
  pixelAt,
  project,
  ROUTE_LINE,
  rgb,
  type Rgb,
  screenshotPixels,
  serveStyleWithCredit,
  setHourInput,
  settle,
} from './harness.ts';

// Scenario nodes of the reference fixture (backend tests/api/scenarios.py).
const GUSTY = { lat: 35.5, lon: -101.5 }; // No Travel overall and wind at every hour
const LOW_WEST = { lat: 35.5, lon: -102.0 }; // GUSTY's west neighbour: Low on every layer
const SNOW = { lat: 36.5, lon: -102.0 }; // Low at +0 h; snow High from +6 h to +17 h
const GAP = { lat: 37.0, lon: -102.5 }; // no forecast: UNKNOWN at every hour
const OUTSIDE = { lat: 32.5, lon: -105.5 }; // south-west lattice cell, outside the corridor
const OKC = { lat: 35.5, lon: -97.5 }; // Oklahoma City: High overall at +0 h
const RATON = { lat: 37.0, lon: -104.5 }; // Raton: High overall at +0 h
// One node of each colour level at +0 h whose cell's centre half lies inside the corridor,
// each the one with the most neighbours of another level (the hardest case for FR-19).
const CENTRE_NODES = [
  ['low', { lat: 35.0, lon: -101.0 }],
  ['moderate', { lat: 39.0, lon: -98.0 }],
  ['high', OKC],
  ['high', RATON],
  ['severe', { lat: 35.0, lon: -101.5 }],
] as const;
const STEP = 0.5; // the reference fixture's lattice step, degrees

const reference = JSON.parse(
  readFileSync(new URL('../src/test/fixtures/api/reference.json', import.meta.url), 'utf8'),
) as {
  routes: { routes: { coordinates: [number, number][] }[] };
  heatmap: { corridor: { coordinates: [number, number][][][] } };
};
const routeA = reference.routes.routes[0]?.coordinates ?? [];
const [routeLon = 0, routeLat = 0] = routeA[Math.floor(routeA.length / 2)] ?? [];
const ON_ROUTE = { lon: routeLon, lat: routeLat };

const NEAR = 6; // RGB distance for "this colour", allowing for GPU rounding
const FAR = 25; // RGB distance for "clearly not this colour"
// STORY-12's darker risk palette puts a No Travel–Low colour mix within 21 of Moderate (Low
// weight 0.83), and lets a neighbour's 4% blend weight at the edge of a cell's centre half
// move a pixel 6.6 from the UNKNOWN hatch. Those two checks allow twice NEAR, which still
// tells a mix from a drawn level and the hatch from a neighbour's hue (55 or more away).
const PALETTE_NEAR = 2 * NEAR;

/** Counts calls to the layer's setters and the map's layer/source changes, and requests. */
async function spyOnMap(page: Page) {
  const requests: string[] = [];
  page.on('request', (request) => requests.push(request.url()));
  await page.evaluate(() => {
    const harness = window.__heatmapHarness;
    if (!harness) throw new Error('harness not ready');
    const { map, heat } = harness.controller;
    const counts: Record<string, number> = {};
    const hours: number[] = [];
    const wrap = (target: object, name: string, before?: (args: unknown[]) => void) => {
      const host = target as Record<string, (...args: unknown[]) => unknown>;
      const original = host[name];
      if (typeof original !== 'function') throw new Error(`no ${name}`);
      counts[name] = 0;
      host[name] = function (this: unknown, ...args: unknown[]) {
        counts[name] = (counts[name] ?? 0) + 1;
        before?.(args);
        return original.apply(this, args);
      };
    };
    wrap(heat, 'setHour', (args) => hours.push(Number(args[0])));
    for (const name of ['setData', 'setVariable', 'setVisible', 'setOpacity']) wrap(heat, name);
    for (const name of [
      'triggerRepaint',
      'addLayer',
      'removeLayer',
      'addSource',
      'removeSource',
      'setStyle',
    ]) {
      wrap(map, name);
    }
    wrap(window, 'fetch');
    Object.assign(window, { __spy: { counts, hours } });
  });
  const read = () =>
    page.evaluate(
      () =>
        (window as unknown as { __spy: { counts: Record<string, number>; hours: number[] } }).__spy,
    );
  return { requests, read };
}

test.describe('heatmap harness', () => {
  test.beforeEach(async ({ page }) => {
    await page.setViewportSize({ width: 1280, height: 800 });
  });

  test('loads, scrubs, plays and switches with no console error or warning', async ({ page }) => {
    const problems: string[] = [];
    page.on('console', (m) => {
      const problem = m.type() === 'error' || m.type() === 'warning';
      if (problem && !isHeadlessReadbackNotice(m.text())) problems.push(m.text());
    });
    page.on('pageerror', (error) => problems.push(error.message));
    await openHarness(page);
    await setHourInput(page, 24);
    await page.getByRole('button', { name: 'Play' }).click();
    await page.getByRole('button', { name: 'Pause' }).click();
    await page.getByLabel('Variable').selectOption('wind');
    await page.getByLabel('Show heatmap').uncheck();
    await settle(page);
    expect(problems).toEqual([]);
  });

  test('the hover readout says why it is empty while loading and while the heatmap is hidden', async ({
    page,
  }) => {
    const style = 'https://tiles.openfreemap.org/**';
    await page.route(style, () => {}); // the style never answers: the map stays loading
    await page.goto(`${HARNESS_URL}?fixture=reference`);
    await expect(page.getByText('The readout appears once the heatmap loads.')).toBeVisible();
    await page.unroute(style);
    await openHarness(page);
    const gusty = await centreOn(page, GUSTY, 7);
    await page.getByLabel('Show heatmap').uncheck();
    await page.mouse.move(gusty.x, gusty.y);
    await expect(page.getByText('Show the heatmap to read a node.')).toBeVisible();
    await page.getByLabel('Show heatmap').check(); // the pointer leaves the map to click
    await expect(page.getByText('Point at the corridor to read the nearest node.')).toBeVisible();
    await page.mouse.move(gusty.x, gusty.y);
    await expect(page.getByText(/^Overall:\sNo\sTravel/)).toBeVisible(); // NBSPs, hence \s
  });

  test('AC 2: the field is clipped to the corridor, above the basemap, below the route', async ({
    page,
  }) => {
    await openHarness(page);

    const gusty = await centreOn(page, GUSTY, 7);
    expect(distanceToNoTravel(await pixelAt(page, gusty))).toBeLessThan(NEAR);

    const outside = await centreOn(page, OUTSIDE, 7);
    expect(distance(await pixelAt(page, outside), BACKGROUND)).toBeLessThan(2);

    const route = await centreOn(page, ON_ROUTE, 7);
    expect(distance(await pixelAt(page, route), ROUTE_LINE)).toBeLessThan(NEAR);

    // Beside the line the field shows again: the line is on top, not the field missing.
    const beside = await pixelAt(page, { x: route.x + 40, y: route.y });
    expect(distance(beside, BACKGROUND)).toBeGreaterThan(FAR);
  });

  test('scrubbing the hour changes the colours at a node whose weather changes', async ({
    page,
  }) => {
    await openHarness(page);
    const snow = await centreOn(page, SNOW, 7);
    expect(distance(await pixelAt(page, snow), overBackground('low'))).toBeLessThan(NEAR);
    await setHourInput(page, 6);
    expect(distance(await pixelAt(page, snow), overBackground('high'))).toBeLessThan(NEAR);
    await setHourInput(page, 18);
    expect(distance(await pixelAt(page, snow), overBackground('low'))).toBeLessThan(NEAR);
  });

  test('AC 3: moving the hour only calls setHour and triggerRepaint, with no request', async ({
    page,
  }) => {
    await openHarness(page);
    const spy = await spyOnMap(page);

    const slider = page.getByLabel('Forecast hour');
    await slider.focus();
    for (let k = 0; k < 5; k++) await page.keyboard.press('ArrowRight');
    await page.keyboard.press('End');
    await page.keyboard.press('Home');
    await slider.fill('17');
    await settle(page);

    const { counts, hours } = await spy.read();
    expect(hours.at(-1)).toBe(17);
    expect(counts.setHour).toBeGreaterThan(0);
    expect(counts.triggerRepaint).toBeGreaterThan(0);
    for (const name of ['setData', 'setVariable', 'setVisible', 'setOpacity'])
      expect(counts[name], name).toBe(0);
    for (const name of ['addLayer', 'removeLayer', 'addSource', 'removeSource', 'setStyle']) {
      expect(counts[name], name).toBe(0);
    }
    expect(counts.fetch).toBe(0);
    expect(spy.requests).toEqual([]);
  });

  test('AC 4: switching the variable and the visibility make no request and no new layer', async ({
    page,
  }) => {
    await openHarness(page);
    const gusty = await centreOn(page, GUSTY, 7);
    const spy = await spyOnMap(page);

    await page.getByLabel('Variable').selectOption('rain');
    await settle(page);
    expect(distance(await pixelAt(page, gusty), overBackground('low'))).toBeLessThan(NEAR);

    await page.getByLabel('Show heatmap').uncheck();
    await settle(page);
    expect(distance(await pixelAt(page, gusty), BACKGROUND)).toBeLessThan(2);

    await page.getByLabel('Variable').selectOption('overall');
    await page.getByLabel('Show heatmap').check();
    await settle(page);
    expect(distanceToNoTravel(await pixelAt(page, gusty))).toBeLessThan(NEAR);

    const { counts } = await spy.read();
    expect(counts.setVariable).toBe(2);
    expect(counts.setVisible).toBe(2);
    for (const name of [
      'setData',
      'addLayer',
      'removeLayer',
      'addSource',
      'removeSource',
      'setStyle',
    ]) {
      expect(counts[name], name).toBe(0);
    }
    expect(counts.fetch).toBe(0);
    expect(spy.requests).toEqual([]);
  });

  test('AC 4: each variable draws its own level layer at the snow node at +6 h', async ({
    page,
  }) => {
    // There, overall and snow are High while wind and rain are Low, so a variable that reads
    // a neighbouring layer draws the wrong colour.
    await openHarness(page);
    await hideRoutes(page);
    await setHourInput(page, 6);
    const snow = await centreOn(page, SNOW, 7);
    for (const [variable, level] of [
      ['snow', 'high'],
      ['rain', 'low'],
      ['wind', 'low'],
      ['overall', 'high'],
    ] as const) {
      await page.getByLabel('Variable').selectOption(variable);
      await settle(page);
      expect(distance(await pixelAt(page, snow), overBackground(level)), variable).toBeLessThan(
        NEAR,
      );
    }
  });

  test('AC 5: an UNKNOWN node shows the hatch, never the LOW colour', async ({ page }) => {
    await openHarness(page);
    const low = overBackground('low');

    // Control: a Low node really draws the LOW colour, so the comparison below means something.
    const snow = await centreOn(page, SNOW, 7.5);
    expect(distance(await pixelAt(page, snow), low)).toBeLessThan(NEAR);

    const gap = await centreOn(page, GAP, 7.5);
    const block = [];
    for (let dy = -4; dy <= 4; dy++)
      for (let dx = -4; dx <= 4; dx++) block.push({ x: gap.x + dx, y: gap.y + dy });
    const pixels = await screenshotPixels(page, block);
    for (const pixel of pixels) expect(distance(pixel, low)).toBeGreaterThan(FAR);
    // Stripes and gaps both appear: a pattern, not a flat fill.
    const stripe = overBackground('unknown');
    expect(pixels.some((p) => distance(p, stripe) < 2 * NEAR)).toBe(true);
    expect(pixels.some((p) => distance(p, BACKGROUND) < FAR && distance(p, stripe) > FAR)).toBe(
      true,
    );
  });

  test('FR-19: the centre half of each level’s cell shows that level’s colour', async ({
    page,
  }) => {
    await openHarness(page);
    await hideRoutes(page);
    for (const [level, node] of CENTRE_NODES) {
      await centreOn(page, node, 7.5);
      const pixels = await screenshotPixels(page, await cellCentre(page, node, STEP));
      const worst = Math.max(...pixels.map((p) => deltaE(p, overBackground(level))));
      expect(worst, `${level} at ${node.lat}, ${node.lon}`).toBeLessThan(5);
    }
  });

  test('between No Travel and Low nodes the band blends their colours, never their levels', async ({
    page,
  }) => {
    await openHarness(page);
    await hideRoutes(page);
    await centreOn(page, { lat: GUSTY.lat, lon: (GUSTY.lon + LOW_WEST.lon) / 2 }, 7.5);
    // Points across the band, in cells west of the No Travel node; the midline is at 0.5.
    const half = mapTokens.heatBlendHalfWidth;
    const targets = [0.5 - half / 2, 0.5, 0.5 + half / 2].map((cells) => GUSTY.lon - cells * STEP);
    // Each target's whole device pixel, and the longitude at that pixel's centre.
    const samples = await page.evaluate(
      ({ lat, lons }) => {
        const map = window.__heatmapHarness?.controller.map;
        if (!map) throw new Error('harness not ready');
        const box = map.getContainer().getBoundingClientRect();
        return lons.map((lon) => {
          const p = map.project([lon, lat]);
          const [x, y] = [Math.round(box.left + p.x), Math.round(box.top + p.y)];
          return { x, y, lon: map.unproject([x + 0.5 - box.left, y + 0.5 - box.top]).lng };
        });
      },
      { lat: GUSTY.lat, lons: targets },
    );
    const pixels = await screenshotPixels(page, samples);
    const [noTravel, dot, low] = [overBackground('noTravel'), noTravelDot(), overBackground('low')];
    for (const [k, { lon }] of samples.entries()) {
      const cells = (GUSTY.lon - lon) / STEP;
      const t = Math.min(1, Math.max(0, (cells - (0.5 - half)) / (2 * half)));
      const w = t * t * (3 - 2 * t); // the shader's smoothstep: the Low node's weight
      // Premultiplied colours drawn over the ground mix linearly: a point on the line between
      // the two levels' colours. Averaging the levels (4 and 0) would draw Severe, High or
      // Moderate here instead.
      const mix = (a: Rgb) =>
        [0, 1, 2].map((c) => (a[c] ?? 0) * (1 - w) + (low[c] ?? 0) * w) as unknown as Rgb;
      const pixel = pixels[k] ?? BACKGROUND;
      const label = `${cells.toFixed(3)} cells west, Low weight ${w.toFixed(2)}`;
      // The No Travel side may fall on one of its dots: between the two mixes.
      expect(distanceToMix(pixel, mix(noTravel), mix(dot)), label).toBeLessThan(NEAR);
      expect(distance(pixel, overBackground('high')), label).toBeGreaterThan(PALETTE_NEAR);
      expect(distance(pixel, overBackground('moderate')), label).toBeGreaterThan(PALETTE_NEAR);
    }
  });

  test('a lone UNKNOWN node keeps its full hatch across the centre of its cell', async ({
    page,
  }) => {
    await openHarness(page);
    await hideRoutes(page);
    await centreOn(page, GAP, 7.5);
    const stripe = overBackground('unknown');
    const gap = overBackground('unknown', mapTokens.hatchGapAlpha);
    const pixels = await screenshotPixels(page, await cellCentre(page, GAP, STEP));
    // Only the hatch's own two colours and their anti-aliased mix: no neighbour's hue.
    for (const pixel of pixels) {
      expect(distanceToMix(pixel, gap, stripe)).toBeLessThan(PALETTE_NEAR);
    }
    expect(pixels.some((p) => distance(p, stripe) < NEAR)).toBe(true);
    expect(pixels.some((p) => distance(p, gap) < NEAR)).toBe(true);
  });

  test('No Travel dots stay inside the No Travel cell: its neighbours carry none', async ({
    page,
  }) => {
    await openHarness(page);
    await hideRoutes(page);
    const period = mapTokens.noTravelMarkPeriodPx;
    const side = 2 * period + 1;
    const square = ({ x, y }: { x: number; y: number }) =>
      Array.from({ length: side ** 2 }, (_, k) => ({
        x: x - period + (k % side),
        y: y - period + Math.floor(k / side),
      }));
    // The largest gap between a pixel and the mean of the four pixels half a dot period away:
    // about 0 over a smooth blend, the dot's own contrast where a dot sits.
    const dotContrast = (pixels: Rgb[]) => {
      const half = period / 2;
      const at = (i: number, j: number): Rgb => pixels[j * side + i] ?? BACKGROUND;
      let worst = 0;
      for (let j = half; j < side - half; j++) {
        for (let i = half; i < side - half; i++) {
          const around = [at(i - half, j), at(i + half, j), at(i, j - half), at(i, j + half)];
          const mean = [0, 1, 2].map((c) => around.reduce((a, p) => a + (p[c] ?? 0), 0) / 4);
          worst = Math.max(worst, distance(at(i, j), mean as unknown as Rgb));
        }
      }
      return worst;
    };
    const centre = await centreOn(page, GUSTY, 7.5);
    expect(dotContrast(await screenshotPixels(page, square(centre)))).toBeGreaterThan(20);
    // 0.68 cell from the No Travel node, inside the Low node west of it and the Severe node
    // south of it, where the No Travel node still has about 13% of the weight.
    for (const at of [
      { lat: GUSTY.lat, lon: GUSTY.lon - 0.68 * STEP },
      { lat: GUSTY.lat - 0.68 * STEP, lon: GUSTY.lon },
    ]) {
      const point = await project(page, at);
      const pixels = await screenshotPixels(page, square(point));
      expect(dotContrast(pixels), `${at.lat}, ${at.lon}`).toBeLessThan(3);
    }
  });

  test('No Travel cells carry sparse dots, and a High cell none', async ({ page }) => {
    await openHarness(page);
    await hideRoutes(page);
    // A square of two dot periods at the cell's centre holds whole dots and the gaps between.
    const period = mapTokens.noTravelMarkPeriodPx;
    const square = (x: number, y: number) =>
      Array.from({ length: (2 * period + 1) ** 2 }, (_, k) => ({
        x: x - period + (k % (2 * period + 1)),
        y: y - period + Math.floor(k / (2 * period + 1)),
      }));
    const gusty = await centreOn(page, GUSTY, 7.5);
    const dotted = await screenshotPixels(page, square(gusty.x, gusty.y));
    for (const pixel of dotted) expect(distanceToNoTravel(pixel)).toBeLessThan(NEAR);
    const [plain, dot] = [overBackground('noTravel'), noTravelDot()];
    const onDots = dotted.filter((p) => distance(p, dot) < NEAR).length;
    const between = dotted.filter((p) => distance(p, plain) < NEAR).length;
    expect(onDots).toBeGreaterThan(0);
    expect(between).toBeGreaterThan(onDots * 4); // sparse: mostly the plain colour

    const okc = await centreOn(page, OKC, 7.5);
    const high = overBackground('high');
    for (const pixel of await screenshotPixels(page, square(okc.x, okc.y)))
      expect(distance(pixel, high)).toBeLessThan(NEAR);
  });

  test('a heatmap with no forecast at all is hatched everywhere', async ({ page }) => {
    await openHarness(page, 'withheld');
    const point = await centreOn(page, GUSTY, 7);
    const pixels = await screenshotPixels(
      page,
      [-3, -2, -1, 0, 1, 2, 3].map((d) => ({ x: point.x + d, y: point.y })),
    );
    for (const pixel of pixels) expect(distance(pixel, overBackground('low'))).toBeGreaterThan(FAR);
    expect(pixels.some((p) => distance(p, overBackground('unknown')) < 2 * NEAR)).toBe(true);
  });

  test('on a phone the corridor fits above the credit, which folds on input to its (i) button', async ({
    page,
  }) => {
    await page.setViewportSize({ width: 360, height: 640 });
    await serveStyleWithCredit(page);
    await page.goto(`${HARNESS_URL}?fixture=reference`);
    await page.waitForFunction(() => window.__heatmapHarness !== undefined);
    await settle(page);
    const attribution = page.locator('.maplibregl-ctrl-attrib');
    const box = await attribution.boundingBox();
    if (!box) throw new Error('no attribution');
    expect(box.height).toBeGreaterThan(30); // still open: the fit made room for two lines
    const points = reference.heatmap.corridor.coordinates.flatMap((polygon) => polygon[0] ?? []);
    const south = Math.min(...points.map(([, lat]) => lat));
    const west = Math.min(...points.map(([lon]) => lon));
    expect((await project(page, { lon: west, lat: south })).y).toBeLessThan(box.y);
    // In the tokens' muted text, links included, so the credit has one weight.
    const muted = `rgb(${rgb(tokens.color.textMuted).join(', ')})`;
    for (const part of [
      attribution.locator('.maplibregl-ctrl-attrib-inner'),
      attribution.locator('a').first(),
    ]) {
      expect(await part.evaluate((node) => getComputedStyle(node).color)).toBe(muted);
    }
    // No timer folds it (that shift counted as CLS): it waits for input on the map.
    await page.waitForTimeout(6000);
    await expect(attribution).toHaveClass(/maplibregl-compact-show/);
    await page.locator('.maplibregl-canvas').click({ position: { x: 180, y: 100 } });
    await expect(attribution).not.toHaveClass(/maplibregl-compact-show/);
    expect((await attribution.boundingBox())?.height).toBeLessThan(30);
    // The (i) button opens it again.
    await page.getByTitle('Toggle attribution').click();
    await expect(attribution).toHaveClass(/maplibregl-compact-show/);
  });

  test('the credit has its final size from the first frame, so nothing shifts on load', async ({
    page,
  }) => {
    await page.setViewportSize({ width: 360, height: 740 });
    await page.addInitScript(() => {
      const shifts: string[] = [];
      Object.assign(window, { __shifts: shifts });
      new PerformanceObserver((list) => {
        for (const entry of list.getEntries()) {
          const shift = entry as unknown as { value: number; sources: { node: Node | null }[] };
          const nodes = shift.sources.map(({ node }) => (node as Element | null)?.className);
          shifts.push(`${shift.value.toFixed(4)} ${nodes.join(', ')}`);
        }
      }).observe({ type: 'layout-shift', buffered: true });
    });
    await serveStyleWithCredit(page);
    await page.goto(`${HARNESS_URL}?fixture=reference`);
    await page.waitForFunction(() => window.__heatmapHarness !== undefined);
    await settle(page);
    // One credit each: MapLibre drops the style's copy of OpenFreeMap's.
    await expect(page.locator('.maplibregl-ctrl-attrib-inner')).toHaveText(
      'MapLibre | OpenFreeMap © OpenMapTiles Data from OpenStreetMap',
    );
    const shifts = await page.evaluate(
      () => (window as unknown as { __shifts: string[] }).__shifts,
    );
    expect(shifts).toEqual([]);
  });

  test('on a phone the long trip’s field shows beside its route lines, which thin out', async ({
    page,
  }) => {
    await page.setViewportSize({ width: 360, height: 740 });
    await openHarness(page, 'long_trip');
    const zoom = await page.evaluate(() => window.__heatmapHarness?.controller.map.getZoom());
    expect(zoom).toBeLessThan(mapTokens.routeThinZoom); // the whole trip: the thinnest lines
    const map = await page.locator('.maplibregl-canvas').boundingBox();
    if (!map) throw new Error('no map');
    const points = Array.from(
      { length: Math.floor(map.width / 2) * Math.floor(map.height / 2) },
      (_, k) => ({
        x: map.x + 2 * (k % Math.floor(map.width / 2)),
        y: map.y + 2 * Math.floor(k / Math.floor(map.width / 2)),
      }),
    );
    // A heat pixel is none of the basemap, the line, its casing, or their antialiased mixes.
    const surface = rgb(tokens.color.surface);
    const heat = async () =>
      (await screenshotPixels(page, points)).filter(
        (p) =>
          distance(p, BACKGROUND) > FAR &&
          distanceToMix(p, ROUTE_LINE, surface) > FAR &&
          distanceToMix(p, ROUTE_LINE, BACKGROUND) > FAR &&
          distanceToMix(p, surface, BACKGROUND) > FAR,
      ).length;
    const withLines = await heat();
    await hideRoutes(page);
    const field = await heat();
    // 56% of the field shows beside the thin lines; full-width (3 and 6 px) lines left 21%.
    expect(withLines).toBeGreaterThan(0.4 * field);
  });

  test('at 768 portrait the camera fits the corridor above the panel, across the map', async ({
    page,
  }) => {
    await page.setViewportSize({ width: 768, height: 1024 });
    await openHarness(page);
    const points = reference.heatmap.corridor.coordinates.flatMap((polygon) => polygon[0] ?? []);
    const lons = points.map(([lon]) => lon);
    const lats = points.map(([, lat]) => lat);
    const [south, north] = [Math.min(...lats), Math.max(...lats)];
    const [west, east] = [Math.min(...lons), Math.max(...lons)];
    const bottomLeft = await project(page, { lon: west, lat: south });
    const topRight = await project(page, { lon: east, lat: north });
    const panel = await page.getByRole('region', { name: /Heatmap harness/ }).boundingBox();
    if (!panel) throw new Error('no panel');
    expect(bottomLeft.y).toBeLessThan(panel.y); // the whole corridor is above the panel
    expect(topRight.y).toBeGreaterThan(0);
    expect(topRight.x - bottomLeft.x).toBeGreaterThan(768 / 2); // not squeezed into a column
  });

  test('Tab reaches the controls before the map, whose canvas shows the focus ring', async ({
    page,
  }) => {
    await openHarness(page);
    const order: string[] = [];
    for (let k = 0; k < 6; k++) {
      await page.keyboard.press('Tab');
      order.push(
        await page.evaluate(() => {
          const el = document.activeElement;
          return (
            el?.getAttribute('aria-label') ?? el?.closest('label')?.textContent ?? el?.id ?? ''
          );
        }),
      );
    }
    expect(order[0]).toMatch(/^Fixture/);
    expect(order[5]).toBe('Map'); // MapLibre's canvas label, after the five controls
    const outline = await page
      .locator('.maplibregl-canvas')
      .evaluate((el) => getComputedStyle(el).outline);
    const [r, g, b] = [1, 3, 5].map((k) => parseInt(tokens.color.focus.slice(k, k + 2), 16));
    expect(outline).toContain(`rgb(${r}, ${g}, ${b})`);
    expect(outline).toContain('solid');
    expect(outline).toContain('3px'); // one px more than the controls' ring, over the busy map

    // MapLibre's attribution toggle comes next, with the same ring instead of its own glow.
    await page.keyboard.press('Tab');
    const toggle = await page.evaluate(() => {
      const el = document.activeElement;
      const style = el ? getComputedStyle(el) : null;
      const inControl = el?.closest('.maplibregl-ctrl') !== null;
      return { inControl, outline: style?.outline, shadow: style?.boxShadow };
    });
    expect(toggle.inControl).toBe(true);
    expect(toggle.outline).toContain(`rgb(${r}, ${g}, ${b})`);
    expect(toggle.shadow).toBe('none');
  });

  // CI's Linux runners have neither Inter nor Segoe UI, so the panel is also checked in a
  // wide font: Verdana, or DejaVu Sans where Verdana is missing.
  const WIDE_FONT = "Verdana, 'DejaVu Sans', sans-serif";
  for (const width of [360, 768, 1280]) {
    for (const font of [undefined, WIDE_FONT]) {
      test(`at ${width} px${font ? ' in a wide font' : ''} the panel keeps one height, and the toast and the alert one width`, async ({
        page,
      }) => {
        if (font) {
          await page.addInitScript((family) => {
            document.addEventListener('DOMContentLoaded', () => {
              const style = document.createElement('style');
              style.textContent = `* { font-family: ${family} !important; }`;
              document.head.append(style);
            });
          }, font);
        }
        await page.setViewportSize({ width, height: 800 });
        const style = 'https://tiles.openfreemap.org/**';
        const panel = page.getByRole('region', { name: /Heatmap harness/ });
        const measure = async () => ({
          panel: (await panel.boundingBox())?.height,
          status: (await page.locator('[role=status], [role=alert]').boundingBox())?.width,
        });
        await page.route(style, () => {}); // the style never answers: the map stays loading
        await page.goto(`${HARNESS_URL}?fixture=reference`);
        await expect(page.getByText(/^Loading the map/)).toBeVisible();
        const loading = await measure();
        await page.unroute(style);
        await page.route(style, (route) => route.abort('internetdisconnected'));
        await page.reload();
        await expect(page.getByRole('alert')).toBeVisible();
        const error = await measure();
        await page.unroute(style);
        await openHarness(page);
        const ready = (await panel.boundingBox())?.height;
        // The longest summary: a partial heatmap on a 2° lattice with many Unknown nodes.
        await openHarness(page, 'long_trip');
        await expect(
          panel.getByText('2° lattice · 109 nodes · 38 Unknown · partial'),
        ).toBeVisible();
        const longest = (await panel.boundingBox())?.height;
        expect(error.panel).toBeCloseTo(loading.panel ?? NaN, 1);
        expect(ready).toBeCloseTo(loading.panel ?? NaN, 1);
        expect(longest).toBeCloseTo(loading.panel ?? NaN, 1);
        const [gap, column] = [parseFloat(tokens.space[4]), parseFloat(tokens.space[8])];
        expect(loading.status).toBeCloseTo(Math.min(width - 2 * gap, 20 * column), 1);
        expect(error.status).toBeCloseTo(loading.status ?? NaN, 1);
      });
    }
  }

  test('below 480 px the panel is tighter, and every control keeps its 44 px target', async ({
    page,
  }) => {
    await page.setViewportSize({ width: 480, height: 800 });
    await openHarness(page);
    const panel = page.getByRole('region', { name: /Heatmap harness/ });
    const wide = (await panel.boundingBox())?.height ?? 0;
    await page.setViewportSize({ width: 360, height: 800 });
    expect((await panel.boundingBox())?.height).toBeLessThan(wide - 24);
    // The fixture label sits beside its select, within its height, not above it.
    const label = await page.getByText('Fixture', { exact: true }).boundingBox();
    const select = await page.getByLabel('Fixture').boundingBox();
    if (!label || !select) throw new Error('no fixture field');
    expect(label.y).toBeGreaterThanOrEqual(select.y);
    expect(label.y + label.height).toBeLessThanOrEqual(select.y + select.height);
    for (const control of [
      page.getByLabel('Fixture'),
      page.getByLabel('Forecast hour'),
      page.getByRole('button', { name: 'Play' }),
      page.getByLabel('Variable'),
      page.locator('label', { hasText: 'Show heatmap' }),
    ]) {
      expect((await control.boundingBox())?.height).toBeGreaterThanOrEqual(44);
    }
  });

  test('the panel is 416 px wide, padding included', async ({ page }) => {
    await openHarness(page);
    const panel = await page.getByRole('region', { name: /Heatmap harness/ }).boundingBox();
    expect(panel?.width).toBe(416);
  });

  test('the select and button edges keep 3:1 against the panel and their fill', async ({
    page,
  }) => {
    await openHarness(page);
    for (const control of [
      page.getByLabel('Variable'),
      page.getByRole('button', { name: 'Play' }),
    ]) {
      const edge = parseColour(await control.evaluate((el) => getComputedStyle(el).boxShadow));
      // WCAG 1.4.11: against the panel outside the edge and the control's fill inside it.
      expect(contrastRatio(edge, rgb(tokens.color.surface))).toBeGreaterThanOrEqual(3);
      expect(contrastRatio(edge, rgb(tokens.color.bg))).toBeGreaterThanOrEqual(3);
    }
  });

  test('the Show heatmap checkbox takes clicks across a 44 px square around it', async ({
    page,
  }) => {
    await openHarness(page);
    const checkbox = page.getByLabel('Show heatmap');
    const box = await checkbox.boundingBox();
    if (!box) throw new Error('no checkbox');
    const [x, y] = [box.x + box.width / 2, box.y + box.height / 2];
    // The square's corners (ARCHITECTURE §5.5: targets ≥ 44 px), each a click that toggles.
    let checked = true;
    for (const [dx, dy] of [
      [-21, -21],
      [21, -21],
      [-21, 21],
      [21, 21],
    ] as const) {
      await page.mouse.click(x + dx, y + dy);
      checked = !checked;
      await expect(checkbox, `${dx}, ${dy}`).toBeChecked({ checked });
    }
  });

  test('the moving fixture carries a storm across the corridor as the hour moves', async ({
    page,
  }) => {
    // The storm band moves east 0.2°/h from 106°W: over Raton at +7 h, over OKC at +42 h.
    await openHarness(page, 'moving');
    await hideRoutes(page);
    await setHourInput(page, 7);
    expect(distanceToNoTravel(await pixelAt(page, await centreOn(page, RATON, 7)))).toBeLessThan(
      NEAR,
    );
    expect(distanceToNoTravel(await pixelAt(page, await centreOn(page, OKC, 7)))).toBeGreaterThan(
      FAR,
    );
    await setHourInput(page, 42);
    expect(distanceToNoTravel(await pixelAt(page, await centreOn(page, OKC, 7)))).toBeLessThan(
      NEAR,
    );
    expect(distanceToNoTravel(await pixelAt(page, await centreOn(page, RATON, 7)))).toBeGreaterThan(
      FAR,
    );
  });

  test('the corridor edge fades over a device pixel instead of stair-stepping', async ({
    page,
  }) => {
    await openHarness(page);
    await hideRoutes(page);
    // The longest edge of the corridor's first outer ring, scanned across its middle.
    const ring = reference.heatmap.corridor.coordinates[0]?.[0] ?? [];
    const edges = ring.slice(1).map((b, k) => [ring[k] ?? b, b] as const);
    const length = ([a, b]: (typeof edges)[number]) => Math.hypot(b[0] - a[0], b[1] - a[1]);
    const [a, b] = edges.reduce((best, e) => (length(e) > length(best) ? e : best));
    const mid = await centreOn(page, { lon: (a[0] + b[0]) / 2, lat: (a[1] + b[1]) / 2 }, 8);
    const [pa, pb] = [
      await project(page, { lon: a[0], lat: a[1] }),
      await project(page, { lon: b[0], lat: b[1] }),
    ];
    const along = Math.hypot(pb.x - pa.x, pb.y - pa.y);
    const normal = { x: -(pb.y - pa.y) / along, y: (pb.x - pa.x) / along };
    const scan = Array.from({ length: 13 }, (_, k) => ({
      x: mid.x + normal.x * (k - 6),
      y: mid.y + normal.y * (k - 6),
    }));
    let pixels = await screenshotPixels(page, scan);
    if (distance(pixels[0] ?? BACKGROUND, BACKGROUND) < NEAR) pixels = pixels.reverse(); // field first
    const [field, ground] = [pixels[0] ?? BACKGROUND, pixels.at(-1) ?? BACKGROUND];
    expect(distance(ground, BACKGROUND)).toBeLessThan(NEAR);
    expect(distance(field, BACKGROUND)).toBeGreaterThan(FAR);
    // At least one pixel is a partial mix of the two, not one or the other.
    const partial = pixels.filter(
      (p) =>
        distanceToMix(p, ground, field) < NEAR &&
        distance(p, ground) > 0.15 * distance(field, ground) &&
        distance(p, field) > 0.15 * distance(field, ground),
    );
    expect(partial.length).toBeGreaterThan(0);
  });

  test('the story’s path without the trailing slash opens the harness', async ({ page }) => {
    await page.route('https://tiles.openfreemap.org/**', (route) =>
      route.fulfill({ json: BLANK_STYLE }),
    );
    await page.goto(`${HARNESS_URL.replace(/\/$/, '')}?fixture=withheld`);
    await expect(page).toHaveURL(`${HARNESS_URL}?fixture=withheld`);
    await expect(page.getByRole('heading', { name: /Heatmap harness/ })).toBeVisible();
    await page.waitForFunction(() => window.__heatmapHarness !== undefined);
    await expect(page.getByLabel('Fixture')).toHaveValue('withheld');
  });

  test('an unknown fixture name fails at once, with the list asking for a choice', async ({
    page,
  }) => {
    const started = Date.now();
    await page.goto(`${HARNESS_URL}?fixture=nope`);
    await expect(page.getByRole('alert')).toHaveText(
      'Unknown fixture. There is no fixture named “nope”. Choose one from the list.',
    );
    expect(Date.now() - started).toBeLessThan(3_000); // not after the map has loaded
    await expect(page.getByRole('button', { name: 'Retry' })).toHaveCount(0);
    await expect(page.getByLabel('Fixture')).toHaveValue('');
    await expect(page.getByLabel('Fixture').locator('option:checked')).toHaveText(
      'Choose a fixture',
    );
  });

  test('an alert reads apart from the loading toast by its edge and weight, in no risk colour', async ({
    page,
  }) => {
    // The attribute, not getByRole: the panel's outputs have the status role too.
    const look = (role: 'status' | 'alert') =>
      page.locator(`[role=${role}]`).evaluate((node) => {
        const style = getComputedStyle(node);
        return [style.borderInlineStartWidth, style.borderInlineStartColor, style.fontWeight];
      });
    await page.route('https://tiles.openfreemap.org/**', () => {}); // the map stays loading
    await page.goto(`${HARNESS_URL}?fixture=reference`);
    expect((await look('status'))[0]).toBe('0px');
    expect((await look('status'))[2]).toBe('400');
    await page.goto(`${HARNESS_URL}?fixture=nope`);
    await expect(page.getByRole('alert')).toHaveText(/^Unknown fixture\. /);
    const text = `rgb(${rgb(tokens.color.text).join(', ')})`;
    expect(await look('alert')).toEqual([tokens.space[1], text, '600']);
  });

  test('the disabled Play, Variable and Show heatmap controls share one muted look', async ({
    page,
  }) => {
    await page.goto(`${HARNESS_URL}?fixture=nope`); // no map, so every control stays disabled
    const check = page.locator('label', {
      has: page.getByRole('checkbox', { name: 'Show heatmap' }),
    });
    const looks = await Promise.all(
      [page.getByRole('button', { name: 'Play' }), page.getByLabel('Variable'), check].map((el) =>
        el.evaluate((node) => {
          const style = getComputedStyle(node);
          return [style.color, style.backgroundColor, style.opacity, style.cursor];
        }),
      ),
    );
    const muted = `rgb(${rgb(tokens.color.textMuted).join(', ')})`;
    for (const look of looks) {
      expect(look).toEqual([muted, 'rgba(0, 0, 0, 0)', '1', 'not-allowed']);
    }
  });

  for (const [failure, answer, said] of [
    ['answers 500', (route: Route) => route.fulfill({ status: 500, body: 'down' }), 'HTTP 500'],
    ['is unreachable', (route: Route) => route.abort('internetdisconnected'), 'no response'],
  ] as const) {
    test(`when the basemap style ${failure}, the page shows the error and Retry recovers`, async ({
      page,
    }) => {
      await page.route('https://tiles.openfreemap.org/**', answer);
      await page.goto(`${HARNESS_URL}?fixture=reference`);
      const alert = page.getByRole('alert');
      await expect(alert).toContainText(
        `Basemap unavailable. The basemap did not load (${said} from tiles.openfreemap.org). Check the connection, then retry.`,
      );
      await expect(page.getByText(/^Loading the map/)).toHaveCount(0);

      await page.unroute('https://tiles.openfreemap.org/**');
      await page.route('https://tiles.openfreemap.org/**', (route) =>
        route.fulfill({ json: BLANK_STYLE }),
      );
      await alert.getByRole('button', { name: 'Retry' }).click();
      await page.waitForFunction(() => window.__heatmapHarness !== undefined);
      await expect(page.getByRole('alert')).toHaveCount(0);
    });
  }

  test('renders the 2.0° lattice of a long trip', async ({ page }) => {
    await openHarness(page, 'long_trip');
    await expect(page.getByText(/^2° lattice · 109 nodes/)).toBeVisible();
    const field = await project(page, { lon: -122.33, lat: 47.6 }); // Seattle, the origin
    expect(distance(await pixelAt(page, field), BACKGROUND)).toBeGreaterThan(FAR);
  });
});

test.describe('heatmap harness with reduced motion', () => {
  /** Freezes performance.now so the first frame after an hour change sees uMix as set
   * by setHour itself (0 with a cross-fade); records every uMix the layer uploads. */
  async function uMixAfterHourChange(page: Page, hour: number): Promise<number[]> {
    await page.addInitScript(() => {
      const names = new WeakMap<WebGLUniformLocation, string>();
      const mixes: number[] = [];
      const proto = WebGL2RenderingContext.prototype;
      const getUniformLocation = proto.getUniformLocation;
      proto.getUniformLocation = function (program, name) {
        const location = getUniformLocation.call(this, program, name);
        if (location) names.set(location, name);
        return location;
      };
      const uniform1f = proto.uniform1f;
      proto.uniform1f = function (location, value) {
        if (location && names.get(location) === 'uMix') mixes.push(value);
        uniform1f.call(this, location, value);
      };
      Object.assign(window, { __uMix: mixes });
    });
    await openHarness(page);
    await page.evaluate(() => {
      const frozen = performance.now();
      Object.assign(window, { __realNow: performance.now.bind(performance) });
      performance.now = () => frozen;
      (window as unknown as { __uMix: number[] }).__uMix.length = 0;
    });
    await page.getByLabel('Forecast hour').fill(String(hour));
    // Two animation frames: the throttled setHour, then the map frame that draws it.
    await page.evaluate(
      () =>
        new Promise((r) =>
          requestAnimationFrame(() => requestAnimationFrame(() => requestAnimationFrame(r))),
        ),
    );
    return page.evaluate(() => {
      const w = window as unknown as { __uMix: number[]; __realNow: () => number };
      performance.now = w.__realNow;
      return [...w.__uMix];
    });
  }

  test.describe('reduce', () => {
    test.use({ reducedMotion: 'reduce' });
    test('AC 8: an hour change is instant, with no intermediate uMix frame', async ({ page }) => {
      const mixes = await uMixAfterHourChange(page, 6);
      expect(mixes.length).toBeGreaterThan(0);
      expect(mixes.every((m) => m === 1)).toBe(true);
    });

    test('the loading toast draws no moving bar', async ({ page }) => {
      await page.route('https://tiles.openfreemap.org/**', () => {});
      await page.goto(`${HARNESS_URL}?fixture=reference`);
      await expect(page.getByText(/^Loading the map/)).toBeVisible();
      await expect(page.locator('[role=status] [aria-hidden=true]')).toBeHidden();
    });
  });

  test.describe('no preference', () => {
    test.use({ reducedMotion: 'no-preference' });
    test('control: the same change starts a cross-fade', async ({ page }) => {
      const mixes = await uMixAfterHourChange(page, 6);
      expect(mixes).toContain(0);
    });

    test('control: the loading toast shows a moving bar, hidden from assistive tech', async ({
      page,
    }) => {
      await page.route('https://tiles.openfreemap.org/**', () => {});
      await page.goto(`${HARNESS_URL}?fixture=reference`);
      const bar = page.locator('[role=status] [aria-hidden=true]');
      await expect(bar).toBeVisible();
      const moving = await bar.evaluate((el) => getComputedStyle(el, '::before').animationName);
      expect(moving).not.toBe('none');
    });
  });
});
