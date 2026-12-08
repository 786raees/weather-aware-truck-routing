import { expect, test } from 'vitest';
import { OVERLAY_PANEL_INSET, overlayInset } from './mapInset';

test('a landscape tablet centres the map beside the panel', () => {
  expect(overlayInset(1024, 700, 400)).toEqual({ top: 0, left: OVERLAY_PANEL_INSET });
});

test('a portrait tablet fits the map below the panel', () => {
  expect(overlayInset(768, 960, 400.4)).toEqual({ top: 412, left: 0 });
});

test('a portrait tablet whose panel leaves too short a strip below centres beside it', () => {
  // The trip form makes the panel nearly the map's height: 948 of 960 px at 768×1024.
  expect(overlayInset(768, 960, 948)).toEqual({ top: 0, left: OVERLAY_PANEL_INSET });
  expect(overlayInset(768, 960, 960 - 280 - 12)).toEqual({ top: 680, left: 0 });
});
