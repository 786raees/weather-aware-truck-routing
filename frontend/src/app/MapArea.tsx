import 'maplibre-gl/dist/maplibre-gl.css';
import { useCallback, useContext, useEffect, useRef, useState } from 'react';
import { useAnnounce } from './announce';
import { MapController } from './mapControllerStub';
import { MapInsetContext } from './mapInset';
import { BasemapNotice, MapLoading, NoWebGLNotice } from './MapNotices';
import styles from './MapArea.module.css';

const STYLE_URL =
  import.meta.env.VITE_MAP_STYLE_URL || 'https://tiles.openfreemap.org/styles/positron';

type Status = 'loading' | 'ready' | 'no-webgl';

/** The lazily loaded map chunk: MapLibre, the muted basemap and the map-area notices. */
export default function MapArea() {
  const [status, setStatus] = useState<Status>('loading');
  // Set while the basemap is unavailable: whether a retry is in flight, and whether one failed.
  const [basemap, setBasemap] = useState<{ retrying: boolean; again: boolean } | null>(null);
  const announce = useAnnounce();
  const inset = useContext(MapInsetContext);
  const controllerRef = useRef<MapController>(null);
  const bannerRef = useRef<HTMLDivElement>(null);
  // Read when the map is created; later changes go through setInset below.
  const initialInset = useRef(inset);

  useEffect(() => {
    controllerRef.current?.setInset(inset);
  }, [inset]);

  // A ref callback with cleanup (React 19): the map lives exactly as long as its container.
  const mountMap = useCallback(
    (container: HTMLDivElement) => {
      let controller: MapController;
      try {
        controller = new MapController(container, {
          styleUrl: STYLE_URL,
          inset: initialInset.current,
          onReady: () => setStatus('ready'),
          onBasemapUnavailable: (again) => {
            setBasemap({ retrying: false, again });
            announce(
              again
                ? 'Basemap still unavailable.'
                : 'Basemap unavailable. Routes and weather still draw on a plain map.',
            );
          },
          onBasemapRestored: () => {
            // The banner is about to unmount: focus inside it would fall back to <body>.
            if (bannerRef.current?.contains(document.activeElement)) {
              controllerRef.current?.map.getCanvas().focus({ preventScroll: true });
            }
            setBasemap(null);
            announce('Basemap restored.');
          },
        });
      } catch {
        // WebGL2 was reported but MapLibre could not start it (blocklisted GPU, lost context).
        setStatus('no-webgl');
        return;
      }
      controllerRef.current = controller;
      return () => {
        controllerRef.current = null;
        controller.destroy();
      };
    },
    [announce],
  );

  return (
    <div className={styles.area} data-status={status}>
      <div ref={mountMap} className={styles.canvas} />
      <MapLoading done={status !== 'loading'} />
      {status === 'no-webgl' && <NoWebGLNotice />}
      {basemap && (
        <BasemapNotice
          ref={bannerRef}
          retrying={basemap.retrying}
          again={basemap.again}
          onRetry={() => {
            setBasemap({ ...basemap, retrying: true });
            controllerRef.current?.retryBasemap();
          }}
        />
      )}
    </div>
  );
}
