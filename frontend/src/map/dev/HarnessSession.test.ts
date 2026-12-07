import { http, HttpResponse } from 'msw';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { server } from '../../test/server';
import reference from '../../test/fixtures/api/reference.json';
import { decodeHeatmap } from '../heatmap/pack';
import type { HeatmapInput } from '../heatmap/types';
import type { MapController } from '../MapController';
import { HarnessSession } from './HarnessSession';

const FIXTURE = 'http://localhost/fixtures/reference.json';

beforeEach(() => {
  vi.useFakeTimers({ toFake: ['requestAnimationFrame', 'cancelAnimationFrame', 'performance'] });
  server.use(http.get(FIXTURE, () => HttpResponse.json(reference)));
});
afterEach(() => {
  vi.useRealTimers();
});

/** A session on a stand-in map that records the hours sent to the layer, after a load of
 * the reference fixture (departure Tue 8 AM Central). */
async function loadedSession() {
  const heat = { setHour: vi.fn(), setVariable: vi.fn(), setVisible: vi.fn() };
  const map = {
    getSource: () => ({ setData: vi.fn() }),
    fitBounds: vi.fn(),
    getContainer: () => document.createElement('div'),
    once: vi.fn(),
  };
  const controller = {
    heat,
    map,
    setHeatmap: async (input: HeatmapInput) => decodeHeatmap(input),
    destroy: vi.fn(),
  };
  const slider = Object.assign(document.createElement('input'), { type: 'range', max: '1' });
  const view = {
    slider,
    time: document.createElement('output'),
    hover: document.createElement('output'),
    play: document.createElement('button'),
    panel: document.createElement('section'),
  };
  const session = new HarnessSession(view);
  session.controller = controller as unknown as MapController;
  await session.load(FIXTURE);
  return { session, view, hours: () => heat.setHour.mock.calls.map(([hour]) => hour) };
}

test('after a load, the slider and the time read the FR-20 label in the trip’s zone', async () => {
  const { view, hours } = await loadedSession();
  expect(hours()).toEqual([0]);
  expect(view.slider.max).toBe('48');
  expect(view.time.textContent).toBe('Tue 8 AM CT · +0 h after departure');
  expect(view.slider.getAttribute('aria-valuetext')).toBe('Tue 8 AM CT · +0 h after departure');
});

test('while the heatmap is hidden, the hover readout asks to show it', async () => {
  const { session, view } = await loadedSession();
  expect(view.hover.textContent).toBe('Point at the corridor to read the nearest node.');
  session.setVisible(false);
  expect(view.hover.textContent).toBe('Show the heatmap to read a node.');
  session.setVisible(true);
  expect(view.hover.textContent).toBe('Point at the corridor to read the nearest node.');
});

test('slider input changes the hour at most once a frame, to the latest value', async () => {
  const { session, view, hours } = await loadedSession();
  session.requestHour(3);
  session.requestHour(9);
  session.requestHour(17);
  expect(hours()).toEqual([0]); // nothing until the next animation frame

  vi.advanceTimersToNextFrame();
  expect(hours()).toEqual([0, 17]);
  expect(view.time.textContent).toBe('Wed 1 AM CT · +17 h after departure');

  vi.advanceTimersToNextFrame(); // no input, no change
  session.requestHour(18);
  vi.advanceTimersToNextFrame();
  expect(hours()).toEqual([0, 17, 18]);
});

test('Play runs at 2 h/s from the current hour, wraps after the last, and Pause stops it', async () => {
  const { session, view, hours } = await loadedSession();
  session.requestHour(46);
  vi.advanceTimersToNextFrame();

  session.togglePlay();
  expect(view.play.getAttribute('aria-pressed')).toBe('true');
  expect(view.play.textContent).toBe('Pause');
  vi.advanceTimersByTime(1_100); // 2.2 hours of play
  expect(hours()).toEqual([0, 46, 47, 48]);
  expect(view.slider.valueAsNumber).toBe(48);
  vi.advanceTimersByTime(600); // past the 49th hour: back to the first
  expect(hours()).toEqual([0, 46, 47, 48, 0]);

  session.togglePlay();
  expect(view.play.getAttribute('aria-pressed')).toBe('false');
  expect(view.play.textContent).toBe('Play');
  vi.advanceTimersByTime(2_000);
  expect(hours()).toEqual([0, 46, 47, 48, 0]);
});
