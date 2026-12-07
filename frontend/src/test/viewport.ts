import { vi } from 'vitest';

type Listener = () => void;

/**
 * A `window.matchMedia` stand-in for jsdom that answers `(min-width: Npx)` queries for a
 * given width and fires `change` when `resize` moves across a breakpoint.
 */
export function mockViewport(initialWidth: number) {
  let width = initialWidth;
  const lists: { query: string; matches: boolean; listeners: Set<Listener> }[] = [];
  const evaluate = (query: string): boolean => {
    const min = /\(min-width:\s*(\d+)px\)/.exec(query);
    return min ? width >= Number(min[1]) : false;
  };

  vi.stubGlobal(
    'matchMedia',
    vi.fn((query: string) => {
      const entry = { query, matches: evaluate(query), listeners: new Set<Listener>() };
      lists.push(entry);
      return {
        media: query,
        get matches() {
          return evaluate(query);
        },
        addEventListener: (_: 'change', listener: Listener) => entry.listeners.add(listener),
        removeEventListener: (_: 'change', listener: Listener) => entry.listeners.delete(listener),
      };
    }),
  );

  return {
    resize(next: number) {
      width = next;
      for (const entry of lists) {
        const matches = evaluate(entry.query);
        if (matches !== entry.matches) {
          entry.matches = matches;
          entry.listeners.forEach((listener) => listener());
        }
      }
    },
  };
}
