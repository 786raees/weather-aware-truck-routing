import { useQuery } from '@tanstack/react-query';
import { useEffect, useMemo, useState } from 'react';
import { getJson } from './http';
import { limits } from './limits';
import { PlacesResponseSchema, type Place } from './schemas';

/** Typing pauses this long before a search is sent (FR-01, rule.md section 10). */
export const PLACES_DEBOUNCE_MS = 250;
export const MAX_SUGGESTIONS = 5;

const NONE: readonly Place[] = [];

export type PlacesStatus = 'short' | 'loading' | 'error' | 'success';

function useDebounced(value: string, delayMs: number): string {
  const [debounced, setDebounced] = useState(value);
  useEffect(() => {
    const timer = setTimeout(() => setDebounced(value), delayMs);
    return () => clearTimeout(timer);
  }, [value, delayMs]);
  return debounced;
}

/** Collapses case and whitespace, as the server's cache key does. */
const normalise = (text: string): string => text.trim().replace(/\s+/g, ' ').toLowerCase();

/**
 * Suggestions for `text`, debounced, from 3 characters, at most 5. `enabled` is false once
 * the field holds a chosen place, so its label is never searched.
 */
export function usePlaces(text: string, enabled: boolean) {
  const query = normalise(useDebounced(text, PLACES_DEBOUNCE_MS));
  const long = query.length >= limits.place_query_min_chars;
  const result = useQuery({
    queryKey: ['places', query],
    queryFn: ({ signal }) =>
      getJson(`/api/v1/places?q=${encodeURIComponent(query)}`, PlacesResponseSchema, signal),
    enabled: enabled && long,
    staleTime: Infinity, // the server caches places for 24 h; a session never needs a refetch
    retry: false, // the field offers its own retry
    // The last answer stays up while a query that extends it loads ("denv" to "denve"); a
    // replaced text ("denver" to "austin") or one too short shows none of it.
    placeholderData: (previous, previousQuery) =>
      long && previousQuery && query.startsWith(String(previousQuery.queryKey[1]))
        ? previous
        : undefined,
  });
  const typing = normalise(text) !== query;
  // Within the debounce the answer is for the last query: shown only while the text extends it.
  const stale = !normalise(text).startsWith(query);

  let status: PlacesStatus;
  if (normalise(text).length < limits.place_query_min_chars) status = 'short';
  else if (result.isError && !typing) status = 'error';
  else if (typing || result.isFetching || !result.data) status = 'loading';
  else status = 'success';
  // "dal" then "d": the debounced query is still "dal" for 250 ms; its answer is not shown.
  // Memoised: a new array each keystroke would make the combobox rebuild its collection.
  const hidden = status === 'short' || stale;
  const results = useMemo<readonly Place[]>(
    () => (hidden ? NONE : (result.data?.results.slice(0, MAX_SUGGESTIONS) ?? NONE)),
    [hidden, result.data],
  );
  // Resolves to whether the search answered this time.
  const retry = () => result.refetch().then((answer) => answer.isSuccess);
  return { results, status, retry };
}
