import { Component, lazy, Suspense, useEffect, useState, type ReactNode } from 'react';
import { formReady } from './formReady';
import { MapLoadErrorNotice, MapLoading, NoWebGLNotice } from './MapNotices';
import { mapChunk } from './mapChunk';
import { hasWebGL2 } from './webgl';

interface BoundaryProps {
  readonly children: ReactNode;
  readonly onRetry: () => void;
}

/** Catches a failed map-chunk download so the panel keeps working (rule.md section 9). */
class MapErrorBoundary extends Component<BoundaryProps, { failed: boolean }> {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    return this.state.failed ? (
      <MapLoadErrorNotice onRetry={this.props.onRetry} />
    ) : (
      this.props.children
    );
  }
}

const loadMapArea = () => mapChunk.load();

interface MapSlotProps {
  readonly webgl?: () => boolean;
  /** The map starts in the task after this settles (by default, the form's commit). */
  readonly after?: Promise<void>;
}

/**
 * The map region's content: the lazy map chunk (kept out of the initial bundle, rule.md
 * section 10), or the S11 notice when the browser has no WebGL2. The map runs only after the
 * trip form has mounted, so the form is usable first; its files are prefetched from first paint
 * (scripts/prefetch-map.ts), so it does not wait on the network as well.
 */
export function MapSlot({ webgl = hasWebGL2, after = formReady }: MapSlotProps) {
  // Creating a WebGL context to check for it takes a long task on some machines, so it is
  // done when the map starts, not during the first render.
  const [start, setStart] = useState<'waiting' | 'map' | 'no-webgl'>('waiting');
  useEffect(() => {
    let timer: ReturnType<typeof setTimeout> | undefined;
    let live = true;
    void after.then(() => {
      // A task of its own, so the form's commit paints before the map's work starts.
      if (live) timer = setTimeout(() => setStart(webgl() ? 'map' : 'no-webgl'), 0);
    });
    return () => {
      live = false;
      clearTimeout(timer);
    };
  }, [after, webgl]);
  // A rejected lazy() import is cached, so each retry needs a new lazy component.
  const [load, setLoad] = useState(() => ({ attempt: 0, MapArea: lazy(loadMapArea) }));
  const retry = () =>
    setLoad(({ attempt }) => ({ attempt: attempt + 1, MapArea: lazy(loadMapArea) }));

  if (start === 'no-webgl') return <NoWebGLNotice />;
  if (start === 'waiting') return <MapLoading />;
  return (
    <MapErrorBoundary key={load.attempt} onRetry={retry}>
      <Suspense fallback={<MapLoading />}>
        <load.MapArea />
      </Suspense>
    </MapErrorBoundary>
  );
}
