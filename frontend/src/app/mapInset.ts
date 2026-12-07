import { createContext } from 'react';
import { tokens } from '../design/tokens';

const px = (value: string): number => Number.parseFloat(value);

/** Width the open tablet overlay panel covers at the map's left edge, margins included. */
export const OVERLAY_PANEL_INSET = px(tokens.size.panelTablet) + 2 * px(tokens.space[3]);

/** Pixels of map hidden under the panel, so the camera can centre on the free part. */
export const MapInsetContext = createContext(0);
