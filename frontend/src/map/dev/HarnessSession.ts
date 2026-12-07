import type {
  ExpressionSpecification,
  GeoJSONSource,
  GeoJSONSourceSpecification,
  LngLat,
} from 'maplibre-gl';
import { tokens } from '../../design/tokens';
import { sampleHeatmap } from '../heatmap/lattice';
import type { DecodedHeatmap, HeatVariable } from '../heatmap/types';
import { firstSymbolLayer } from '../basemap';
import { MapController } from '../MapController';
import { parseFixture, type HarnessHeatmap } from './fixture';
import { HOVER_HINTS, hourLabeller, hoverText } from './labels';
const PLAY_MS_PER_HOUR = 500; // 2 h/s (STORY-11 AC 6)
const ROUTES_SOURCE = 'harness-routes';

/** A route line width that grows with zoom from its thin to its full value (tokens.mapLayer). */
function byZoom({ thin, full }: { thin: number; full: number }): ExpressionSpecification {
  const { routeThinZoom, routeFullZoom } = tokens.mapLayer;
  return ['interpolate', ['linear'], ['zoom'], routeThinZoom, thin, routeFullZoom, full];
}

export interface HarnessSummary {
  readonly step: number;
  readonly nodes: number;
  readonly unknownNodes: number;
  readonly partial: boolean;
  readonly hours: number;
}

/** The DOM nodes the session writes to directly, so a slider tick renders no React. */
export interface HarnessView {
  readonly slider: HTMLInputElement;
  readonly time: HTMLOutputElement;
  readonly hover: HTMLOutputElement;
  readonly play: HTMLButtonElement;
  /** The control panel; the camera fit keeps the corridor clear of it where it floats. */
  readonly panel: HTMLElement;
}

/**
 * Drives the dev heatmap harness outside React: one map, one heatmap layer and one route
 * source created once; the slider, play loop and hover read and write plain fields.
 */
export class HarnessSession {
  controller: MapController | null = null;
  private decoded: DecodedHeatmap | null = null;
  private hourLabel: (hour: number) => string = (hour) => `+${hour} h`;
  private hour = 0;
  private pendingHour = 0;
  private hourFrame = 0;
  private variable: HeatVariable = 'overall';
  private playFrame = 0;
  private playOrigin = 0;
  private pointer: LngLat | null = null;
  private visible = true;
  private hoverFrame = 0;
  private readonly abort = new AbortController();
  private readonly view: HarnessView;

  constructor(view: HarnessView) {
    this.view = view;
  }

  /** Creates the map; rejects with an AbortError when destroyed first. */
  async start(container: HTMLElement): Promise<MapController> {
    const controller = await MapController.create({ container, signal: this.abort.signal });
    this.controller = controller;
    const { map } = controller;
    map.addSource(ROUTES_SOURCE, { type: 'geojson', data: lines([]) });
    const line = { 'line-join': 'round', 'line-cap': 'round' } as const;
    // Above the heatmap, under the basemap's place names, so the route never strikes them out.
    const labels = firstSymbolLayer(map);
    map.addLayer(
      {
        id: 'harness-route-casing',
        type: 'line',
        source: ROUTES_SOURCE,
        layout: line,
        paint: {
          'line-color': tokens.color.surface,
          'line-width': byZoom(tokens.mapLayer.routeCasingWidthPx),
        },
      },
      labels,
    );
    map.addLayer(
      {
        id: 'harness-route-line',
        type: 'line',
        source: ROUTES_SOURCE,
        layout: line,
        paint: {
          'line-color': tokens.color.text,
          'line-width': byZoom(tokens.mapLayer.routeWidthPx),
        },
      },
      labels,
    );
    map.on('mousemove', (e) => this.hoverAt(e.lngLat));
    map.on('mouseout', () => this.hoverAt(null));
    return controller;
  }

  /** Fetches a fixture, decodes its heatmap in the worker and shows it. */
  async load(src: string): Promise<HarnessSummary> {
    const controller = this.controller;
    if (!controller) throw new Error('harness map is not ready');
    performance.mark('heatmap:fetch');
    const response = await fetch(src);
    if (!response.ok) throw new Error(`fixture ${src}: HTTP ${response.status}`);
    // A preview server answers unknown paths with index.html, not a 404.
    const type = response.headers.get('content-type') ?? '';
    if (!type.includes('json'))
      throw new Error(`fixture ${src} is not JSON (${type || 'no type'})`);
    const fixture = parseFixture(await response.json());
    const decoded = await controller.setHeatmap(fixture.heatmap);
    if (!decoded) throw new Error('a newer fixture replaced this one');
    this.decoded = decoded;
    this.hourLabel = hourLabeller(fixture.trip);
    const source = controller.map.getSource<GeoJSONSource>(ROUTES_SOURCE);
    source?.setData(lines(fixture.routeLines));
    const bounds = corridorBounds(fixture.heatmap);
    if (bounds) controller.map.fitBounds(bounds, { padding: this.fitPadding(), duration: 0 });
    this.view.slider.max = String(decoded.hourCount - 1);
    this.showHour(Math.min(this.hour, decoded.hourCount - 1));
    // The mark lands after the first frame that draws the new data.
    controller.map.once('render', () => performance.mark('heatmap:applied'));
    const { coverage, lattice } = fixture.heatmap;
    return {
      step: lattice.step_deg,
      nodes: decoded.nodeCount,
      unknownNodes: coverage.unknown_nodes,
      partial: coverage.partial,
      hours: decoded.hourCount,
    };
  }

