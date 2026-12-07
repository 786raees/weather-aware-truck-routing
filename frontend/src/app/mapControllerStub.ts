import { Map as MapLibreMap, NavigationControl, setWorkerUrl } from 'maplibre-gl';
// MapLibre looks for its worker next to its own module, which bundling moves; point it at
// the self-contained worker file Vite emits as a hashed asset.
import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?worker&url';
import { blankStyle, muteBasemap, US_BOUNDS } from '../design/basemap';
import { tokens } from '../design/tokens';
import type { MapInset } from './mapInset';
import { stageBasemap, type StagedMap } from './basemapStages';

setWorkerUrl(workerUrl);

export interface MapControllerOptions {
  readonly styleUrl: string;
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

// Breathing room around the United States in the first view.
const FIT_PADDING = Number.parseFloat(tokens.space[6]);
const padding = ({ top, left }: MapInset) => ({ top, right: 0, bottom: 0, left });

/**
 * Local stand-in for STORY-11's `MapController` (ARCHITECTURE 5.2): a plain class that owns
 * the MapLibre map, held in a ref by `MapArea`. It throws when WebGL cannot start, which
 * `MapArea` shows as the S11 notice. Replaced by the real controller when STORY-11 merges.
 */
export class MapController {
  readonly map: MapLibreMap;
  private readonly options: MapControllerOptions;
  private inset: MapInset;
  private revealBasemap?: (map: StagedMap, done?: () => void) => void;
  /** Set while the basemap style is requested and has neither loaded nor failed. */
  private styleTimer?: ReturnType<typeof setTimeout>;
  private basemapFailed = false;
  /** Set once the user pans or zooms; until then a panel change refits the US. */
  private userMoved = false;

  constructor(container: HTMLElement, options: MapControllerOptions) {
    this.options = options;
    this.map = new MapLibreMap({
      container,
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
    // The camera centres on the part of the map an overlay panel leaves free.
    this.inset = options.inset;
    this.fitUnitedStates(0);
    // Camera moves from input carry the DOM event; the app's own moves do not.
    this.map.on('movestart', (event) => {
      if (event.originalEvent) this.userMoved = true;
    });
    // A dispatch map stays north-up: no rotation from touch or keyboard either.
    this.map.touchZoomRotate.disableRotation();
    this.map.keyboard.disableRotation();
    this.map.addControl(new NavigationControl({ showCompass: false }), 'bottom-right');

    this.map.on('style.load', () => {
      if (!this.styleTimer) return; // the blank fallback
      this.stopWaiting();
      if (!this.basemapFailed) return;
      this.basemapFailed = false;
      this.revealBasemap?.(this.map);
      options.onBasemapRestored();
    });
    // Ready once the staged reveal has drawn and the map has gone idle, so the loading cover
    // fades on light frames instead of popping inside the heavy ones that follow. The blank
    // fallback has nothing to reveal. 'idle' fires in the same render once nothing is pending.
    this.map.once('load', () => {
      if (this.revealBasemap) {
        this.revealBasemap(this.map, () => this.map.once('idle', () => options.onReady()));
      } else options.onReady();
    });
    // With a listener attached MapLibre does not log errors itself. Only a failed style is
    // reported: a single missing tile is not worth a notice.
    this.map.on('error', () => {
      if (this.styleTimer) this.fallBack();
    });
    this.loadBasemap();
  }

  /** Asks for the basemap style again after an outage; `onBasemapRestored` reports success. */
  retryBasemap(): void {
    if (!this.styleTimer) this.loadBasemap();
  }

  private loadBasemap(): void {
    this.styleTimer = setTimeout(() => this.fallBack(), STYLE_TIMEOUT_MS);
    // Replacing the style cancels a request still in flight, so a late answer is dropped.
    this.map.setStyle(this.options.styleUrl, {
      diff: false,
      transformStyle: (_, next) => {
        const staged = stageBasemap(muteBasemap(next));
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
    this.options.onBasemapUnavailable(again);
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
    this.map.fitBounds(US_BOUNDS, {
      padding: {
        top: top + FIT_PADDING,
        right: FIT_PADDING,
        bottom: FIT_PADDING,
        left: left + FIT_PADDING,
      },
      // The padding becomes the map's own, animated with the fit, so the inset moves with it.
      absolutePadding: true,
      linear: true,
      duration,
    });
  }

  destroy(): void {
    this.stopWaiting();
    this.map.remove();
  }
}
