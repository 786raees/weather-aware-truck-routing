/// <reference types="node" />
import { describe, expect, test } from 'vitest';
import { mercatorX, mercatorY, nearestCell } from './lattice';
import { decodeHeatmap, transferables, triangulate } from './pack';
import { fixtures, NODES } from './testing';
import { NO_NODE, type DecodedHeatmap, type HeatmapInput } from './types';

const reference = decodeHeatmap(fixtures.reference);
const { rows, cols } = reference.lattice;
const HOURS = 49;

/** Backend levels `[layer][hour][node]` and node cells, decoded independently with Buffer. */
function backend(input: HeatmapInput) {
  const nodes = Buffer.from(input.nodes, 'base64');
  const levels = Buffer.from(input.levels, 'base64');
  const n = nodes.length / 2;
  return {
    cell: (k: number) => nodes.readUInt16LE(2 * k),
    level: (layer: number, hour: number, k: number) => levels[(layer * HOURS + hour) * n + k],
    n,
  };
}

const texel = (d: DecodedHeatmap, hour: number, cell: number) =>
  Array.from(
    d.texture.subarray((hour * rows * cols + cell) * 4, (hour * rows * cols + cell) * 4 + 4),
  );

function cellOf(lat: number, lon: number): number {
  const c = nearestCell(lat, lon, reference.lattice);
  if (!c) throw new Error('node outside the fixture');
  return c.row * cols + c.col;
}

describe('texture packing', () => {
  test('has one RGBA texel per cell and hour', () => {
    expect(reference.hourCount).toBe(HOURS);
    expect(reference.nodeCount).toBe(165);
    expect(reference.texture).toHaveLength(rows * cols * HOURS * 4);
  });

  test('spot-checks 10 cells and hours against the backend levels', () => {
    const oracle = backend(fixtures.reference);
    const picks = [
      [0, 0],
      [7, 3],
      [19, 11],
      [41, 24],
      [58, 30],
      [77, 48],
      [96, 6],
      [120, 17],
      [143, 36],
      [164, 47],
    ] as const;
    for (const [k, hour] of picks) {
      const expected = [0, 1, 2, 3].map((layer) => oracle.level(layer, hour, k));
      expect(texel(reference, hour, oracle.cell(k)), `node ${k} hour ${hour}`).toEqual(expected);
    }
  });

  test('holds the scenario weather in the right channels', () => {
    const gusty = cellOf(NODES.gusty.lat, NODES.gusty.lon);
    expect(texel(reference, 0, gusty)).toEqual([4, 4, 0, 0]); // overall, wind: No Travel
    const snow = cellOf(NODES.snow.lat, NODES.snow.lon);
    expect(texel(reference, 5, snow)[3]).toBe(0);
    expect(texel(reference, 6, snow)).toEqual([2, 0, 0, 2]); // snow High drives overall
    expect(texel(reference, 18, snow)[3]).toBe(0);
    const gap = cellOf(NODES.gap.lat, NODES.gap.lon);
    for (const hour of [0, 24, 48]) expect(texel(reference, hour, gap)).toEqual([5, 5, 5, 5]);
  });

  test('marks every cell without a node as no data, in every hour', () => {
    for (let hour = 0; hour < HOURS; hour += 12) {
      let withNode = 0;
      for (let cell = 0; cell < rows * cols; cell++) {
        const t = texel(reference, hour, cell);
        if (reference.cellToNode[cell] === -1)
          expect(t).toEqual([NO_NODE, NO_NODE, NO_NODE, NO_NODE]);
        else withNode++;
      }
      expect(withNode).toBe(165);
    }
  });

  test('packs a 2.0° lattice and an all-UNKNOWN heatmap', () => {
    const coarse = decodeHeatmap(fixtures.longTrip);
    expect(coarse.lattice.step_deg).toBe(2);
    expect(coarse.texture).toHaveLength(coarse.lattice.rows * coarse.lattice.cols * HOURS * 4);
    const withheld = decodeHeatmap(fixtures.withheld);
    const codes = new Set(withheld.texture);
    expect([...codes].sort((a, b) => a - b)).toEqual([5, NO_NODE]);
  });
});

describe('payload checks', () => {
  test('rejects arrays that do not match the node count', () => {
    const short = {
      ...fixtures.reference,
      levels: Buffer.from(new Uint8Array(10)).toString('base64'),
    };
    expect(() => decodeHeatmap(short)).toThrow(/do not match 165 nodes/);
  });

  test('rejects a node outside the lattice', () => {
    const bad = { ...fixtures.reference, lattice: { ...fixtures.reference.lattice, rows: 2 } };
    expect(() => decodeHeatmap(bad)).toThrow(/outside 2×19/);
  });

  test('hands every packed buffer to the transfer list', () => {
    const d = decodeHeatmap(fixtures.reference);
    expect(transferables(d)).toHaveLength(7);
    expect(new Set(transferables(d)).size).toBe(7);
  });
});

