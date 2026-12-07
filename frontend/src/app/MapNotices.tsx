import { Layers, MapOff } from './icons';
import { Notice } from './Notice';
import styles from './Notice.module.css';

/** S11: the browser cannot draw WebGL, so the map is replaced by an explanation. */
export const NoWebGLNotice = () => (
  <Notice icon={<MapOff />} title="The map needs WebGL">
    This browser has WebGL turned off or unsupported, so the map cannot be drawn. Trip planning and
    route results in the panel still work.
  </Notice>
);

/** Risk R4: OpenFreeMap did not answer, so routes and weather draw on a plain background. */
export const BasemapNotice = () => (
  <Notice icon={<Layers />} title="Basemap unavailable" variant="banner">
    Roads and place names could not load. Routes and weather still draw on a plain map.
  </Notice>
);

/** The lazily loaded map code failed to download (offline, or a deploy replaced it). */
export const MapLoadErrorNotice = ({ onRetry }: { readonly onRetry: () => void }) => (
  <Notice
    icon={<MapOff />}
    title="The map could not load"
    action={
      <button type="button" className={styles.action} onClick={onRetry}>
        Retry
      </button>
    }
  >
    Check your connection and try again. The panel keeps working without the map.
  </Notice>
);

/** Shown while the map code and basemap style load. */
export const MapLoading = () => (
  <div className={styles.loading} role="status">
    <span className={styles.loadingBar} aria-hidden="true" />
    Loading map
  </div>
);
