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

/** Triangles of a GeoJSON MultiPolygon in Web Mercator, for clipping the field to it. */
export function triangulate(polygons: readonly (readonly Ring[])[]): {
  vertices: Float32Array;
  indices: Uint32Array;
} {
  const vertices: number[] = [];
  const indices: number[] = [];
  for (const rings of polygons) {
    const flat: number[] = [];
    const holes: number[] = [];
    for (const [r, ring] of rings.entries()) {
      if (r > 0) holes.push(flat.length / 2);
      // GeoJSON repeats the first position at the end; earcut wants each point once.
      const closed = ring.length > 1 && samePoint(ring[0], ring[ring.length - 1]);
      for (const point of closed ? ring.slice(0, -1) : ring) {
        flat.push(mercatorX(point[0] ?? 0), mercatorY(point[1] ?? 0));
      }
    }
    const base = vertices.length / 2;
    for (const index of earcut(flat, holes, 2)) indices.push(base + index);
    for (const v of flat) vertices.push(v);
  }
  return { vertices: new Float32Array(vertices), indices: new Uint32Array(indices) };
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
  [d.texture, d.cellToNode, d.levels, d.values, d.vertices, d.indices].map(
    (a) => a.buffer as ArrayBuffer,
  );