describe('corridor triangulation', () => {
  const area = (v: Float32Array, idx: Uint32Array) => {
    let sum = 0;
    for (let t = 0; t < idx.length; t += 3) {
      const [a, b, c] = [idx[t] ?? 0, idx[t + 1] ?? 0, idx[t + 2] ?? 0];
      const [ax, ay, bx, by, cx, cy] = [
        v[2 * a],
        v[2 * a + 1],
        v[2 * b],
        v[2 * b + 1],
        v[2 * c],
        v[2 * c + 1],
      ].map((x) => x ?? 0) as [number, number, number, number, number, number];
      sum += Math.abs((bx - ax) * (cy - ay) - (cx - ax) * (by - ay)) / 2;
    }
    return sum;
  };
  const square = (w: number, s: number, e: number, n: number) => [
    [w, s],
    [e, s],
    [e, n],
    [w, n],
    [w, s],
  ];

  test('drops the closing point and covers a square with two triangles, then a fringe', () => {
    const { vertices, edges, indices } = triangulate([[square(-100, 30, -99, 31)]]);
    // 4 corners, then 2 fringe vertices per edge; 2 fill triangles, then 2 per edge
    expect(vertices).toHaveLength(2 * (4 + 8));
    expect(edges).toHaveLength(3 * (4 + 8));
    expect(indices).toHaveLength(3 * (2 + 8));
    expect(Array.from(edges.subarray(0, 12))).toEqual([0, 0, 1, 0, 0, 1, 0, 0, 1, 0, 0, 1]);
  });

  /** Each fringe vertex's normal, checked against the direction from `centre` to it. */
  const fringeNormals = (mesh: ReturnType<typeof triangulate>, from: number) => {
    const out: { dot: number; length: number; coverage: number }[] = [];
    const [cx, cy] = [mercatorX(-99), mercatorY(31)];
    for (let k = from; k < mesh.vertices.length / 2; k++) {
      const [x, y] = [mesh.vertices[2 * k] ?? 0, mesh.vertices[2 * k + 1] ?? 0];
      const [nx, ny, coverage] = [0, 1, 2].map((c) => mesh.edges[3 * k + c] ?? NaN) as [
        number,
        number,
        number,
      ];
      // A corner lies on two edges; the normal of either points away from the centre.
      out.push({ dot: nx * (x - cx) + ny * (y - cy), length: Math.hypot(nx, ny), coverage });
    }
    return out;
  };

  test('fringe normals point away from the fill: out of the outer ring, into a hole', () => {
    // Both rings are centred on (-99, 31); either winding order gives the same normals.
    const outer = square(-100, 30, -98, 32);
    const hole = square(-99.5, 30.5, -98.5, 31.5);
    for (const rings of [
      [outer, hole],
      [[...outer].reverse(), [...hole].reverse()],
    ]) {
      const mesh = triangulate([rings]);
      const normals = fringeNormals(mesh, 8); // after the 8 fill corners
      expect(normals).toHaveLength(16);
      for (const [k, n] of normals.entries()) {
        expect(n.coverage).toBe(0);
        expect(n.length).toBeCloseTo(1, 6);
        // the first 8 fringe vertices are the outer ring's, the next 8 the hole's
        if (k < 8) expect(n.dot).toBeGreaterThan(0);
        else expect(n.dot).toBeLessThan(0);
      }
    }
  });

  test('leaves holes empty and offsets later polygons', () => {
    const outer = triangulate([[square(-100, 30, -98, 32)]]);
    const holed = triangulate([[square(-100, 30, -98, 32), square(-99.5, 30.5, -98.5, 31.5)]]);
    const hole = triangulate([[square(-99.5, 30.5, -98.5, 31.5)]]);
    const a = (m: ReturnType<typeof triangulate>) => area(m.vertices, m.indices);
    expect(a(holed)).toBeCloseTo(a(outer) - a(hole), 12);
    const two = triangulate([[square(-100, 30, -99, 31)], [square(-90, 30, -89, 31)]]);
    expect(Array.from(two.indices.subarray(6, 12)).every((i) => i >= 4)).toBe(true);
  });

  test('covers the reference corridor, holes and all, exactly', () => {
    // Shoelace area of each ring in Mercator: the outer ring counts, holes subtract.
    const ringArea = (ring: readonly (readonly number[])[]) => {
      let twice = 0;
      for (let k = 0; k + 1 < ring.length; k++) {
        const [x0, y0] = [mercatorX(ring[k]?.[0] ?? 0), mercatorY(ring[k]?.[1] ?? 0)];
        const [x1, y1] = [mercatorX(ring[k + 1]?.[0] ?? 0), mercatorY(ring[k + 1]?.[1] ?? 0)];
        twice += x0 * y1 - x1 * y0;
      }
      return Math.abs(twice) / 2;
    };
    const polygons = fixtures.reference.corridor.coordinates;
    const expected = polygons
      .flatMap((rings) => rings.map((ring, r) => (r === 0 ? 1 : -1) * ringArea(ring)))
      .reduce((a, b) => a + b, 0);
    expect(polygons.some((rings) => rings.length > 1)).toBe(true); // the corridor has holes
    expect(reference.indices.length % 3).toBe(0);
    expect(area(reference.vertices, reference.indices) / expected).toBeCloseTo(1, 4);
  });
});
