/// <reference types="vite/client" />

interface ImportMetaEnv {
  /** Basemap style URL (public, no key); see frontend/.env.example. */
  readonly VITE_MAP_STYLE_URL?: string;
  /** API base URL; same-origin `/api/v1` by default. */
  readonly VITE_API_BASE_URL?: string;
}
