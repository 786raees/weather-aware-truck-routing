import { QueryClientProvider } from '@tanstack/react-query';
import { act, renderHook, waitFor } from '@testing-library/react';
import { http, HttpResponse } from 'msw';
import type { ReactNode } from 'react';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { placesHandler, PLACES_URL } from '../test/places';
import { testQueryClient } from '../test/query';
import { server } from '../test/server';
import { PLACES_DEBOUNCE_MS, usePlaces } from './usePlaces';

beforeEach(() => {
  // The debounce runs on a hand-stepped clock; each test hands back real timers before it
  // awaits the network (fetch and MSW need them).
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
});
afterEach(() => {
  vi.useRealTimers();
});

function setup(initial = '', enabled = true) {
  const client = testQueryClient();
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  const hook = renderHook(({ text, on }) => usePlaces(text, on), {
    wrapper,
    initialProps: { text: initial, on: enabled },
  });
  return Object.assign(hook, { client });
}

/** Whether a search for `q` has started (the request itself lands a tick later). */
const searched = (hook: ReturnType<typeof setup>, q: string): boolean =>
  hook.client.getQueryCache().find({ queryKey: ['places', q] }) !== undefined;

/** Types `word` one character at a time, `gapMs` apart. */
function type(hook: ReturnType<typeof setup>, word: string, gapMs: number) {
  for (let i = 1; i <= word.length; i += 1) {
    hook.rerender({ text: word.slice(0, i), on: true });
    act(() => vi.advanceTimersByTime(gapMs));
  }
}

test('AC 1: two characters send nothing', () => {
  const seen: string[] = [];
  server.use(placesHandler(seen));
  const hook = setup();
  type(hook, 'da', 100);
  act(() => vi.advanceTimersByTime(1000));
  expect(seen).toEqual([]);
  expect(hook.result.current.status).toBe('short');
});

test('AC 1: "dal" sends one request, 250 ms after the last keystroke', async () => {
  const seen: string[] = [];
  server.use(placesHandler(seen));
  const hook = setup();
  type(hook, 'dal', 0);
  // Literal times: rule.md section 10 sets the debounce at 250 ms, whatever the constant says.
  act(() => vi.advanceTimersByTime(249));
  expect(searched(hook, 'dal')).toBe(false);
  expect(hook.result.current.status).toBe('loading');
  act(() => vi.advanceTimersByTime(1));
  expect(searched(hook, 'dal')).toBe(true);
  vi.useRealTimers(); // the debounce is done: let the request run
  await waitFor(() => expect(seen).toEqual(['dal']));
  await waitFor(() => expect(hook.result.current.status).toBe('success'));
  expect(hook.result.current.results).toEqual([]);
});

test('AC 1: typing "dall" quickly sends one request in total', async () => {
  const seen: string[] = [];
  server.use(placesHandler(seen));
  const hook = setup();
  type(hook, 'dall', 200);
  act(() => vi.advanceTimersByTime(250));
  vi.useRealTimers(); // the debounce is done: let the request run
  await waitFor(() => expect(hook.result.current.status).toBe('success'));
  expect(seen).toEqual(['dall']);
  expect(hook.result.current.results[0]).toMatchObject({
    label: 'Dallas, TX, USA',
    timezone: 'America/Chicago',
  });
});

test('"dall" then "d": the old suggestions go at once, and never come back', async () => {
  server.use(placesHandler());
  const hook = setup('dall');
  act(() => vi.advanceTimersByTime(PLACES_DEBOUNCE_MS));
  vi.useRealTimers(); // the debounce is done: let the request run
  await waitFor(() => expect(hook.result.current.results).not.toHaveLength(0));
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  hook.rerender({ text: 'd', on: true });
  expect(hook.result.current).toMatchObject({ status: 'short', results: [] });
  act(() => vi.advanceTimersByTime(1000)); // the debounced query is now "d" too
  expect(hook.result.current).toMatchObject({ status: 'short', results: [] });
});

