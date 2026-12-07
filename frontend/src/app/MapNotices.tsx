import { useEffect, useRef, type Ref } from 'react';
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

/** Marks the page region around the returned ref `aria-busy` while `busy`. */
function useRegionBusy<T extends HTMLElement>(busy: boolean) {
  const ref = useRef<T>(null);
  useEffect(() => {
    if (!busy) return;
    const region = ref.current?.closest('[data-region]');
    region?.setAttribute('aria-busy', 'true');
    return () => region?.removeAttribute('aria-busy');
  }, [busy]);
  return ref;
}

interface BasemapNoticeProps {
  readonly onRetry: () => void;
  /** A retry is in flight: the button waits and the map region is busy. */
  readonly retrying?: boolean;
  /** A retry has already failed once. */
  readonly again?: boolean;
  readonly ref?: Ref<HTMLDivElement>;
}

/** Risk R4: OpenFreeMap did not answer, so routes and weather draw on a plain background. */
export function BasemapNotice({
  onRetry,
  retrying = false,
  again = false,
  ref,
}: BasemapNoticeProps) {
  const button = useRegionBusy<HTMLButtonElement>(retrying);
  return (
    <Notice
      ref={ref}
      icon={<Layers />}
      title="Basemap unavailable"
      variant="banner"
      action={
        // aria-disabled, not disabled, so the button keeps focus while it waits.
        <button
          ref={button}
          type="button"
          className={styles.action}
          aria-disabled={retrying || undefined}
          onClick={retrying ? undefined : onRetry}
        >
          {retrying ? 'Retrying…' : 'Retry'}
        </button>
      }
    >
      {again
        ? 'Still unavailable. Routes and weather still draw on a plain map.'
        : 'Roads and place names could not load. Routes and weather still draw on a plain map.'}
    </Notice>
  );
}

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

/**
 * Covers the map while its code and basemap style load, then fades out once `done`. While it
 * shows, the map region is `aria-busy` instead of announcing a status on every page load.
 */
export function MapLoading({ done = false }: { readonly done?: boolean }) {
  const ref = useRegionBusy<HTMLDivElement>(!done);
  return (
    <div ref={ref} className={styles.loading} data-done={done || undefined}>
      <span className={styles.loadingBar} aria-hidden="true" />
      Loading map
    </div>
  );
}
