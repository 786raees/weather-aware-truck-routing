import { createContext } from 'react';
import { tokens } from '../design/tokens';

const px = (value: string): number => Number.parseFloat(value);

/** Pixels of map hidden under the panel at the top and left edges. */
export interface MapInset {
  readonly top: number;
  readonly left: number;
}

export const NO_INSET: MapInset = { top: 0, left: 0 };

/** Width the open tablet overlay panel covers at the map's left edge, margins included. */
export const OVERLAY_PANEL_INSET = px(tokens.size.panelTablet) + 2 * px(tokens.space[3]);

// Narrower than this beside the panel (a portrait tablet), the US fits better below it.
const MIN_FREE_WIDTH = 560;
// Shorter than this below the panel (the trip form fills it), the US draws larger beside it.
const MIN_FREE_HEIGHT = 280;

/**
 * Where the open tablet panel leaves the most map: beside it, or below it when the strip
 * beside it is too narrow and the one below tall enough. `panelBottom` is measured from the
 * map's top edge.
 */
export const overlayInset = (
  mapWidth: number,
  mapHeight: number,
  panelBottom: number,
): MapInset => {
  const top = Math.round(panelBottom) + px(tokens.space[3]);
  return mapWidth - OVERLAY_PANEL_INSET < MIN_FREE_WIDTH && mapHeight - top >= MIN_FREE_HEIGHT
    ? { top, left: 0 }
    : { top: 0, left: OVERLAY_PANEL_INSET };
};

/** Map hidden under the panel, so the camera can centre on the free part. */
export const MapInsetContext = createContext<MapInset>(NO_INSET);
