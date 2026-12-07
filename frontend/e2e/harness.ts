/// <reference lib="dom" />
// Helpers for the specs that drive the dev heatmap harness (/__dev/heatmap/, STORY-11).
import { expect, type Page } from '@playwright/test';
import type { Map as MapLibreMap } from 'maplibre-gl';
import { tokens } from '../src/design/tokens.ts';
import { mapTokens } from '../src/map/mapTokens.ts';

/** The handle the harness page exposes (src/map/dev/HeatmapHarness.tsx). */
export interface HeatLayerHandle {
  setData(data: unknown): void;
  setHour(hour: number): void;
  setVariable(variable: string): void;
  setVisible(visible: boolean): void;
  setOpacity(opacity: number): void;
}
declare global {
  interface Window {
    __heatmapHarness?: {
      readonly controller: { readonly map: MapLibreMap; readonly heat: HeatLayerHandle };
      load(src: string): Promise<unknown>;
    };
  }
}

export const HARNESS_PORT = 4174;
export const HARNESS_URL = `http://localhost:${HARNESS_PORT}/__dev/heatmap/`;

export type Rgb = readonly [number, number, number];
export interface LonLat {
  readonly lon: number;
  readonly lat: number;
}

/** A basemap of one background colour, served instead of OpenFreeMap: no network, and
 * every pixel outside the field is known. */
export const BLANK_STYLE = {
  version: 8,
  sources: {},
  layers: [
    { id: 'background', type: 'background', paint: { 'background-color': tokens.color.bg } },
  ],
};

/** OpenFreeMap's credit as its TileJSON serves it. */
export const OPENFREEMAP_CREDIT =
  '<a href="https://openfreemap.org" target="_blank">OpenFreeMap</a> <a href="https://www.openmaptiles.org/" target="_blank">&copy; OpenMapTiles</a> Data from <a href="https://www.openstreetmap.org/copyright" target="_blank">OpenStreetMap</a>';

/** Serves the blank style with OpenFreeMap's credit on a source a layer draws (MapLibre
 * credits only those), so the control wraps to two lines on a phone as it does on positron. */
export async function serveStyleWithCredit(page: Page): Promise<void> {
  const empty = { type: 'FeatureCollection', features: [] };
  await page.route('https://tiles.openfreemap.org/**', (route) =>
    route.fulfill({
      json: {
        ...BLANK_STYLE,
        sources: { credit: { type: 'geojson', data: empty, attribution: OPENFREEMAP_CREDIT } },
        layers: [...BLANK_STYLE.layers, { id: 'credit', type: 'circle', source: 'credit' }],
      },
    }),
  );
}

export const rgb = (hex: string): Rgb => {
  const n = parseInt(hex.slice(1), 16); // tokens are #rrggbb
  return [(n >> 16) & 0xff, (n >> 8) & 0xff, n & 0xff];
};
export const BACKGROUND = rgb(tokens.color.bg);
export const ROUTE_LINE = rgb(tokens.color.text);

/**
 * A risk level's colour drawn at its field opacity (times `alphaScale`, e.g. the hatch gap)
 * over the background, as the premultiplied blend draws it.
 */
export function overBackground(level: keyof typeof mapTokens.heatOpacity, alphaScale = 1): Rgb {
  const c = rgb(tokens.risk[level]);
  const opacity = mapTokens.heatOpacity[level] * alphaScale;
  return [0, 1, 2].map(
    (k) => (c[k] ?? 0) * opacity + (BACKGROUND[k] ?? 0) * (1 - opacity),
  ) as unknown as Rgb;
}

/** A No Travel pixel on one of its dots: the level's colour moved toward the surface colour
 * by the dots' strength, at the level's opacity over the background. */
export function noTravelDot(): Rgb {
  const [c, s] = [rgb(tokens.risk.noTravel), rgb(tokens.color.surface)];
  const [k, a] = [mapTokens.noTravelMarkStrength, mapTokens.heatOpacity.noTravel];
  return [0, 1, 2].map(
    (i) => ((c[i] ?? 0) * (1 - k) + (s[i] ?? 0) * k) * a + (BACKGROUND[i] ?? 0) * (1 - a),
  ) as unknown as Rgb;
}

/** RGB distance from the No Travel colour: plain, on a dot, or on a dot's soft edge. */
export const distanceToNoTravel = (pixel: Rgb): number =>
  distanceToMix(pixel, overBackground('noTravel'), noTravelDot());

export const distance = (a: Rgb, b: Rgb): number =>
  Math.hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2]);

