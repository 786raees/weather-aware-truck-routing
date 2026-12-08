import type { LayerSpecification, Map as MapLibreMap, StyleSpecification } from 'maplibre-gl';
import { describe, expect, test, vi } from 'vitest';
import { tokens } from '../design/tokens';
import {
  blankStyle,
  firstSymbolLayer,
  isSolidDash,
  muteBasemap,
  undashSolidLines,
  undashStyle,
  warmDashedLines,
} from './basemap';

test.each([
  [[2, 0], true],
  [[1, 0, 3, 0], true],
  [[2, 1], false],
  [[1, 0, 3, 2], false],
  [[2], false],
  [[], false],
  [['literal', [2, 0]], false],
  [undefined, false],
  ['2,0', false],
])('isSolidDash(%j) is %s', (value, solid) => expect(isSolidDash(value)).toBe(solid));

test('only solid dash patterns on line layers are reset', () => {
  const layers: Record<string, { type: string; dash?: unknown }> = {
    casing: { type: 'line', dash: [2, 0] },
    border: { type: 'line', dash: [2, 2] },
    plain: { type: 'line' },
    water: { type: 'fill' },
  };
  const setPaintProperty = vi.fn();
  const map = {
    getLayersOrder: () => Object.keys(layers),
    getLayer: (id: string) => layers[id],
    getPaintProperty: (id: string) => layers[id]?.dash,
    setPaintProperty,
  } as unknown as MapLibreMap;
  undashSolidLines(map);
  expect(setPaintProperty.mock.calls).toEqual([['casing', 'line-dasharray', undefined]]);
});

function fakeMap(layers: Record<string, { type: string; dash?: unknown }>) {
  const calls: string[] = [];
  const sources = new Set<string>();
  let idle: (() => void) | undefined;
  const map = {
    getLayersOrder: () => Object.keys(layers),
    getLayer: (id: string) => layers[id],
    getPaintProperty: (id: string) => layers[id]?.dash,
    getBounds: () => ({
      getCenter: () => ({ lat: 36 }),
      getWest: () => -110,
      getEast: () => -90,
    }),
    getSource: (id: string) => (sources.has(id) ? { id } : undefined),
    addSource: vi.fn<(id: string, source: unknown) => void>((id) => {
      sources.add(id);
      calls.push(`addSource ${id}`);
    }),
    addLayer: vi.fn((layer: { id: string; type: string }) => {
      layers[layer.id] = { type: layer.type };
      calls.push(`addLayer ${layer.id}`);
    }),
    removeLayer: (id: string) => calls.push(`removeLayer ${id}`),
    removeSource: (id: string) => calls.push(`removeSource ${id}`),
    /** A new style: every layer and source added since is gone. */
    swapStyle: () => {
      delete layers['warm-up-dashed-line'];
      sources.clear();
    },
    once: (event: string, listener: () => void) => {
      if (event === 'idle') idle = listener;
    },
  };
  return { map: map as unknown as MapLibreMap, fake: map, calls, idle: () => idle?.() };
}

test('the dashed-line shader is drawn once across the view, then the warm-up line is removed', async () => {
  const { map, fake, calls, idle } = fakeMap({ boundary: { type: 'line', dash: [1, 1] } });
  const warmed = warmDashedLines(map);
  expect(calls).toEqual(['addSource warm-up-dashed-line', 'addLayer warm-up-dashed-line']);
  expect(fake.addSource.mock.calls[0]?.[1]).toMatchObject({
    data: {
      geometry: {
        coordinates: [
          [-110, 36],
          [-90, 36],
        ],
      },
    },
  });
  expect(fake.addLayer.mock.calls[0]?.[0]).toMatchObject({
    type: 'line',
    paint: { 'line-color': 'transparent', 'line-dasharray': [1, 1] },
  });

  idle();
  await warmed;
  expect(calls.slice(2)).toEqual([
    'removeLayer warm-up-dashed-line',
    'removeSource warm-up-dashed-line',
  ]);
});

test('a style swapped in before the warm-up frame has nothing left to remove', async () => {
  const { map, fake, calls, idle } = fakeMap({ boundary: { type: 'line', dash: [1, 1] } });
  const warmed = warmDashedLines(map);
  fake.swapStyle(); // the shell's blank fallback
  idle();
  await warmed;
  expect(calls).toEqual(['addSource warm-up-dashed-line', 'addLayer warm-up-dashed-line']);
});

test('a style with no dashed line is left alone', async () => {
  const { map, calls } = fakeMap({ road: { type: 'line' }, water: { type: 'fill' } });
  await warmDashedLines(map);
  expect(calls).toEqual([]);
});

test('the first label layer is the first symbol layer in draw order', () => {
  const { map } = fakeMap({
    water: { type: 'fill' },
    road: { type: 'line' },
    town: { type: 'symbol' },
    city: { type: 'symbol' },
  });
  expect(firstSymbolLayer(map)).toBe('town');
  expect(firstSymbolLayer(fakeMap({ water: { type: 'fill' } }).map)).toBeUndefined();
});

const layer = (spec: object): LayerSpecification => spec as LayerSpecification;

