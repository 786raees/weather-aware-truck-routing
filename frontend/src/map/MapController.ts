import type {
  AttributionControlOptions,
  ErrorEvent as MapErrorEvent,
  LngLatBoundsLike,
  Map as MapLibreMap,
} from 'maplibre-gl';
import { firstSymbolLayer, undashSolidLines, warmDashedLines } from './basemap';
import { HeatmapDecoder } from './heatmap/decoder';
import { HeatmapLayer } from './heatmap/HeatmapLayer';
import type { DecodedHeatmap, HeatmapInput } from './heatmap/types';
import { loadMapLibre } from './loadMapLibre';
import { mapTokens } from './mapTokens';

/** OpenFreeMap positron unless `VITE_MAP_STYLE_URL` names another style (risk R4). */
export const MAP_STYLE_URL =
  import.meta.env.VITE_MAP_STYLE_URL || 'https://tiles.openfreemap.org/styles/positron';

/** MapLibre's own credit, which a custom attribution would otherwise replace. */
const MAPLIBRE_CREDIT = '<a href="https://maplibre.org/" target="_blank">MapLibre</a>';

/** OpenFreeMap's credit exactly as its TileJSON gives it, so MapLibre drops that copy. */
const OPENFREEMAP_CREDIT =
  '<a href="https://openfreemap.org" target="_blank">OpenFreeMap</a> ' +
  '<a href="https://www.openmaptiles.org/" target="_blank">&copy; OpenMapTiles</a> ' +
  'Data from <a href="https://www.openstreetmap.org/copyright" target="_blank">OpenStreetMap</a>';

/**
 * The attribution control for a style. OpenFreeMap's credit arrives with its TileJSON, after
 * the style, and the control then grew and shifted the page; given from the first frame, the
 * control has its final size at once. Any other style keeps MapLibre's default control.
 */
export function attributionFor(styleUrl: string): AttributionControlOptions | undefined {
  if (new URL(styleUrl, location.href).host !== 'tiles.openfreemap.org') return undefined;
  return { compact: true, customAttribution: [MAPLIBRE_CREDIT, OPENFREEMAP_CREDIT] };
}

export interface MapControllerOptions {
  readonly container: HTMLElement;
  readonly styleUrl?: string;
  /** Initial view; the lower 48 when absent. */
  readonly bounds?: LngLatBoundsLike;
  /** Abort before the map exists, e.g. when the view unmounts while MapLibre loads. */
  readonly signal?: AbortSignal;
}

/**
 * The basemap's style, or a source it needs, failed to load. Its message is written for the
 * person at the screen (status and host, what to do); the raw error is its `cause`.
 */
export class BasemapError extends Error {
  constructor(cause: { message: string; status?: unknown; url?: unknown }, styleUrl: string) {
    const status = typeof cause.status === 'number' && cause.status > 0 ? cause.status : null;
    const host = new URL(typeof cause.url === 'string' ? cause.url : styleUrl, location.href).host;
    const what = status === null ? `no response from ${host}` : `HTTP ${status} from ${host}`;
    super(`The basemap did not load (${what}). Check the connection, then retry.`, { cause });
    this.name = 'BasemapError';
  }
}

/**
 * Folds a narrow map's attribution to its (i) button after `ms`, as MapLibre itself does on
 * the first drag; a wide map's credit is not compact and stays as it is. The button still
 * opens it (OSMF attribution guidelines).
 */
export function collapseAttributionAfter(container: HTMLElement, ms: number): void {
  setTimeout(() => {
    container
      .querySelector('.maplibregl-compact-show')
      ?.classList.remove('maplibregl-compact-show');
  }, ms);
}

const LOWER_48: LngLatBoundsLike = [
  [-125, 24],
  [-66.5, 49.5],
];

/**
 * Owns the MapLibre map (ARCHITECTURE §5.2): a plain class held in a ref, outside React.
 * Sources and layers are created once on load; later updates change data or uniforms in
 * place and never remove or re-add a layer (rule.md §10).
 */
export class MapController {
  readonly map: MapLibreMap;
  readonly heat = new HeatmapLayer();
  private readonly decoder = new HeatmapDecoder();
  private heatRequest = 0;

  private constructor(map: MapLibreMap) {
    this.map = map;
    // Below the place labels; route lines added before the same layer later sit above it.
    map.addLayer(this.heat, firstSymbolLayer(map));
    collapseAttributionAfter(map.getContainer(), mapTokens.attributionCollapseMs);
  }

  /**
   * Loads MapLibre, creates the map and resolves once its style has loaded. Rejects, and
   * removes the map, when the style fails to load (HTTP error, offline) or on abort.
   */
  static async create({
    container,
    styleUrl = MAP_STYLE_URL,
    bounds = LOWER_48,
    signal,
  }: MapControllerOptions): Promise<MapController> {
    const maplibre = await loadMapLibre();
    signal?.throwIfAborted();
    const attributionControl = attributionFor(styleUrl);
    const map = new maplibre.Map({
      container,
      style: styleUrl,
      bounds,
      ...(attributionControl && { attributionControl }), // undefined would remove the control
    });
    const aborted = new Promise<never>((_, reject) => {
      signal?.addEventListener('abort', () => reject(signal.reason), { once: true });
    });
    try {
      await Promise.race([styleLoaded(map, styleUrl), aborted]);
      undashSolidLines(map);
      // Shader work the first zoom would do, done now behind the caller's loading state.
      await Promise.race([warmDashedLines(map), aborted]);
    } catch (error) {
      map.remove();
      throw error;
    }
    return new MapController(map);
  }

  /**
   * Decodes a `/heatmap` response in the worker and shows it. Resolves with the decoded
   * data for hover lookups, or null when a newer response superseded this one.
   */
  async setHeatmap(input: HeatmapInput): Promise<DecodedHeatmap | null> {
    const request = ++this.heatRequest;
    const decoded = await this.decoder.decode(input);
    if (request !== this.heatRequest) return null;
    this.heat.setData(decoded);
    return decoded;
  }

  destroy(): void {
    this.decoder.terminate();
    this.map.remove();
  }
}

/**
 * Resolves on the map's `load`. An `error` before it means the style, or a source it needs,
 * failed (risk R4): `load` would never fire, so it rejects instead of waiting forever.
 */
function styleLoaded(map: MapLibreMap, styleUrl: string): Promise<void> {
  return new Promise((resolve, reject) => {
    const onError = ({ error }: MapErrorEvent) => {
      map.off('load', onLoad);
      console.error(error); // the raw error, for whoever opens the console
      reject(new BasemapError(error, styleUrl));
    };
    const onLoad = () => {
      map.off('error', onError);
      resolve();
    };
    map.once('load', onLoad);
    map.once('error', onError);
  });
}
