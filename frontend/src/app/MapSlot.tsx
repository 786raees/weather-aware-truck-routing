import { Component, lazy, Suspense, useState, type ReactNode } from 'react';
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

/**
 * The map region's content: the lazy map chunk (kept out of the initial bundle, rule.md
 * section 10), or the S11 notice when the browser has no WebGL2.
 */
export function MapSlot({ webgl = hasWebGL2 }: { readonly webgl?: () => boolean }) {
  const [supported] = useState(webgl);
  // A rejected lazy() import is cached, so each retry needs a new lazy component.
  const [load, setLoad] = useState(() => ({ attempt: 0, MapArea: lazy(loadMapArea) }));
  const retry = () =>
    setLoad(({ attempt }) => ({ attempt: attempt + 1, MapArea: lazy(loadMapArea) }));

  if (!supported) return <NoWebGLNotice />;
  return (
    <MapErrorBoundary key={load.attempt} onRetry={retry}>
      <Suspense fallback={<MapLoading />}>
        <load.MapArea />
      </Suspense>
    </MapErrorBoundary>
  );
}
