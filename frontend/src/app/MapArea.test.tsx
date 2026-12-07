import { act, render, screen } from '@testing-library/react';
import { beforeEach, expect, test, vi } from 'vitest';
import { LiveRegion } from './LiveRegion';
import MapArea from './MapArea';
import { MapInsetContext } from './mapInset';
import type { MapControllerOptions } from './mapControllerStub';

const controller = vi.hoisted(() => ({
  options: undefined as MapControllerOptions | undefined,
  throws: false,
  setInsetLeft: vi.fn(),
  destroy: vi.fn(),
}));

vi.mock('./mapControllerStub', () => ({
  MapController: class {
    constructor(_: HTMLElement, options: MapControllerOptions) {
      if (controller.throws) throw new Error('Failed to initialize WebGL');
      controller.options = options;
    }
    setInsetLeft = controller.setInsetLeft;
    destroy = controller.destroy;
  },
}));

beforeEach(() => {
  controller.options = undefined;
  controller.throws = false;
  controller.setInsetLeft.mockClear();
  controller.destroy.mockClear();
});

const renderArea = (inset = 0) =>
  render(
    <LiveRegion>
      <MapInsetContext value={inset}>
        <MapArea />
      </MapInsetContext>
    </LiveRegion>,
  );

test('shows loading until the map reports ready', () => {
  renderArea();
  expect(screen.getAllByRole('status')[0]).toHaveTextContent('Loading map');
  expect(controller.options?.styleUrl).toMatch(/^https:\/\/tiles\.openfreemap\.org\//);
  act(() => controller.options?.onReady());
  expect(screen.queryByText('Loading map')).not.toBeInTheDocument();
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
  expect(screen.queryByText('Loading map')).not.toBeInTheDocument();
});

test('passes the overlay inset at creation and when it changes; destroys on unmount', () => {
  const { rerender, unmount } = renderArea(404);
  expect(controller.options?.insetLeft).toBe(404);
  rerender(
    <LiveRegion>
      <MapInsetContext value={0}>
        <MapArea />
      </MapInsetContext>
    </LiveRegion>,
  );
  expect(controller.setInsetLeft).toHaveBeenLastCalledWith(0);
  unmount();
  expect(controller.destroy).toHaveBeenCalled();
});