// A cut-down OpenFreeMap Positron style: one layer of each kind the override touches.
const positron: StyleSpecification = {
  version: 8,
  sources: { openmaptiles: { type: 'vector', url: 'https://example.test/planet' } },
  layers: [
    layer({ id: 'background', type: 'background', paint: { 'background-color': 'red' } }),
    layer({ id: 'water', type: 'fill', source: 'openmaptiles', 'source-layer': 'water' }),
    layer({ id: 'park', type: 'fill', source: 'openmaptiles', 'source-layer': 'park' }),
    layer({
      id: 'building',
      type: 'fill',
      source: 'openmaptiles',
      'source-layer': 'building',
      paint: { 'fill-antialias': true, 'fill-color': 'tan' },
    }),
    layer({ id: 'aeroway-area', type: 'fill', source: 'openmaptiles', 'source-layer': 'aeroway' }),
    layer({ id: 'waterway', type: 'line', source: 'openmaptiles', 'source-layer': 'waterway' }),
    layer({ id: 'boundary_2', type: 'line', source: 'openmaptiles', 'source-layer': 'boundary' }),
    layer({
      id: 'boundary_disputed',
      type: 'line',
      source: 'openmaptiles',
      'source-layer': 'boundary',
      paint: { 'line-dasharray': [1, 2] },
    }),
    layer({
      id: 'highway_motorway_casing',
      type: 'line',
      source: 'openmaptiles',
      'source-layer': 'transportation',
      paint: { 'line-color': 'grey', 'line-width': 3 },
    }),
    layer({
      id: 'highway_major_subtle',
      type: 'line',
      source: 'openmaptiles',
      'source-layer': 'transportation',
    }),
    layer({ id: 'highway_minor', type: 'line', source: 'openmaptiles', 'source-layer': 'x' }),
    layer({ id: 'highway_major_inner', type: 'line', source: 'openmaptiles', 'source-layer': 'x' }),
    layer({ id: 'label_city', type: 'symbol', source: 'openmaptiles', 'source-layer': 'place' }),
    layer({ id: 'water_name', type: 'symbol', source: 'openmaptiles', 'source-layer': 'water' }),
    layer({ id: 'shaded', type: 'raster', source: 'openmaptiles' }),
  ],
};

const paintOf = (style: StyleSpecification, id: string): Record<string, unknown> => {
  const found = style.layers.find((l) => l.id === id);
  return (found && 'paint' in found ? found.paint : undefined) ?? {};
};

describe('muteBasemap', () => {
  const muted = muteBasemap(positron);

  test.each([
    ['background', 'background-color', tokens.map.land],
    ['water', 'fill-color', tokens.map.water],
    ['park', 'fill-color', tokens.map.landAlt],
    ['building', 'fill-color', tokens.map.landAlt],
    ['aeroway-area', 'fill-color', tokens.map.land],
    ['waterway', 'line-color', tokens.map.water],
    ['boundary_2', 'line-color', tokens.map.boundary],
    ['highway_motorway_casing', 'line-color', tokens.map.roadCasing],
    ['highway_major_subtle', 'line-color', tokens.map.roadCasing],
    ['highway_minor', 'line-color', tokens.map.roadMinor],
    ['highway_major_inner', 'line-color', tokens.map.road],
    ['label_city', 'text-color', tokens.map.labelStrong],
    ['water_name', 'text-color', tokens.map.label],
    ['water_name', 'text-halo-color', tokens.map.labelHalo],
  ])('paints %s %s from the tokens', (id, property, value) => {
    expect(paintOf(muted, id)[property]).toBe(value);
  });

  test('starts the dashed disputed boundary at zoom 5, keeping its dashes', () => {
    const disputed = muted.layers.find((l) => l.id === 'boundary_disputed');
    expect(disputed?.minzoom).toBe(5);
    expect(paintOf(muted, 'boundary_disputed')['line-dasharray']).toEqual([1, 2]);
    expect(muted.layers.find((l) => l.id === 'boundary_2')?.minzoom).toBeUndefined();
  });

  test('keeps the paint properties it does not override', () => {
    expect(paintOf(muted, 'building')['fill-antialias']).toBe(true);
    expect(paintOf(muted, 'highway_motorway_casing')['line-width']).toBe(3);
  });

  test('leaves other layer types and the input untouched', () => {
    expect(muted.layers.at(-1)).toBe(positron.layers.at(-1));
    expect(paintOf(positron, 'background')['background-color']).toBe('red');
    expect(muted.sources).toBe(positron.sources);
  });
});

test('blankStyle is a single land-coloured background', () => {
  const style = blankStyle();
  expect(style.layers).toEqual([
    { id: 'background', type: 'background', paint: { 'background-color': tokens.map.land } },
  ]);
  expect(style.sources).toEqual({});
});

test('undashStyle drops solid dash patterns from line layers in the JSON, and nothing else', () => {
  const style = {
    version: 8,
    sources: {},
    layers: [
      {
        id: 'casing',
        type: 'line',
        source: 's',
        paint: { 'line-dasharray': [2, 0], 'line-width': 2 },
      },
      { id: 'border', type: 'line', source: 's', paint: { 'line-dasharray': [2, 2] } },
      { id: 'road', type: 'line', source: 's' },
      { id: 'land', type: 'background' },
    ],
  } as StyleSpecification;
  const out = undashStyle(style);
  expect(out.layers[0]).toEqual({
    id: 'casing',
    type: 'line',
    source: 's',
    paint: { 'line-width': 2 },
  });
  for (const k of [1, 2, 3]) expect(out.layers[k]).toBe(style.layers[k]);
  expect(style.layers[0]).toMatchObject({ paint: { 'line-dasharray': [2, 0] } }); // input kept
});
