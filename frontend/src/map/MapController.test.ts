import { expect, test, vi } from 'vitest';
import { BasemapError, attributionFor, collapseAttributionAfter } from './MapController';

const STYLE = 'https://tiles.openfreemap.org/styles/positron';

test('a basemap HTTP error names the status and the host, not the raw error', () => {
  const cause = { message: 'AJAXError: Internal Server Error (500): …', status: 500, url: STYLE };
  const error = new BasemapError(cause, 'https://elsewhere.example/style.json');
  expect(error.message).toBe(
    'The basemap did not load (HTTP 500 from tiles.openfreemap.org). Check the connection, then retry.',
  );
  expect(error.cause).toBe(cause);
});

test('a basemap that never answered names the style host', () => {
  for (const cause of [new TypeError('Failed to fetch'), { message: 'x', status: 0 }]) {
    expect(new BasemapError(cause, STYLE).message).toBe(
      'The basemap did not load (no response from tiles.openfreemap.org). Check the connection, then retry.',
    );
  }
});

test('OpenFreeMap’s credit is given from the first frame, beside MapLibre’s; other styles keep the default', () => {
  expect(attributionFor(STYLE)).toEqual({
    compact: true,
    customAttribution: [
      '<a href="https://maplibre.org/" target="_blank">MapLibre</a>',
      expect.stringMatching(
        /OpenFreeMap<\/a> .*&copy; OpenMapTiles<\/a> Data from .*OpenStreetMap<\/a>$/,
      ),
    ],
  });
  expect(attributionFor('https://elsewhere.example/style.json')).toBeUndefined();
});

test('a compact attribution folds after the delay; a wide one is left alone', () => {
  vi.useFakeTimers();
  const container = document.createElement('div');
  container.innerHTML =
    '<details class="maplibregl-ctrl-attrib maplibregl-compact maplibregl-compact-show" open></details>' +
    '<details class="maplibregl-ctrl-attrib" open></details>';
  const [compact, wide] = container.querySelectorAll('details');
  collapseAttributionAfter(container, 5000);
  vi.advanceTimersByTime(4999);
  expect(compact?.className).toContain('maplibregl-compact-show');
  vi.advanceTimersByTime(1);
  expect(compact?.className).toBe('maplibregl-ctrl-attrib maplibregl-compact');
  expect(wide?.className).toBe('maplibregl-ctrl-attrib');
  expect(wide?.open).toBe(true);
  vi.useRealTimers();
});
