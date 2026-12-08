import { act, fireEvent, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { LiveRegion } from './LiveRegion';
import MapArea from './MapArea';
import { MapInsetContext, NO_INSET } from './mapInset';
import type { ShellMapOptions } from '../map/MapController';

const canvas = vi.hoisted(() => Object.assign(document.createElement('canvas'), { tabIndex: 0 }));

const controller = vi.hoisted(() => ({
  options: undefined as ShellMapOptions | undefined,
  throws: false,
  setInset: vi.fn(),
  retryBasemap: vi.fn(),
  destroy: vi.fn(),
}));

vi.mock('../map/MapController', () => ({
  MAP_STYLE_URL: 'https://tiles.openfreemap.org/styles/positron',
  MapController: {
    open: (options: ShellMapOptions) => {
      if (controller.throws) return Promise.reject(new Error('Failed to initialize WebGL'));
      controller.options = options;
      return Promise.resolve({
        setInset: controller.setInset,
        retryBasemap: controller.retryBasemap,
        destroy: controller.destroy,
        // The map's canvas, focusable as MapLibre makes it.
        map: { getCanvas: () => canvas },
      });
    },
  },
}));

afterEach(() => {
  vi.useRealTimers();
});

beforeEach(() => {
  controller.options = undefined;
  controller.throws = false;
  controller.setInset.mockClear();
  controller.retryBasemap.mockClear();
  controller.destroy.mockClear();
});

const renderArea = (inset = NO_INSET) =>
  render(
    <LiveRegion>
      <MapInsetContext value={inset}>
        <MapArea />
      </MapInsetContext>
    </LiveRegion>,
  );

test('shows loading, with the map region busy, until the map reports ready', () => {
  render(
    <section data-region="map">
      <LiveRegion>
        <MapArea />
      </LiveRegion>
    </section>,
  );
  const loading = screen.getByText('Loading map');
  expect(loading.closest('section')).toHaveAttribute('aria-busy', 'true');
  expect(loading).not.toHaveAttribute('data-done');
  expect(controller.options?.styleUrl).toMatch(/^https:\/\/tiles\.openfreemap\.org\//);
  act(() => controller.options?.onReady());
  // Kept for its fade-out; the stylesheet hides it once data-done is set.
  expect(loading).toHaveAttribute('data-done');
  expect(loading.closest('section')).not.toHaveAttribute('aria-busy');
});

test('a failed basemap shows the notice with a retry, and a restored one hides it', async () => {
  renderArea();
  await act(async () => undefined); // the controller opens
  act(() => controller.options?.onBasemapUnavailable(false));
  expect(screen.getByText('Basemap unavailable')).toBeInTheDocument();
  const live = screen.getAllByRole('status').find((el) => el.getAttribute('aria-live'));
  expect(live).toHaveTextContent(/Basemap unavailable/);

  await userEvent.click(screen.getByRole('button', { name: 'Retry' }));
  expect(controller.retryBasemap).toHaveBeenCalledOnce();
  document.body.append(canvas);
  act(() => controller.options?.onBasemapRestored());
  expect(screen.queryByText('Basemap unavailable')).not.toBeInTheDocument();
  // Retry had focus as the banner went, so focus moves to the map.
  expect(canvas).toHaveFocus();
  canvas.remove();
  expect(live).toHaveTextContent('Basemap restored.');
});

test('a retry shows it is in flight, and a repeat failure says so', async () => {
  render(
    <section data-region="map">
      <LiveRegion>
        <MapArea />
      </LiveRegion>
    </section>,
  );
  await act(async () => undefined); // the controller opens
  // Fake time from here, so the 600 ms hold is measured exactly; fireEvent, not userEvent,
  // whose async clicks wait on timers.
  vi.useFakeTimers();
  act(() => controller.options?.onReady());
  act(() => controller.options?.onBasemapUnavailable(false));
  const region = screen.getByText('Basemap unavailable').closest('section');
  const live = screen.getAllByRole('status').find((el) => el.getAttribute('aria-live'));

  fireEvent.click(screen.getByRole('button', { name: 'Retry' }));
  const waiting = screen.getByRole('button', { name: 'Retrying…' });
  expect(live).toHaveTextContent('Retrying basemap.'); // polite: the press itself is heard
  expect(waiting).toHaveAttribute('aria-disabled', 'true');
  expect(region).toHaveAttribute('aria-busy', 'true');
  fireEvent.click(waiting); // a second press while in flight does nothing
  expect(controller.retryBasemap).toHaveBeenCalledOnce();

  // The retry fails at once; "Retrying…" still shows for RETRY_FEEDBACK_MS (600 ms).
  act(() => controller.options?.onBasemapUnavailable(true));
  act(() => vi.advanceTimersByTime(599));
  expect(screen.getByRole('button', { name: 'Retrying…' })).toBeInTheDocument();
  expect(region).toHaveAttribute('aria-busy', 'true');
  act(() => vi.advanceTimersByTime(1));
  expect(
    screen.getByText('Still unavailable. Routes and weather still draw on a plain map.'),
  ).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Retry' })).not.toHaveAttribute('aria-disabled');
  expect(region).not.toHaveAttribute('aria-busy');
  expect(live).toHaveTextContent('Basemap still unavailable.');
});

test('MapLibre failing to start WebGL shows the S11 notice', async () => {
  controller.throws = true;
  renderArea();
  expect(await screen.findByText('The map needs WebGL')).toBeInTheDocument();
  expect(screen.getByText('Loading map')).toHaveAttribute('data-done');
});

test('passes the overlay inset at creation and when it changes; destroys on unmount', async () => {
  const { rerender, unmount } = renderArea({ top: 0, left: 404 });
  expect(controller.options?.inset).toEqual({ top: 0, left: 404 });
  await act(async () => undefined); // the controller opens

  rerender(
    <LiveRegion>
      <MapInsetContext value={NO_INSET}>
        <MapArea />
      </MapInsetContext>
    </LiveRegion>,
  );
  expect(controller.setInset).toHaveBeenLastCalledWith(NO_INSET);
  unmount();
  expect(controller.destroy).toHaveBeenCalled();
});
