import workerUrl from 'maplibre-gl/dist/maplibre-gl-worker.mjs?url';

type MapLibre = typeof import('maplibre-gl');

let loading: Promise<MapLibre> | null = null;

/** MapLibre, its stylesheet and the token restyle of its controls, loaded once on first use
 * so they stay out of the initial bundle (rule.md §10). A bundled MapLibre cannot find its
 * worker next to itself, so the worker file is emitted as an asset and its URL set here. */
export function loadMapLibre(): Promise<MapLibre> {
  loading ??= Promise.all([
    import('maplibre-gl'),
    import('maplibre-gl/dist/maplibre-gl.css'),
    import('./mapChrome.css'),
  ]).then(
    ([maplibre]) => {
      maplibre.setWorkerUrl(workerUrl);
      return maplibre;
    },
    (error: unknown) => {
      loading = null; // let a later call retry, e.g. after a network blip
      throw error;
    },
  );
  return loading;
}
