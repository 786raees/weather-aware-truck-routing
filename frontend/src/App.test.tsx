import { render, screen } from '@testing-library/react';
import { afterEach, beforeAll, expect, test, vi } from 'vitest';
import { mockViewport } from './test/viewport';
import { App } from './App';
import { formChunk } from './trip/formChunk';

// The map (and its WebGL check) waits for the lazy form, transformed once here.
beforeAll(() => formChunk.load(), 60_000);

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

test('renders the S1 empty state with the map notice when WebGL is missing', async () => {
  mockViewport(1440);
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockReturnValue(null);
  render(<App />);
  expect(
    screen.getByRole('heading', { level: 1, name: 'Weather-Aware Truck Routing' }),
  ).toBeInTheDocument();
  expect(screen.getByRole('button', { name: /Try Dallas, TX/ })).toBeInTheDocument();
  expect(screen.getByRole('slider', { name: 'Forecast hour' })).toHaveAttribute(
    'aria-disabled',
    'true',
  );
  // After the form: the WebGL check runs when the map would start.
  expect(
    await screen.findByText('The map needs WebGL', {}, { timeout: 10_000 }),
  ).toBeInTheDocument();
  expect(screen.getByRole('link', { name: /OpenFreeMap/ })).toBeInTheDocument();
});
