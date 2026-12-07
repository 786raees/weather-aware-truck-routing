import type { Map as MapLibreMap } from 'maplibre-gl';
import { expect, test, vi } from 'vitest';
import { firstSymbolLayer, isSolidDash, undashSolidLines, warmDashedLines } from './basemap';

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
    addSource: vi.fn<(id: string, source: unknown) => void>((id) => calls.push(`addSource ${id}`)),
    addLayer: vi.fn((layer: { id: string }) => calls.push(`addLayer ${layer.id}`)),
    removeLayer: (id: string) => calls.push(`removeLayer ${id}`),
    removeSource: (id: string) => calls.push(`removeSource ${id}`),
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