test('an extended text keeps the last answer while it loads; a replaced text drops it', async () => {
  server.use(placesHandler());
  const hook = setup('dall');
  act(() => vi.advanceTimersByTime(PLACES_DEBOUNCE_MS));
  vi.useRealTimers();
  await waitFor(() => expect(hook.result.current.results).not.toHaveLength(0));
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  hook.rerender({ text: 'dalla', on: true });
  expect(hook.result.current.status).toBe('loading');
  expect(hook.result.current.results).not.toHaveLength(0); // within the debounce
  act(() => vi.advanceTimersByTime(PLACES_DEBOUNCE_MS));
  expect(hook.result.current.results).not.toHaveLength(0); // "dalla" loads over "dall"
  hook.rerender({ text: 'austin', on: true });
  expect(hook.result.current).toMatchObject({ status: 'loading', results: [] });
  act(() => vi.advanceTimersByTime(PLACES_DEBOUNCE_MS));
  expect(hook.result.current.results).toHaveLength(0);
});

test('a search the text has moved past is aborted, not just ignored', async () => {
  const signals = new Map<string, AbortSignal>();
  server.use(
    http.get(PLACES_URL, async ({ request }) => {
      const q = new URL(request.url).searchParams.get('q') ?? '';
      signals.set(q, request.signal);
      if (q === 'dal') await new Promise((resolve) => setTimeout(resolve, 5000)); // slow
      return HttpResponse.json({ results: [] });
    }),
  );
  const hook = setup('dal');
  act(() => vi.advanceTimersByTime(PLACES_DEBOUNCE_MS));
  vi.useRealTimers(); // the debounce is done: let the request run
  await waitFor(() => expect(signals.has('dal')).toBe(true));
  expect(signals.get('dal')?.aborted).toBe(false);
  hook.rerender({ text: 'dallas', on: true });
  await waitFor(() => expect(signals.has('dallas')).toBe(true));
  await waitFor(() => expect(signals.get('dal')?.aborted).toBe(true));
  await waitFor(() => expect(hook.result.current.status).toBe('success'));
});

test('case and spacing do not start a new search; results are capped at 5', async () => {
  const seen: string[] = [];
  const six = Array.from({ length: 6 }, (_, i) => ({
    id: `p${i}`,
    label: `Place ${i}, TX, USA`,
    name: `Place ${i}`,
    region: 'TX',
    lat: 32,
    lon: -97,
    timezone: 'America/Chicago',
  }));
  server.use(
    http.get(PLACES_URL, ({ request }) => {
      seen.push(new URL(request.url).searchParams.get('q') ?? '');
      return HttpResponse.json({ results: six });
    }),
  );
  const hook = setup('  Place  ');
  act(() => vi.advanceTimersByTime(PLACES_DEBOUNCE_MS));
  vi.useRealTimers(); // the debounce is done: let the request run
  await waitFor(() => expect(hook.result.current.results).toHaveLength(5));
  vi.useFakeTimers({ toFake: ['setTimeout', 'clearTimeout'] });
  hook.rerender({ text: 'PLACE', on: true });
  act(() => vi.advanceTimersByTime(PLACES_DEBOUNCE_MS));
  expect(hook.result.current.status).toBe('success'); // the same normalised query: cached
  expect(seen).toEqual(['place']);
});

test('a resolved field never searches its own label', () => {
  const seen: string[] = [];
  server.use(placesHandler(seen));
  setup('Dallas, TX', false);
  act(() => vi.advanceTimersByTime(1000));
  expect(seen).toEqual([]);
});

test('a 503 is an error; retry asks again', async () => {
  let calls = 0;
  server.use(
    http.get(PLACES_URL, () => {
      calls += 1;
      return calls === 1
        ? HttpResponse.json(
            { error: { code: 'upstream_unavailable', message: 'Place search is unavailable.' } },
            { status: 503 },
          )
        : HttpResponse.json({ results: [] });
    }),
  );
  const hook = setup('dall');
  act(() => vi.advanceTimersByTime(PLACES_DEBOUNCE_MS));
  vi.useRealTimers(); // the debounce is done: let the request run
  await waitFor(() => expect(hook.result.current.status).toBe('error'));
  let answered: boolean | undefined;
  await act(async () => {
    answered = await hook.result.current.retry();
  });
  expect(answered).toBe(true); // the field opens its list on this
  await waitFor(() => expect(hook.result.current.status).toBe('success'));
  expect(calls).toBe(2);
});

test('a response that does not match the schema is an error, not data', async () => {
  server.use(http.get(PLACES_URL, () => HttpResponse.json({ results: [{ label: 'Dallas' }] })));
  const hook = setup('dall');
  act(() => vi.advanceTimersByTime(PLACES_DEBOUNCE_MS));
  vi.useRealTimers(); // the debounce is done: let the request run
  await waitFor(() => expect(hook.result.current.status).toBe('error'));
  expect(hook.result.current.results).toEqual([]);
});
