import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, expect, test, vi } from 'vitest';
import { mapChunk } from './mapChunk';
import { MapSlot } from './MapSlot';

afterEach(() => {
  vi.restoreAllMocks();
});

const fakeMapArea = () => Promise.resolve({ default: () => <p>Map ready</p> });

test('without WebGL the S11 notice shows and the map chunk is never downloaded', async () => {
  const load = vi.spyOn(mapChunk, 'load');
  render(<MapSlot webgl={() => false} after={Promise.resolve()} />);
  expect(await screen.findByText('The map needs WebGL')).toBeInTheDocument();
  expect(screen.getByText(/route results in the panel still work/i)).toBeInTheDocument();
  expect(load).not.toHaveBeenCalled();
});

test('with WebGL it shows a loading state, then the lazily loaded map', async () => {
  vi.spyOn(mapChunk, 'load').mockImplementation(fakeMapArea);
  render(<MapSlot webgl={() => true} after={Promise.resolve()} />);
  expect(screen.getByText('Loading map')).toBeInTheDocument();
  expect(await screen.findByText('Map ready')).toBeInTheDocument();
  expect(screen.queryByText('Loading map')).not.toBeInTheDocument();
});

test('a failed chunk download shows an error with a retry that loads it again', async () => {
  const load = vi
    .spyOn(mapChunk, 'load')
    .mockRejectedValueOnce(new Error('Failed to fetch dynamically imported module'))
    .mockImplementation(fakeMapArea);
  // React reports the caught render error to the console; the boundary handles it.
  vi.spyOn(console, 'error').mockImplementation(() => undefined);

  render(<MapSlot webgl={() => true} after={Promise.resolve()} />);
  expect(await screen.findByText('The map could not load')).toBeInTheDocument();

  await userEvent.click(screen.getByRole('button', { name: 'Retry' }));
  expect(await screen.findByText('Map ready')).toBeInTheDocument();
  expect(load).toHaveBeenCalledTimes(2);
});

test('the map chunk is requested only once the form is ready', async () => {
  const load = vi.spyOn(mapChunk, 'load').mockImplementation(fakeMapArea);
  let ready = () => {};
  const after = new Promise<void>((resolve) => (ready = resolve));
  const webgl = vi.fn(() => true);
  render(<MapSlot webgl={webgl} after={after} />);
  await act(async () => {}); // effects run, the promise is still pending
  expect(screen.getByText('Loading map')).toBeInTheDocument();
  expect(load).not.toHaveBeenCalled();
  expect(webgl).not.toHaveBeenCalled(); // nor is a WebGL context created yet

  ready();
  expect(await screen.findByText('Map ready')).toBeInTheDocument();
  expect(load).toHaveBeenCalledTimes(1);
});