/** The first colour in a computed CSS value: `rgb(…)`/`rgba(…)` or `color(srgb …)`. */
export function parseColour(css: string): Rgb {
  const srgb = /color\(srgb ([\d.]+) ([\d.]+) ([\d.]+)/.exec(css);
  if (srgb) return [1, 2, 3].map((k) => Number(srgb[k]) * 255) as unknown as Rgb;
  const rgbMatch = /rgba?\((\d+(?:\.\d+)?), (\d+(?:\.\d+)?), (\d+(?:\.\d+)?)/.exec(css);
  if (rgbMatch) return [1, 2, 3].map((k) => Number(rgbMatch[k])) as unknown as Rgb;
  throw new Error(`no colour in ${css}`);
}

const linear = (v: number): number => {
  const s = v / 255;
  return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
};

/** WCAG contrast ratio of two colours. */
export function contrastRatio(a: Rgb, b: Rgb): number {
  const luminance = (c: Rgb) =>
    0.2126 * linear(c[0]) + 0.7152 * linear(c[1]) + 0.0722 * linear(c[2]);
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return ((hi ?? 0) + 0.05) / ((lo ?? 0) + 0.05);
}

/** sRGB to CIELAB (D65). */
function lab(c: Rgb): [number, number, number] {
  const [r, g, b] = [linear(c[0]), linear(c[1]), linear(c[2])];
  const f = (t: number) => (t > 216 / 24389 ? Math.cbrt(t) : (841 / 108) * t + 4 / 29);
  const fx = f((0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047);
  const fy = f(0.2126 * r + 0.7152 * g + 0.0722 * b);
  const fz = f((0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883);
  return [116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)];
}

/** Colour difference ΔE*ab (CIE76); about 2.3 is just noticeable. */
export function deltaE(a: Rgb, b: Rgb): number {
  const [p, q] = [lab(a), lab(b)];
  return Math.hypot(p[0] - q[0], p[1] - q[1], p[2] - q[2]);
}

/** RGB distance from a colour to the nearest mix of two others: 0 when it is only a blend of
 * them, as the hatch's stripe and gap are. */
export function distanceToMix(c: Rgb, a: Rgb, b: Rgb): number {
  const d: Rgb = [b[0] - a[0], b[1] - a[1], b[2] - a[2]];
  const len2 = d[0] ** 2 + d[1] ** 2 + d[2] ** 2;
  const along = ((c[0] - a[0]) * d[0] + (c[1] - a[1]) * d[1] + (c[2] - a[2]) * d[2]) / len2;
  const t = Math.max(0, Math.min(1, along));
  return Math.hypot(c[0] - a[0] - t * d[0], c[1] - a[1] - t * d[1], c[2] - a[2] - t * d[2]);
}

/** Viewport points over the centre half of a lattice node's cell (`step` degrees wide), on a
 * 9 × 9 grid, at the current camera. */
export async function cellCentre(
  page: Page,
  node: LonLat,
  step: number,
): Promise<{ x: number; y: number }[]> {
  const offsets = Array.from({ length: 9 }, (_, k) => ((k - 4) / 16) * step);
  const points = offsets.flatMap((dy) =>
    offsets.map((dx) => ({ lon: node.lon + dx, lat: node.lat + dy })),
  );
  return page.evaluate((points) => {
    const map = window.__heatmapHarness?.controller.map;
    if (!map) throw new Error('harness not ready');
    const box = map.getContainer().getBoundingClientRect();
    return points.map(({ lon, lat }) => {
      const p = map.project([lon, lat]);
      return { x: box.left + p.x, y: box.top + p.y };
    });
  }, points);
}

/** Hides the placeholder routes, so a pixel test sees only the field. */
export async function hideRoutes(page: Page): Promise<void> {
  await page.evaluate(() => {
    const map = window.__heatmapHarness?.controller.map;
    if (!map) throw new Error('harness not ready');
    for (const id of ['harness-route-casing', 'harness-route-line'])
      map.setLayoutProperty(id, 'visibility', 'none');
  });
  await settle(page);
}

/** Headless Chrome composites in software and reads the WebGL canvas back every frame,
 * which its GL driver reports as a performance warning. Headed Chrome on a GPU logs none. */
export const isHeadlessReadbackNotice = (text: string): boolean =>
  /^\[\.WebGL-[^\]]+\]GL Driver Message \(.*\): GPU stall due to ReadPixels/.test(text);

/** Opens the harness on a fixture with the blank basemap and waits for the field. */
export async function openHarness(page: Page, fixture = 'reference'): Promise<void> {
  await page.route('https://tiles.openfreemap.org/**', (route) =>
    route.fulfill({ json: BLANK_STYLE }),
  );
  await page.goto(`${HARNESS_URL}?fixture=${fixture}`);
  await page.waitForFunction(() => window.__heatmapHarness !== undefined);
  await settle(page);
}

/** Waits until the map has drawn every pending frame (camera, data and any cross-fade). */
export async function settle(page: Page): Promise<void> {
  await page.evaluate(
    () =>
      new Promise<void>((resolve) => {
        const map = window.__heatmapHarness?.controller.map;
        if (!map) throw new Error('harness not ready');
        map.once('idle', () => resolve());
        map.triggerRepaint();
      }),
  );
}

/** Centres the map on a point at a zoom and returns that point's viewport position. */
export async function centreOn(
  page: Page,
  at: LonLat,
  zoom: number,
): Promise<{ x: number; y: number }> {
  const point = await page.evaluate(
    ({ lon, lat, zoom }) => {
      const map = window.__heatmapHarness?.controller.map;
      if (!map) throw new Error('harness not ready');
      map.jumpTo({ center: [lon, lat], zoom });
      const p = map.project([lon, lat]);
      const box = map.getContainer().getBoundingClientRect();
      return { x: box.left + p.x, y: box.top + p.y };
    },
    { ...at, zoom },
  );
  await settle(page);
  return point;
}

/** Viewport position of a point at the current camera. */
export async function project(page: Page, at: LonLat): Promise<{ x: number; y: number }> {
  return page.evaluate(({ lon, lat }) => {
    const map = window.__heatmapHarness?.controller.map;
    if (!map) throw new Error('harness not ready');
    const p = map.project([lon, lat]);
    const box = map.getContainer().getBoundingClientRect();
    return { x: box.left + p.x, y: box.top + p.y };
  }, at);
}

/** Reads pixels back from a Playwright screenshot (decoded in a blank page, so the
 * harness page sees no extra request). */
export async function screenshotPixels(
  page: Page,
  points: readonly { x: number; y: number }[],
): Promise<Rgb[]> {
  const png = await page.screenshot();
  const decoder = await page.context().newPage();
  try {
    return await decoder.evaluate(
      async ({ b64, points }) => {
        const blob = await (await fetch(`data:image/png;base64,${b64}`)).blob();
        const bitmap = await createImageBitmap(blob, {
          colorSpaceConversion: 'none',
          premultiplyAlpha: 'none',
        });
        const canvas = new OffscreenCanvas(bitmap.width, bitmap.height);
        const context = canvas.getContext('2d');
        if (!context) throw new Error('no 2d context');
        context.drawImage(bitmap, 0, 0);
        // One read for every point: a read per point takes seconds for a whole map.
        const { data, width, height } = context.getImageData(0, 0, bitmap.width, bitmap.height);
        return points.map(({ x, y }) => {
          const [i, j] = [Math.round(x), Math.round(y)];
          if (i < 0 || j < 0 || i >= width || j >= height) return [0, 0, 0];
          const k = 4 * (j * width + i);
          return [data[k] ?? 0, data[k + 1] ?? 0, data[k + 2] ?? 0];
        });
      },
      { b64: png.toString('base64'), points },
    );
  } finally {
    await decoder.close();
  }
}

/** The pixel at one point. */
export async function pixelAt(page: Page, point: { x: number; y: number }): Promise<Rgb> {
  const [pixel] = await screenshotPixels(page, [point]);
  expect(pixel).toBeDefined();
  return pixel as Rgb;
}

/** The layer fields setHourInput waits on; TypeScript's `private` does not exist at runtime. */
interface HeatLayerFade {
  readonly hour: number;
  readonly fadeStart: number;
  readonly fadeMs: number;
  now(): number;
}

/** Moves the hour slider like a user (input events), then waits until the layer draws that
 * hour in full. `idle` alone is not enough: MapLibre fires it after the first frame of the
 * cross-fade, because the layer's own repaint request is not one of its dirty flags. */
export async function setHourInput(page: Page, hour: number): Promise<void> {
  await page.getByLabel('Forecast hour').fill(String(hour));
  await page.waitForFunction((target) => {
    const heat = window.__heatmapHarness?.controller.heat as unknown as HeatLayerFade | undefined;
    return heat?.hour === target && heat.now() - heat.fadeStart >= heat.fadeMs;
  }, hour);
  await settle(page); // a frame drawn after the fade ended
}