  /** Slider input: at most one hour change per animation frame (rule.md §10). */
  requestHour(hour: number): void {
    this.pendingHour = hour;
    this.hourFrame ||= requestAnimationFrame(() => {
      this.hourFrame = 0;
      this.showHour(this.pendingHour);
    });
  }

  setVariable(variable: HeatVariable): void {
    this.variable = variable;
    this.controller?.heat.setVariable(variable);
    this.writeHover();
  }

  setVisible(visible: boolean): void {
    this.visible = visible;
    this.controller?.heat.setVisible(visible);
    this.writeHover();
  }

  togglePlay(): void {
    if (this.playFrame) {
      cancelAnimationFrame(this.playFrame);
      this.playFrame = 0;
    } else {
      this.playOrigin = performance.now() - this.hour * PLAY_MS_PER_HOUR;
      this.playFrame = requestAnimationFrame(this.playTick);
    }
    this.view.play.setAttribute('aria-pressed', String(this.playFrame !== 0));
    this.view.play.textContent = this.playFrame ? 'Pause' : 'Play';
  }

  destroy(): void {
    this.abort.abort();
    cancelAnimationFrame(this.hourFrame);
    cancelAnimationFrame(this.playFrame);
    cancelAnimationFrame(this.hoverFrame);
    this.controller?.destroy();
    this.controller = null;
  }

  private readonly playTick = (now: number): void => {
    const count = this.decoded?.hourCount ?? 1;
    const hour = Math.floor((now - this.playOrigin) / PLAY_MS_PER_HOUR) % count;
    if (hour !== this.hour) this.showHour(hour);
    this.playFrame = requestAnimationFrame(this.playTick);
  };

  private showHour(hour: number): void {
    this.hour = hour;
    this.controller?.heat.setHour(hour);
    const label = this.hourLabel(hour);
    const { slider, time } = this.view;
    if (slider.valueAsNumber !== hour) slider.valueAsNumber = hour;
    slider.setAttribute('aria-valuetext', label);
    time.textContent = label;
    this.writeHover();
  }

  /** Keeps the corridor clear of the panel where it floats over the map (≥ 768 px), and of
   * the attribution where the panel is stacked under the map. */
  private fitPadding(): { top: number; right: number; bottom: number; left: number } {
    const gap = tokens.mapLayer.fitPaddingPx;
    const pad = { top: gap, right: gap, bottom: gap };
    const container = this.controller?.map.getContainer();
    const map = container?.getBoundingClientRect();
    const panel = this.view.panel.getBoundingClientRect();
    if (!map) return { ...pad, left: gap };
    // Below 768 px the panel sits under the map, not over it; the credit in the map's
    // bottom-right corner (two lines on a phone) is then all that covers its lower edge.
    if (panel.top >= map.bottom || panel.right >= map.right) {
      const corner = container?.querySelector('.maplibregl-ctrl-bottom-right');
      const credit = corner?.getBoundingClientRect();
      const bottom = credit?.height ? map.bottom - credit.top + gap : gap;
      return { ...pad, bottom, left: gap };
    }
    // Wider than half the map (768 portrait), it covers the bottom; otherwise the left.
    if (panel.width > map.width / 2)
      return { ...pad, bottom: map.bottom - panel.top + gap, left: gap };
    return { ...pad, left: panel.right - map.left + gap };
  }

  private hoverAt(lngLat: LngLat | null): void {
    this.pointer = lngLat;
    this.hoverFrame ||= requestAnimationFrame(() => {
      this.hoverFrame = 0;
      this.writeHover();
    });
  }

  private writeHover(): void {
    const { decoded, pointer } = this;
    const sample =
      decoded &&
      this.visible &&
      pointer &&
      sampleHeatmap(decoded, pointer.lat, pointer.lng, this.hour, this.variable);
    this.view.hover.textContent = sample
      ? hoverText(this.variable, sample)
      : !decoded
        ? HOVER_HINTS.loading
        : !this.visible
          ? HOVER_HINTS.hidden
          : HOVER_HINTS.idle;
  }
}

function lines(
  coordinates: readonly (readonly [number, number])[][],
): GeoJSONSourceSpecification['data'] {
  return {
    type: 'FeatureCollection',
    features: coordinates.map((line) => ({
      type: 'Feature',
      properties: {},
      geometry: { type: 'LineString', coordinates: line.map(([lon, lat]) => [lon, lat]) },
    })),
  };
}

function corridorBounds(heatmap: HarnessHeatmap): [[number, number], [number, number]] | null {
  let [west, south, east, north] = [Infinity, Infinity, -Infinity, -Infinity];
  for (const polygon of heatmap.corridor.coordinates) {
    for (const point of polygon[0] ?? []) {
      const [lon = NaN, lat = NaN] = point;
      [west, east] = [Math.min(west, lon), Math.max(east, lon)];
      [south, north] = [Math.min(south, lat), Math.max(north, lat)];
    }
  }
  return Number.isFinite(west + south + east + north)
    ? [
        [west, south],
        [east, north],
      ]
    : null;
}
