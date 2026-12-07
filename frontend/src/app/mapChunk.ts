/** The lazily loaded map chunk; an object so a test can make the download fail. */
export const mapChunk = { load: () => import('./MapArea') };
