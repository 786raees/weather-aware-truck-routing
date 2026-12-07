import { expect, test } from 'vitest';
import { OVERLAY_PANEL_INSET, overlayInset } from './mapInset';

test('a landscape tablet centres the map beside the panel', () => {
  expect(overlayInset(1024, 400)).toEqual({ top: 0, left: OVERLAY_PANEL_INSET });
});

test('a portrait tablet fits the map below the panel', () => {
  expect(overlayInset(768, 400.4)).toEqual({ top: 412, left: 0 });
});
