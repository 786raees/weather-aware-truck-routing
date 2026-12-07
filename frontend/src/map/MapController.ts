import type {
  ErrorEvent as MapErrorEvent,
  LngLatBoundsLike,
  Map as MapLibreMap,
} from 'maplibre-gl';
import { firstSymbolLayer, undashSolidLines, warmDashedLines } from './basemap';
import { HeatmapDecoder } from './heatmap/decoder';
import { HeatmapLayer } from './heatmap/HeatmapLayer';
import type { DecodedHeatmap, HeatmapInput } from './heatmap/types';
import { loadMapLibre } from './loadMapLibre';

/** OpenFreeMap positron unless `VITE_MAP_STYLE_URL` names another style (risk R4). */
export const MAP_STYLE_URL =
  import.meta.env.VITE_MAP_STYLE_URL || 'https://tiles.openfreemap.org/styles/positron';

export interface MapControllerOptions {
  readonly container: HTMLElement;
  readonly styleUrl?: string;
  /** Initial view; the lower 48 when absent. */
  readonly bounds?: LngLatBoundsLike;
  /** Abort before the map exists, e.g. when the view unmounts while MapLibre loads. */
  readonly signal?: AbortSignal;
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
    const map = new maplibre.Map({ container, style: styleUrl, bounds });
    const aborted = new Promise<never>((_, reject) => {
      signal?.addEventListener('abort', () => reject(signal.reason), { once: true });
    });
    try {
      await Promise.race([styleLoaded(map), aborted]);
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
function styleLoaded(map: MapLibreMap): Promise<void> {
  return new Promise((resolve, reject) => {
    const onError = ({ error }: MapErrorEvent) => {
      map.off('load', onLoad);
      reject(new Error(`the basemap did not load (${error.message})`, { cause: error }));
    };
    const onLoad = () => {
      map.off('error', onError);
      resolve();
    };
    map.once('load', onLoad);
    map.once('error', onError);
  });
}
