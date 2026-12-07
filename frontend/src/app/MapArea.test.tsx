import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { beforeEach, expect, test, vi } from 'vitest';
import { LiveRegion } from './LiveRegion';
import MapArea from './MapArea';
import { MapInsetContext, NO_INSET } from './mapInset';
import type { MapControllerOptions } from './mapControllerStub';

const canvas = vi.hoisted(() => Object.assign(document.createElement('canvas'), { tabIndex: 0 }));

const controller = vi.hoisted(() => ({
  options: undefined as MapControllerOptions | undefined,
  throws: false,
  setInset: vi.fn(),
  retryBasemap: vi.fn(),
  destroy: vi.fn(),
}));

vi.mock('./mapControllerStub', () => ({
  MapController: class {
    constructor(_: HTMLElement, options: MapControllerOptions) {
      if (controller.throws) throw new Error('Failed to initialize WebGL');
      controller.options = options;
    }
    setInset = controller.setInset;
    retryBasemap = controller.retryBasemap;
    destroy = controller.destroy;
    // The map's canvas, focusable as MapLibre makes it.
    map = { getCanvas: () => canvas };
  },
}));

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
  act(() => controller.options?.onReady());
  act(() => controller.options?.onBasemapUnavailable(false));
  const region = screen.getByText('Basemap unavailable').closest('section');
  const live = screen.getAllByRole('status').find((el) => el.getAttribute('aria-live'));

  await userEvent.click(screen.getByRole('button', { name: 'Retry' }));
  const waiting = screen.getByRole('button', { name: 'Retrying…' });
  expect(waiting).toHaveAttribute('aria-disabled', 'true');
  expect(region).toHaveAttribute('aria-busy', 'true');
  await userEvent.click(waiting); // a second press while in flight does nothing
  expect(controller.retryBasemap).toHaveBeenCalledOnce();

  act(() => controller.options?.onBasemapUnavailable(true));
  expect(
    screen.getByText('Still unavailable. Routes and weather still draw on a plain map.'),
  ).toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Retry' })).not.toHaveAttribute('aria-disabled');
  expect(region).not.toHaveAttribute('aria-busy');
  expect(live).toHaveTextContent('Basemap still unavailable.');
});

test('MapLibre failing to start WebGL shows the S11 notice', () => {
  controller.throws = true;
  renderArea();
  expect(screen.getByText('The map needs WebGL')).toBeInTheDocument();
  expect(screen.getByText('Loading map')).toHaveAttribute('data-done');
});

test('passes the overlay inset at creation and when it changes; destroys on unmount', () => {
  const { rerender, unmount } = renderArea({ top: 0, left: 404 });
  expect(controller.options?.inset).toEqual({ top: 0, left: 404 });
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
