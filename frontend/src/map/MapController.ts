import type {
  AttributionControlOptions,
  ErrorEvent as MapErrorEvent,
  LngLatBoundsLike,
  Map as MapLibreMap,
} from 'maplibre-gl';
import type { MapInset } from '../app/mapInset';
import { tokens } from '../design/tokens';
import {
  blankStyle,
  firstSymbolLayer,
  muteBasemap,
  undashSolidLines,
  undashStyle,
  US_BOUNDS,
  warmDashedLines,
} from './basemap';
import { onceOrAfter, READY_FALLBACK_MS, stageBasemap, type StagedMap } from './basemapStages';
import { HeatmapDecoder } from './heatmap/decoder';
import { HeatmapLayer } from './heatmap/HeatmapLayer';
import type { DecodedHeatmap, HeatmapInput } from './heatmap/types';
import { loadMapLibre } from './loadMapLibre';
import { MAP_STYLE_URL } from './styleUrl';

// In a module of its own, so the entry can warm the style without loading the map.
export { MAP_STYLE_URL };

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

/** The app shell's map (`MapController.open`): the muted basemap, with a plain fallback. */
export interface ShellMapOptions {
  readonly container: HTMLElement;
  readonly styleUrl?: string;
  /** Pixels of map covered by an overlay panel at the top and left edges. */
  readonly inset: MapInset;
  /** Called once the first style (the basemap, or the blank fallback) has rendered. */
  readonly onReady: () => void;
  /**
   * Called when the basemap style fails or does not answer; the map falls back to blank.
   * `again` is true when a retry failed.
   */
  readonly onBasemapUnavailable: (again: boolean) => void;
  /** Called when `retryBasemap` brings the basemap back. */
  readonly onBasemapRestored: () => void;
}

/** A style request still unanswered after this is treated as an outage (risk R4). */
export const STYLE_TIMEOUT_MS = 10_000;

/** How long the shell's map stays still before it links the dashed-line shader. */
export const WARM_UP_QUIET_MS = 5_000;

// Breathing room around the United States in the shell's first view.
const FIT_PADDING = Number.parseFloat(tokens.space[6]);
// Narrower than this beside the panel (a portrait tablet), half the room lets the US fill it.
const NARROW_STRIP = 420;
const padding = ({ top, left }: MapInset) => ({ top, right: 0, bottom: 0, left });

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

/** Input on the map that folds a compact credit. */
const FOLD_ON = ['pointerdown', 'wheel', 'keydown'] as const;

/**
 * Folds a narrow map's attribution to its (i) button on the first input on the map (a press,
 * the wheel or a key), as MapLibre itself does on the first drag; a wide map's credit is not
 * compact and stays as it is. Folding with the input, not on a timer, keeps the shift out of
 * CLS (shifts within 500 ms of input do not count). The button still opens it (OSMF
 * attribution guidelines).
 */
export function foldAttributionOnInput(container: HTMLElement, input: HTMLElement): void {
  const fold = () => {
    for (const type of FOLD_ON) input.removeEventListener(type, fold, true);
    container
      .querySelector('.maplibregl-compact-show')
      ?.classList.remove('maplibregl-compact-show');
  };
  for (const type of FOLD_ON) input.addEventListener(type, fold, { capture: true, passive: true });
}

/**
 * Owns the MapLibre map (ARCHITECTURE §5.2): a plain class held in a ref, outside React.
 * Sources and layers are created once on load; later updates change data or uniforms in
 * place and never remove or re-add a layer (rule.md §10). Two ways in: `create` for the dev
 * heatmap harness (the style as served; a failed style rejects), and `open` for the app
 * shell (the muted basemap behind a loading cover, a blank fallback and a retry).
 */
export class MapController {
  readonly map: MapLibreMap;
  readonly heat = new HeatmapLayer();
  /** Started on the first heatmap, so a map that never shows one runs no worker. */
  private decoder?: HeatmapDecoder;
  private heatRequest = 0;
  private readonly shell?: ShellMapOptions;
  private inset: MapInset = { top: 0, left: 0 };
  private revealBasemap?: (map: StagedMap, done?: () => void) => void;
  /** Set while the basemap style is requested and has neither loaded nor failed. */
  private styleTimer?: ReturnType<typeof setTimeout>;
  private basemapFailed = false;
  /** Set once the user pans or zooms; until then a panel change refits the US. */
  private userMoved = false;
  /** Set by `destroy`: timers still pending then must not touch the removed map. */
  private removed = false;
  /** Whether layers can be added: `create` resolves after load; the shell swaps styles. */
  private styleLoaded: boolean;

