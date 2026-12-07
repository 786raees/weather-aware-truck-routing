import { setLocalTimeZone, resetLocalTimeZone } from '@internationalized/date';
import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, test, vi } from 'vitest';
import { App } from '../App';
import { mapChunk } from '../app/mapChunk';
import { placesHandler } from '../test/places';
import { server } from '../test/server';
import { mockViewport } from '../test/viewport';
import { initialTripForm, useTripForm } from './store';

vi.setConfig({ testTimeout: 30_000 });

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
  await screen.findByText('Map ready');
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
