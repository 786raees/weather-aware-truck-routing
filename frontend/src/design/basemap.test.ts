import type { LayerSpecification, StyleSpecification } from 'maplibre-gl';
import { describe, expect, test } from 'vitest';
import { blankStyle, muteBasemap } from './basemap';
import { tokens } from './tokens';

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
