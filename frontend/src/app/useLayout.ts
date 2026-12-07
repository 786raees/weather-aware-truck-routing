import { useSyncExternalStore } from 'react';
import { tokens } from '../design/tokens';

/** The three responsive layouts (PRD 3.4): bottom sheet, overlay panel, side panel. */
export type Layout = 'mobile' | 'tablet' | 'desktop';

export const LAYOUT_QUERIES = {
  desktop: `(min-width: ${tokens.breakpoint.desktop}px)`,
  tablet: `(min-width: ${tokens.breakpoint.tablet}px)`,
} as const;

export function currentLayout(): Layout {
  if (window.matchMedia(LAYOUT_QUERIES.desktop).matches) return 'desktop';
  if (window.matchMedia(LAYOUT_QUERIES.tablet).matches) return 'tablet';
  return 'mobile';
}

function subscribe(onChange: () => void): () => void {
  const lists = Object.values(LAYOUT_QUERIES).map((query) => window.matchMedia(query));
  for (const list of lists) list.addEventListener('change', onChange);
  return () => {
    for (const list of lists) list.removeEventListener('change', onChange);
  };
}

/** The current layout; breakpoints come from the tokens so CSS needs no pixel media queries. */
export const useLayout = (): Layout => useSyncExternalStore(subscribe, currentLayout);