  private constructor(map: MapLibreMap, shell?: ShellMapOptions) {
    this.map = map;
    this.shell = shell;
    this.styleLoaded = !shell;
    foldAttributionOnInput(map.getContainer(), map.getCanvasContainer());
    if (shell) this.startShell(shell);
    else this.attachHeat();
  }

  /**
   * Loads MapLibre, creates the map and resolves once its style has loaded. Rejects, and
   * removes the map, when the style fails to load (HTTP error, offline) or on abort.
   */
  static async create({
    container,
    styleUrl = MAP_STYLE_URL,
    bounds = US_BOUNDS,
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
   * Loads MapLibre and creates the app shell's map, fitted to the US in the area the panel
   * leaves free. Resolves at once; the basemap loads behind it and `onReady` reports the
   * first frame. Rejects when WebGL cannot start (blocklisted GPU, lost context).
   */
  static async open(shell: ShellMapOptions): Promise<MapController> {
    const maplibre = await loadMapLibre();
    const map = new maplibre.Map({
      container: shell.container,
      attributionControl: false, // credited in the panel footnote (PRD 4.3)
      dragRotate: false,
      pitchWithRotate: false,
      touchPitch: false,
      // Zoomed out on a small map, the world repeats instead of ending in a blank edge.
      renderWorldCopies: true,
      // Labels appear at once instead of fading in over many extra frames.
      fadeDuration: 0,
      // The basemap only ever arrives through muteBasemap, whose output the unit tests pin;
      // re-validating its ~55 layers on every load is about 40 ms of main thread.
      validateStyle: false,
      locale: { 'Map.Title': 'Map. Arrow keys pan, plus and minus zoom.' },
    });
    // A dispatch map stays north-up: no rotation from touch or keyboard either.
    map.touchZoomRotate.disableRotation();
    map.keyboard.disableRotation();
    map.addControl(new maplibre.NavigationControl({ showCompass: false }), 'bottom-right');
    return new MapController(map, shell);
  }

  private startShell(shell: ShellMapOptions): void {
    const { map } = this;
    // The camera centres on the part of the map an overlay panel leaves free.
    this.inset = shell.inset;
    this.fitUnitedStates(0);
    // Camera moves from input carry the DOM event; the app's own moves do not.
    map.on('movestart', (event) => {
      if (event.originalEvent) this.userMoved = true;
    });
    map.on('style.load', () => {
      this.styleLoaded = true;
      if (this.decoder) this.attachHeat(); // a new style drops every custom layer
      if (!this.styleTimer) return; // the blank fallback
      this.stopWaiting();
      if (!this.basemapFailed) return;
      this.basemapFailed = false;
      this.revealBasemap?.(map);
      shell.onBasemapRestored();
    });
    // Ready once the staged reveal has drawn and the map has gone idle, so the loading cover
    // fades on light frames instead of popping inside the heavy ones that follow; never later
    // than READY_FALLBACK_MS after the reveal. `load` waits for every tile and TileJSON, and
    // one request that hangs holds it back for good, so the reveal starts STYLE_TIMEOUT_MS
    // after the first style at the latest, on whatever has drawn. The blank fallback has
    // nothing to reveal.
    map.once('style.load', () =>
      onceOrAfter(map, 'load', STYLE_TIMEOUT_MS, () => {
        if (this.removed) return; // a removed map throws on getLayer
        const ready = () => {
          if (this.removed) return;
          shell.onReady();
          this.warmUpWhenQuiet();
        };
        if (this.revealBasemap) {
          this.revealBasemap(map, () => onceOrAfter(map, 'idle', READY_FALLBACK_MS, ready));
        } else ready();
      }),
    );
    // With a listener attached MapLibre does not log errors itself. Only a failed style is
    // reported: a single missing tile is not worth a notice.
    map.on('error', () => {
      if (this.styleTimer) this.fallBack();
    });
    this.loadBasemap();
  }

  /**
   * Links the dashed-line shader the first zoom-in to county level would otherwise link
   * mid-zoom (55–80 ms on an integrated GPU), once the map has been still for
   * WARM_UP_QUIET_MS. Not during start-up: on a software-WebGL runner the link and its frames
   * added about 90 ms of blocking time and half a second to time-to-interactive.
   */
  private warmUpWhenQuiet(): void {
    const { map } = this;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const hold = () => clearTimeout(timer);
    const wait = () => {
      clearTimeout(timer);
      timer = setTimeout(warm, WARM_UP_QUIET_MS);
    };
    const warm = () => {
      map.off('movestart', hold);
      map.off('moveend', wait);
      if (!this.removed) void warmDashedLines(map);
    };
    map.on('movestart', hold);
    map.on('moveend', wait);
    wait();
  }

  /** Asks for the basemap style again after an outage; `onBasemapRestored` reports success. */
  retryBasemap(): void {
    if (this.shell && !this.styleTimer) this.loadBasemap();
  }

  private loadBasemap(): void {
    this.styleLoaded = false;
    this.styleTimer = setTimeout(() => this.fallBack(), STYLE_TIMEOUT_MS);
    // Replacing the style cancels a request still in flight, so a late answer is dropped.
    this.map.setStyle(this.shell?.styleUrl ?? MAP_STYLE_URL, {
      diff: false,
      transformStyle: (_, next) => {
        const staged = stageBasemap(muteBasemap(undashStyle(next)));
        this.revealBasemap = staged.reveal;
        return staged.style;
      },
    });
  }

  private stopWaiting(): void {
    clearTimeout(this.styleTimer);
    this.styleTimer = undefined;
  }

  private fallBack(): void {
    this.stopWaiting();
    const again = this.basemapFailed;
    this.basemapFailed = true;
    this.shell?.onBasemapUnavailable(again);
    this.styleLoaded = false;
    this.map.setStyle(blankStyle(), { diff: false, transformStyle: undefined });
  }

  /**
   * Keeps the view on the free area when the overlay panel opens, closes or grows: a refit of
   * the US until the user has moved the map, then only a shift of the padding.
   */
  setInset(inset: MapInset): void {
    if (inset.top === this.inset.top && inset.left === this.inset.left) return;
    this.inset = inset;
    const reduce = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    const duration = reduce ? 0 : Number.parseFloat(tokens.duration.base);
    if (this.userMoved) this.map.easeTo({ padding: padding(inset), duration });
    else this.fitUnitedStates(duration);
  }

  /** Fits the US into the area the panel leaves free, with breathing room on every side. */
  private fitUnitedStates(duration: number): void {
    const { top, left } = this.inset;
    const narrow = left > 0 && this.map.getContainer().clientWidth - left < NARROW_STRIP;
    const room = narrow ? FIT_PADDING / 2 : FIT_PADDING;
    this.map.fitBounds(US_BOUNDS, {
      padding: { top: top + room, right: room, bottom: room, left: left + room },
      // The padding becomes the map's own, animated with the fit, so the inset moves with it.
      absolutePadding: true,
      linear: true,
      duration,
    });
  }

  /** Adds the heatmap below the place labels, unless the style still has it. */
  private attachHeat(): void {
    // Below the place labels; route lines added before the same layer later sit above it.
    if (!this.map.getLayer(this.heat.id)) this.map.addLayer(this.heat, firstSymbolLayer(this.map));
  }

  /**
   * Decodes a `/heatmap` response in the worker and shows it. Resolves with the decoded
   * data for hover lookups, or null when a newer response superseded this one.
   */
  async setHeatmap(input: HeatmapInput): Promise<DecodedHeatmap | null> {
    const request = ++this.heatRequest;
    this.decoder ??= new HeatmapDecoder();
    // The shell adds the layer here, so its shaders link while the worker decodes; before
    // the first style has loaded, the style.load listener adds it.
    if (this.styleLoaded) this.attachHeat();
    const decoded = await this.decoder.decode(input);
    if (request !== this.heatRequest) return null;
    this.heat.setData(decoded);
    return decoded;
  }

  destroy(): void {
    this.removed = true;
    this.stopWaiting();
    this.decoder?.terminate();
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
