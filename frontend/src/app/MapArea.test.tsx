import { act, render, screen } from '@testing-library/react';
import { beforeEach, expect, test, vi } from 'vitest';
import { LiveRegion } from './LiveRegion';
import MapArea from './MapArea';
import { MapInsetContext, NO_INSET } from './mapInset';
import type { MapControllerOptions } from './mapControllerStub';

const controller = vi.hoisted(() => ({
  options: undefined as MapControllerOptions | undefined,
  throws: false,
  setInset: vi.fn(),
  destroy: vi.fn(),
}));

vi.mock('./mapControllerStub', () => ({
  MapController: class {
    constructor(_: HTMLElement, options: MapControllerOptions) {
      if (controller.throws) throw new Error('Failed to initialize WebGL');
      controller.options = options;
    }
    setInset = controller.setInset;
    destroy = controller.destroy;
  },
}));

beforeEach(() => {
  controller.options = undefined;
  controller.throws = false;
  controller.setInset.mockClear();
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

test('a failed basemap shows the notice and is announced', () => {
  renderArea();
  act(() => controller.options?.onBasemapUnavailable());
  expect(screen.getByText('Basemap unavailable')).toBeInTheDocument();
  const live = screen.getAllByRole('status').find((el) => el.getAttribute('aria-live'));
  expect(live).toHaveTextContent(/Basemap unavailable/);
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
