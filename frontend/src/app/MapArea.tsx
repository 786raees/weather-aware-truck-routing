import { useCallback, useContext, useEffect, useRef, useState } from 'react';
import { MAP_STYLE_URL, MapController } from '../map/MapController';
import { useAnnounce } from './announce';
import { MapInsetContext } from './mapInset';
import { BasemapNotice, MapLoading, NoWebGLNotice } from './MapNotices';
import styles from './MapArea.module.css';

type Status = 'loading' | 'ready' | 'no-webgl';

/** "Retrying…" shows at least this long, so a fast failure still reads as a retry. */
const RETRY_FEEDBACK_MS = 600;

/** The lazily loaded map chunk: MapLibre, the muted basemap and the map-area notices. */
export default function MapArea() {
  const [status, setStatus] = useState<Status>('loading');
  // Set while the basemap is unavailable: whether a retry is in flight, and whether one failed.
  const [basemap, setBasemap] = useState<{ retrying: boolean; again: boolean } | null>(null);
  const announce = useAnnounce();
  const inset = useContext(MapInsetContext);
  const controllerRef = useRef<MapController>(null);
  const bannerRef = useRef<HTMLDivElement>(null);
  // When the last retry started, and the failure report held back until it has shown.
  const retryStarted = useRef(0);
  const heldFailure = useRef<ReturnType<typeof setTimeout>>(undefined);
  // Read when the map is created; later changes go through setInset below.
  const insetRef = useRef(inset);

  useEffect(() => {
    insetRef.current = inset;
    controllerRef.current?.setInset(inset);
  }, [inset]);

  // A ref callback with cleanup (React 19): the map lives exactly as long as its container.
  const mountMap = useCallback(
    (container: HTMLDivElement) => {
      let controller: MapController | undefined;
      let removed = false;
      MapController.open({
        container,
        styleUrl: MAP_STYLE_URL,
        inset: insetRef.current,
        onReady: () => setStatus('ready'),
        onBasemapUnavailable: (again) => {
          const report = () => {
            setBasemap({ retrying: false, again });
            announce(
              again
                ? 'Basemap still unavailable.'
                : 'Basemap unavailable. Routes and weather still draw on a plain map.',
            );
          };
          // A retry that fails at once would flash "Retrying…" for a frame: hold it first.
          const wait = retryStarted.current + RETRY_FEEDBACK_MS - Date.now();
          if (again && wait > 0) heldFailure.current = setTimeout(report, wait);
          else report();
        },
        onBasemapRestored: () => {
          // The banner is about to unmount: focus inside it would fall back to <body>.
          if (bannerRef.current?.contains(document.activeElement)) {
            controllerRef.current?.map.getCanvas().focus({ preventScroll: true });
          }
          setBasemap(null);
          announce('Basemap restored.');
        },
      }).then(
        (opened) => {
          if (removed) {
            opened.destroy();
            return;
          }
          controller = opened;
          controllerRef.current = opened;
          opened.setInset(insetRef.current); // the panel may have moved meanwhile
        },
        // WebGL2 was reported but MapLibre could not start it (blocklisted GPU, lost context).
        () => {
          if (!removed) setStatus('no-webgl');
        },
      );
      return () => {
        removed = true;
        clearTimeout(heldFailure.current);
        controllerRef.current = null;
        controller?.destroy();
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
            retryStarted.current = Date.now();
            setBasemap({ ...basemap, retrying: true });
            announce('Retrying basemap.');
            controllerRef.current?.retryBasemap();
          }}
        />
      )}
    </div>
  );
}
