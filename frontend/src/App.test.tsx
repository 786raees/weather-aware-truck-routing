import { render, screen } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import { mockViewport } from './test/viewport';
import { App } from './App';

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

test('renders the S1 empty state with the map notice when WebGL is missing', () => {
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
  expect(screen.getByText('The map needs WebGL')).toBeInTheDocument();
  expect(screen.getByRole('link', { name: /OpenFreeMap/ })).toBeInTheDocument();
});
