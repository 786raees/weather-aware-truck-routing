/** The lazily loaded trip form chunk; an object so a test can make the download fail. */
export const formChunk = { load: () => import('./TripForm') };
