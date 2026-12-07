import {
  HEAT_VARIABLES,
  MISSING_VALUE,
  UNKNOWN_LEVEL,
  type DecodedHeatmap,
  type HeatVariable,
  type Lattice,
} from './types';

/** Web Mercator world units (0…1), the same formulas as MapLibre's `MercatorCoordinate`. */
export const mercatorX = (lon: number): number => (180 + lon) / 360;
export const mercatorY = (lat: number): number =>
  (180 - (180 / Math.PI) * Math.log(Math.tan(Math.PI / 4 + (lat * Math.PI) / 360))) / 360;
export const lonFromMercatorX = (x: number): number => x * 360 - 180;
export const latFromMercatorY = (y: number): number =>
  (360 / Math.PI) * Math.atan(Math.exp(((180 - y * 360) * Math.PI) / 180)) - 90;

export interface Cell {
  readonly row: number;
  readonly col: number;
}

/** Continuous lattice position: whole numbers fall on nodes, row 0 / col 0 is the
 * response's south-west node. The shader does the same arithmetic. */
export function gridPosition(lat: number, lon: number, lattice: Lattice): Cell {
  return {
    row: (lat - lattice.lat0) / lattice.step_deg - lattice.i_min,
    col: (lon - lattice.lon0) / lattice.step_deg - lattice.j_min,
  };
}

/** The response cell nearest to a point, or null outside it. A point halfway between nodes
 * goes north/east, as the backend's `nearest_node` does. */
export function nearestCell(lat: number, lon: number, lattice: Lattice): Cell | null {
  const g = gridPosition(lat, lon, lattice);
  const row = Math.floor(g.row + 0.5);
  const col = Math.floor(g.col + 0.5);
  if (!(row >= 0 && row < lattice.rows && col >= 0 && col < lattice.cols)) return null;
  return { row, col };
}

/** Latitude and longitude of a cell's node. */
export function cellCenter(cell: Cell, lattice: Lattice): { lat: number; lon: number } {
  return {
    lat: lattice.lat0 + (lattice.i_min + cell.row) * lattice.step_deg,
    lon: lattice.lon0 + (lattice.j_min + cell.col) * lattice.step_deg,
  };
}

// Int16 scales of the values (ARCHITECTURE §3.5): 0.1 mph, 0.001 in/hr and 0.01 in/hr.
const WIND_SCALE = 10;
const RAIN_SCALE = 1000;
const SNOW_SCALE = 100;

export interface HeatSample extends Cell {
  /** Level code of the chosen variable: 0…4 LOW…NO_TRAVEL, 5 UNKNOWN. */
  readonly level: number;
  readonly windMph: number | null;
  readonly gustMph: number | null;
  readonly rainInHr: number | null;
  readonly snowInHr: number | null;
}

/** The node nearest to a point at one hour (the hover lookup, ARCHITECTURE §4.4 step 6):
 * its level for `variable` and its raw values. Null where the corridor has no node. */
export function sampleHeatmap(
  heatmap: DecodedHeatmap,
  lat: number,
  lon: number,
  hour: number,
  variable: HeatVariable,
): HeatSample | null {
  if (!Number.isInteger(hour) || hour < 0 || hour >= heatmap.hourCount) {
    throw new RangeError(`hour ${hour} is outside 0…${heatmap.hourCount - 1}`);
  }
  const cell = nearestCell(lat, lon, heatmap.lattice);
  if (!cell) return null;
  const node = heatmap.cellToNode[cell.row * heatmap.lattice.cols + cell.col] ?? -1;
  if (node < 0) return null;
  const at = (layer: number): number =>
    (layer * heatmap.hourCount + hour) * heatmap.nodeCount + node;
  const value = (variable: number, scale: number): number | null => {
    const raw = heatmap.values[at(variable)] ?? MISSING_VALUE;
    return raw === MISSING_VALUE ? null : raw / scale;
  };
  return {
    ...cell,
    level: heatmap.levels[at(HEAT_VARIABLES.indexOf(variable))] ?? UNKNOWN_LEVEL,
    windMph: value(0, WIND_SCALE),
    gustMph: value(1, WIND_SCALE),
    rainInHr: value(2, RAIN_SCALE),
    snowInHr: value(3, SNOW_SCALE),
  };
}
