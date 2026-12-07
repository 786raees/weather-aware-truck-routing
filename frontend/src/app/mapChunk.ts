import { loadMapLibre } from '../map/loadMapLibre';

/**
 * The lazily loaded map chunk, with MapLibre fetched beside it rather than after it; an
 * object so a test can make the download fail.
 */
export const mapChunk = {
  load: () => Promise.all([import('./MapArea'), loadMapLibre()]).then(([module]) => module),
};
