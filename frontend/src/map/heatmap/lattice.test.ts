import { describe, expect, test } from 'vitest';
import {
  cellCenter,
  gridPosition,
  latFromMercatorY,
  lonFromMercatorX,
  mercatorX,
  mercatorY,
  nearestCell,
  sampleHeatmap,
} from './lattice';
import { decodeHeatmap } from './pack';
import { fixtures, NODES } from './testing';
import type { Lattice } from './types';

const reference = decodeHeatmap(fixtures.reference);
const coarse: Lattice = fixtures.longTrip.lattice; // 2.0° step

describe('Web Mercator', () => {
  test('matches MapLibre at the origin and the world corners', () => {
    expect([mercatorX(0), mercatorY(0)]).toEqual([0.5, 0.5]);
    expect(mercatorX(-180)).toBe(0);
    expect(mercatorX(180)).toBe(1);
    expect(mercatorY(85.0511287798066)).toBeCloseTo(0, 9);
  });

  test('round-trips latitude and longitude', () => {
    for (let lat = -80; lat <= 80; lat += 7.3) {
      expect(latFromMercatorY(mercatorY(lat))).toBeCloseTo(lat, 9);
    }
    for (let lon = -180; lon <= 180; lon += 11.7) {
      expect(lonFromMercatorX(mercatorX(lon))).toBeCloseTo(lon, 9);
    }
  });
});

describe('lattice index math', () => {
  test.each([
    ['0.5° reference', reference.lattice],
    ['2.0° long trip', coarse],
  ])('every cell of the %s lattice round-trips through its node', (_, lattice) => {
    for (let row = 0; row < lattice.rows; row++) {
      for (let col = 0; col < lattice.cols; col++) {
        const { lat, lon } = cellCenter({ row, col }, lattice);
        expect(nearestCell(lat, lon, lattice)).toEqual({ row, col });
        const g = gridPosition(lat, lon, lattice);
        expect(g.row).toBeCloseTo(row, 9);
        expect(g.col).toBeCloseTo(col, 9);
      }
    }
  });

  test('places the response origin on the global lattice', () => {
    // reference: i_min 17, j_min 39 at 0.5° from (24, -125)
    expect(cellCenter({ row: 0, col: 0 }, reference.lattice)).toEqual({ lat: 32.5, lon: -105.5 });
    // long trip: i_min 1, j_min 1 at 2.0°
    expect(cellCenter({ row: 0, col: 0 }, coarse)).toEqual({ lat: 26, lon: -123 });
  });

  test('a point halfway between nodes goes north and east, like the backend', () => {
    const { lattice } = reference;
    const half = lattice.step_deg / 2;
    const { lat, lon } = cellCenter({ row: 3, col: 4 }, lattice);
    expect(nearestCell(lat + half, lon + half, lattice)).toEqual({ row: 4, col: 5 });
    expect(nearestCell(lat + half * 0.98, lon - half * 0.98, lattice)).toEqual({ row: 3, col: 4 });
  });

  test('is null outside the response', () => {
    const { lattice } = reference;
    const sw = cellCenter({ row: 0, col: 0 }, lattice);
    const ne = cellCenter({ row: lattice.rows - 1, col: lattice.cols - 1 }, lattice);
    const step = lattice.step_deg;
    expect(nearestCell(sw.lat - step, sw.lon, lattice)).toBeNull();
    expect(nearestCell(sw.lat, sw.lon - step, lattice)).toBeNull();
    expect(nearestCell(ne.lat + step, ne.lon, lattice)).toBeNull();
    expect(nearestCell(ne.lat, ne.lon + step, lattice)).toBeNull();
    expect(nearestCell(Number.NaN, sw.lon, lattice)).toBeNull();
  });
});

describe('hover lookup', () => {
  test('returns the level and raw values of the nearest node', () => {
    const near = { lat: NODES.gusty.lat + 0.1, lon: NODES.gusty.lon - 0.1 };
    expect(sampleHeatmap(reference, near.lat, near.lon, 0, 'overall')).toEqual({
      row: 6,
      col: 8,
      level: 4, // No Travel with the fixture's 42,000 lb load
      windMph: 47.2,
      gustMph: 61.4,
      rainInHr: 0,
      snowInHr: 0,
    });
    expect(sampleHeatmap(reference, near.lat, near.lon, 0, 'rain')?.level).toBe(0);
  });

  test('follows the hour', () => {
    const { lat, lon } = NODES.snow;
    const at = (hour: number) => sampleHeatmap(reference, lat, lon, hour, 'snow');
    expect(at(5)).toMatchObject({ level: 0, snowInHr: 0 });
    expect(at(6)).toMatchObject({ level: 2, snowInHr: 1.2 });
    expect(at(17)).toMatchObject({ level: 2, snowInHr: 1.2 });
    expect(at(18)).toMatchObject({ level: 0, snowInHr: 0 });
    expect(sampleHeatmap(reference, lat, lon, 10, 'overall')?.level).toBe(2);
  });

  test('reports a node without forecast as UNKNOWN with no values, never Low', () => {
    const { lat, lon } = NODES.gap;
    expect(sampleHeatmap(reference, lat, lon, 12, 'overall')).toMatchObject({
      level: 5,
      windMph: null,
      gustMph: null,
      rainInHr: null,
      snowInHr: null,
    });
  });

  test('is null where the corridor has no node', () => {
    // South-west corner of the reference box lies outside the corridor.
    const { lat, lon } = cellCenter({ row: 0, col: 0 }, reference.lattice);
    expect(reference.cellToNode[0]).toBe(-1);
    expect(sampleHeatmap(reference, lat, lon, 0, 'overall')).toBeNull();
    expect(sampleHeatmap(reference, 0, 0, 0, 'overall')).toBeNull();
  });

  test('rejects an hour outside the response', () => {
    const { lat, lon } = NODES.gusty;
    expect(() => sampleHeatmap(reference, lat, lon, 49, 'overall')).toThrow(RangeError);
    expect(() => sampleHeatmap(reference, lat, lon, -1, 'overall')).toThrow(RangeError);
    expect(() => sampleHeatmap(reference, lat, lon, 1.5, 'overall')).toThrow(RangeError);
  });
});
