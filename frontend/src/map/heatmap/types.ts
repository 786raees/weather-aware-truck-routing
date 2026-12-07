/** Lattice of a heatmap response (ARCHITECTURE §3.5): node `(i, j)` sits at
 * `(lat0 + i·step, lon0 + j·step)`; the response covers rows `i_min…` and cols `j_min…`. */
export interface Lattice {
  readonly lat0: number;
  readonly lon0: number;
  readonly step_deg: number;
  readonly i_min: number;
  readonly j_min: number;
  readonly rows: number;
  readonly cols: number;
}

/** The parts of a `/heatmap` response the layer needs. STORY-14 validates the full response
 * at the API boundary; this is only the shape the worker reads. */
export interface HeatmapInput {
  readonly lattice: Lattice;
  readonly nodes: string;
  readonly hours: readonly unknown[];
  readonly levels: string;
  readonly values: string;
  readonly corridor: {
    readonly type: 'MultiPolygon';
    readonly coordinates: readonly (readonly (readonly (readonly number[])[])[])[];
  };
}

/** Level layers in response order; the index is also the texture channel (R, G, B, A). */
export const HEAT_VARIABLES = ['overall', 'wind', 'rain', 'snow'] as const;
export type HeatVariable = (typeof HEAT_VARIABLES)[number];

/** Level codes 0…4 are LOW…NO_TRAVEL; the backend sends 5 for UNKNOWN. */
export const UNKNOWN_LEVEL = 5;
/** Texel value for a lattice cell with no node (outside the corridor). */
export const NO_NODE = 255;
/** Int16 value the backend sends for a missing forecast value. */
export const MISSING_VALUE = -32768;

/** A heatmap decoded and packed for the GPU by the worker. */
export interface DecodedHeatmap {
  readonly lattice: Lattice;
  readonly hourCount: number;
  readonly nodeCount: number;
  /** RGBA8UI texels `[hour][row][col]`, channels in `HEAT_VARIABLES` order; NO_NODE = none. */
  readonly texture: Uint8Array;
  /** Node index of each lattice cell `row * cols + col`, -1 where there is none. */
  readonly cellToNode: Int32Array;
  /** `[layer][hour][node]` level codes. */
  readonly levels: Uint8Array;
  /** `[variable wind, gust, rain, snow][hour][node]` scaled values. */
  readonly values: Int16Array;
  /** Corridor triangles: Web Mercator `x, y` pairs (0…1 world units) and their indices. */
  readonly vertices: Float32Array;
  /** Per vertex: outward normal `x, y` and coverage; (0, 0, 1) in the fill, coverage 0 on
   * the anti-aliasing fringe's outer side. */
  readonly edges: Float32Array;
  readonly indices: Uint32Array;
}
