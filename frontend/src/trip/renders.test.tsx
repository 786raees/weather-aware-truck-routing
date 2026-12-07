import { setLocalTimeZone, resetLocalTimeZone } from '@internationalized/date';
import { QueryClientProvider } from '@tanstack/react-query';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import type { FunctionComponent } from 'react';
import { afterEach, beforeAll, expect, test, vi } from 'vitest';
import { App } from '../App';
import { mapChunk } from '../app/mapChunk';
import { placesHandler } from '../test/places';
import { testQueryClient } from '../test/query';
import { server } from '../test/server';
import { mockViewport } from '../test/viewport';
import { formChunk } from './formChunk';
import { initialTripForm, useTripForm } from './store';
import { TripForm } from './TripForm';

// Each field, still memoised as in the app, counting its renders by name.
const renders = vi.hoisted(() => new Map<string, number>());
async function counting(
  load: () => Promise<Record<string, unknown>>,
  name: string,
  key: (props: Record<string, unknown>) => string = () => name,
) {
  const { memo } = await import('react');
  const real = await load();
  const inner = (real[name] as unknown as { type: FunctionComponent<Record<string, unknown>> })
    .type;
  return {
    ...real,
    [name]: memo((props: Record<string, unknown>) => {
      renders.set(key(props), (renders.get(key(props)) ?? 0) + 1);
      return inner(props);
    }),
  };
}
vi.mock('./PlaceCombobox', (load) => counting(load, 'PlaceCombobox', (p) => String(p.field)));
vi.mock('./DepartureField', (load) => counting(load, 'DepartureField'));
vi.mock('./LoadWeightField', (load) => counting(load, 'LoadWeightField'));
vi.mock('./IntervalSegmented', (load) => counting(load, 'IntervalSegmented'));
vi.mock('./SubmitButton', (load) => counting(load, 'SubmitButton'));

vi.setConfig({ testTimeout: 30_000 });
// The lazy form's module graph is transformed once, here, not inside a test's wait.
beforeAll(() => formChunk.load(), 60_000);

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
  resetLocalTimeZone();
});

test('typing in the form never re-renders the map', async () => {
  setLocalTimeZone('America/Chicago');
  useTripForm.setState(initialTripForm(Date.now()));
  server.use(placesHandler());
  mockViewport(1440);
  // WebGL present, and a stand-in for the lazy map chunk that counts its renders.
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue({
    getExtension: () => null,
  } as unknown as RenderingContext);
  let renders = 0;
  const CountingMap = () => {
    renders += 1;
    return <p>Map ready</p>;
  };
  vi.spyOn(mapChunk, 'load').mockResolvedValue({ default: CountingMap });

  render(<App />);
  await screen.findByText('Map ready', {}, { timeout: 10_000 });
  const before = renders;

  const user = userEvent.setup();
  await user.type(screen.getByRole('combobox', { name: 'Origin' }), 'dall');
  await screen.findByRole('option', { name: 'Dallas, TX' }, { timeout: 5_000 });
  await user.keyboard('{ArrowDown}{Enter}');
  await user.type(screen.getByRole('textbox', { name: 'Load weight (cargo)' }), '42000');
  await user.click(screen.getByRole('radio', { name: '50 mi' }));

  expect(useTripForm.getState().origin.place?.name).toBe('Dallas');
  expect(renders).toBe(before);
});

test('typing in one field re-renders only that field', async () => {
  // The 10 s clock stays still, so only typing can cause a render.
  vi.useFakeTimers({ toFake: ['setInterval', 'clearInterval'] });
  setLocalTimeZone('America/Chicago');
  useTripForm.setState(initialTripForm(Date.now()));
  server.use(placesHandler());
  render(
    <QueryClientProvider client={testQueryClient()}>
      <TripForm />
    </QueryClientProvider>,
  );
  const user = userEvent.setup();
  const snapshot = () => Object.fromEntries(renders);

  let before = snapshot();
  await user.type(screen.getByRole('textbox', { name: 'Load weight (cargo)' }), '4200');
  let after = snapshot();
  expect(after.LoadWeightField).toBeGreaterThan(before.LoadWeightField ?? 0);
  for (const other of ['origin', 'destination', 'DepartureField', 'IntervalSegmented'])
    expect(after[other], other).toBe(before[other]);

  await user.click(screen.getByRole('combobox', { name: 'Origin' })); // Load formats on blur
  before = snapshot();
  await user.keyboard('zz');
  after = snapshot();
  expect(after.origin).toBeGreaterThan(before.origin ?? 0);
  for (const other of ['destination', 'DepartureField', 'LoadWeightField', 'IntervalSegmented'])
    expect(after[other], other).toBe(before[other]);
  vi.useRealTimers();
});
