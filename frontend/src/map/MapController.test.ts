import { expect, test } from 'vitest';
import { BasemapError } from './MapController';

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
