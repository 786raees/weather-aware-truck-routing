import earcut from 'earcut';
import { decodeBase64, readInt16LE, readUint16LE } from './base64';
import { mercatorX, mercatorY } from './lattice';
import { HEAT_VARIABLES, NO_NODE, type DecodedHeatmap, type HeatmapInput } from './types';

const LAYERS = HEAT_VARIABLES.length;

/** `rows × cols × hours` RGBA8UI texels from `[layer][hour][node]` levels; every cell
 * without a node stays NO_NODE. */
export function packLevels(
  levels: Uint8Array,
  nodes: Uint16Array,
  rows: number,
  cols: number,
  hourCount: number,
): Uint8Array {
  const cells = rows * cols;
  const texture = new Uint8Array(cells * hourCount * 4).fill(NO_NODE);
  const n = nodes.length;
  for (let h = 0; h < hourCount; h++) {
    for (let k = 0; k < n; k++) {
      const texel = (h * cells + (nodes[k] ?? 0)) * 4;
      for (let layer = 0; layer < LAYERS; layer++) {
        texture[texel + layer] = levels[(layer * hourCount + h) * n + k] ?? NO_NODE;
      }
    }
  }
  return texture;
}

type Ring = readonly (readonly number[])[];

/**
 * Triangles of a GeoJSON MultiPolygon in Web Mercator, for clipping the field to it, then an
 * anti-aliasing fringe along every ring edge: a quad whose outer two vertices sit on the edge
 * with the edge's outward normal (away from the fill) and coverage 0, which the vertex shader
 * moves one device pixel out. The fringe has no area in Mercator, so the fill is unchanged.
 * shortcut: no miter, so a convex corner has a wedge of up to 1 px with no fringe.
 */
export function triangulate(polygons: readonly (readonly Ring[])[]): {
  vertices: Float32Array;
  edges: Float32Array;
  indices: Uint32Array;
} {
  const vertices: number[] = [];
  const indices: number[] = [];
  const fringe: { a: number; b: number; nx: number; ny: number }[] = [];
  for (const rings of polygons) {
    const flat: number[] = [];
    const holes: number[] = [];
    const base = vertices.length / 2;
    for (const [r, ring] of rings.entries()) {
      if (r > 0) holes.push(flat.length / 2);
      const start = flat.length / 2;
      // GeoJSON repeats the first position at the end; earcut wants each point once.
      const closed = ring.length > 1 && samePoint(ring[0], ring[ring.length - 1]);
      for (const point of closed ? ring.slice(0, -1) : ring) {
        flat.push(mercatorX(point[0] ?? 0), mercatorY(point[1] ?? 0));
      }
      fringe.push(...ringFringe(flat, start, flat.length / 2, r > 0, base));
    }
    for (const index of earcut(flat, holes, 2)) indices.push(base + index);
    for (const v of flat) vertices.push(v);
  }
  const fill = vertices.length / 2;
  const edges = new Array<number>(fill * 3).fill(0);
  for (let k = 0; k < fill; k++) edges[3 * k + 2] = 1; // fill vertices: no normal, coverage 1
  for (const { a, b, nx, ny } of fringe) {
    const outer = vertices.length / 2;
    vertices.push(vertices[2 * a] ?? 0, vertices[2 * a + 1] ?? 0);
    vertices.push(vertices[2 * b] ?? 0, vertices[2 * b + 1] ?? 0);
    edges.push(nx, ny, 0, nx, ny, 0);
    indices.push(a, b, outer + 1, a, outer + 1, outer);
  }
  return {
    vertices: new Float32Array(vertices),
    edges: new Float32Array(edges),
    indices: new Uint32Array(indices),
  };
}

/** Each edge of the ring in `flat[start…end)` with its unit normal pointing away from the fill:
 * out of an outer ring, into a hole. */
function ringFringe(
  flat: readonly number[],
  start: number,
  end: number,
  hole: boolean,
  base: number,
) {
  const point = (k: number): [number, number] => [flat[2 * k] ?? 0, flat[2 * k + 1] ?? 0];
  let twiceArea = 0;
  for (let k = start; k < end; k++) {
    const [[x0, y0], [x1, y1]] = [point(k), point(k + 1 < end ? k + 1 : start)];
    twiceArea += x0 * y1 - x1 * y0;
  }
  // (dy, -dx) points out of a ring with positive shoelace area; flip for the other winding
  // and again for a hole, whose fill is outside it.
  const sign = (twiceArea > 0 ? 1 : -1) * (hole ? -1 : 1);
  const out: { a: number; b: number; nx: number; ny: number }[] = [];
  for (let k = start; k < end; k++) {
    const next = k + 1 < end ? k + 1 : start;
    const [[x0, y0], [x1, y1]] = [point(k), point(next)];
    const length = Math.hypot(x1 - x0, y1 - y0);
    if (length === 0) continue;
    out.push({
      a: base + k,
      b: base + next,
      nx: (sign * (y1 - y0)) / length,
      ny: (sign * -(x1 - x0)) / length,
    });
  }
  return out;
}

const samePoint = (a: readonly number[] | undefined, b: readonly number[] | undefined): boolean =>
  a !== undefined && b !== undefined && a[0] === b[0] && a[1] === b[1];

/** Decodes a heatmap response and packs it for the GPU (runs in the worker). Throws when
 * the arrays do not match the lattice, so a bad payload never draws a wrong field. */
export function decodeHeatmap(input: HeatmapInput): DecodedHeatmap {
  const { lattice } = input;
  const { rows, cols } = lattice;
  const hourCount = input.hours.length;
  const nodes = readUint16LE(decodeBase64(input.nodes));
  const levels = decodeBase64(input.levels);
  const values = readInt16LE(decodeBase64(input.values));
  const expected = LAYERS * hourCount * nodes.length;
  if (levels.length !== expected || values.length !== expected) {
    throw new Error(
      `heatmap arrays do not match ${nodes.length} nodes × ${hourCount} hours: ` +
        `${levels.length} levels, ${values.length} values`,
    );
  }
  const cellToNode = new Int32Array(rows * cols).fill(-1);
  for (const [k, cell] of nodes.entries()) {
    if (cell >= rows * cols) throw new Error(`node cell ${cell} is outside ${rows}×${cols}`);
    cellToNode[cell] = k;
  }
  return {
    lattice,
    hourCount,
    nodeCount: nodes.length,
    texture: packLevels(levels, nodes, rows, cols, hourCount),
    cellToNode,
    levels,
    values,
    ...triangulate(input.corridor.coordinates),
  };
}

/** The buffers a worker hands over without copying. */
export const transferables = (d: DecodedHeatmap): ArrayBuffer[] =>
  [d.texture, d.cellToNode, d.levels, d.values, d.vertices, d.edges, d.indices].map(
    (a) => a.buffer as ArrayBuffer,
  );
