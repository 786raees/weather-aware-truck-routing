import type { LngLatBoundsLike, Map as MapLibreMap } from 'maplibre-gl';
import { undashSolidLines, warmDashedLines } from './basemap';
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
    // Above every basemap fill and road but below its place labels, so town names stay
    // readable through the field; the route and marker layers STORY-15 adds go on top.
    const firstLabel = map.getLayersOrder().find((id) => map.getLayer(id)?.type === 'symbol');
    map.addLayer(this.heat, firstLabel);
  }

  /** Loads MapLibre, creates the map and resolves once its style has loaded. */
  static async create({
    container,
    styleUrl = MAP_STYLE_URL,
    bounds = LOWER_48,
    signal,
  }: MapControllerOptions): Promise<MapController> {
    const maplibre = await loadMapLibre();
    signal?.throwIfAborted();
    const map = new maplibre.Map({ container, style: styleUrl, bounds });
    const onAbort = () => map.remove();
    signal?.addEventListener('abort', onAbort, { once: true });
    const aborted = new Promise<never>((_, reject) => {
      signal?.addEventListener('abort', () => reject(signal.reason), { once: true });
    });
    await Promise.race([
      new Promise<void>((resolve) => map.once('load', () => resolve())),
      aborted,
    ]);
    undashSolidLines(map);
    // Shader work the first zoom would do, done now behind the caller's loading state.
    await Promise.race([warmDashedLines(map), aborted]);
    signal?.removeEventListener('abort', onAbort);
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
