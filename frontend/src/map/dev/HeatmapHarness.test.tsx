import { act, fireEvent, render, screen } from '@testing-library/react';
import { StrictMode } from 'react';
import { userEvent } from '@testing-library/user-event';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { BasemapError } from '../MapController';
import { HeatmapHarness } from './HeatmapHarness';
import type { HarnessSummary } from './HarnessSession';

// The real session needs WebGL; the e2e specs drive it. Here each test settles `start` and
// `load` by hand to walk the page through its states.
const session = vi.hoisted(() => ({
  starts: [] as { resolve: (value: unknown) => void; reject: (error: unknown) => void }[],
  get start() {
    return this.starts.at(-1)?.resolve;
  },
  load: vi.fn<(src: string) => Promise<unknown>>(),
  requestHour: vi.fn<(hour: number) => void>(),
  setVariable: vi.fn<(variable: string) => void>(),
  setVisible: vi.fn<(visible: boolean) => void>(),
  destroy: vi.fn<() => void>(),
}));

vi.mock('./HarnessSession', () => ({
  HarnessSession: class {
    start = () =>
      new Promise((resolve, reject) => {
        session.starts.push({ resolve, reject });
      });
    load = session.load;
    requestHour = session.requestHour;
    setVariable = session.setVariable;
    setVisible = session.setVisible;
    togglePlay = vi.fn();
    destroy = session.destroy;
  },
}));

const summary: HarnessSummary = {
  step: 0.5,
  nodes: 165,
  unknownNodes: 1,
  partial: false,
  hours: 49,
};

afterEach(() => {
  window.history.replaceState(null, '', '/');
});

beforeEach(() => {
  vi.clearAllMocks();
  session.starts = [];
  session.load.mockResolvedValue(summary);
});

test('shows a loading status with the controls disabled until the heatmap is ready', async () => {
  render(<HeatmapHarness />);
  // The message sits beside the progress bar, inside the status box.
  expect(screen.getByText(/^Loading the map/).parentElement).toHaveAttribute('role', 'status');
  expect(screen.getByRole('slider', { name: 'Forecast hour' })).toBeDisabled();
  expect(screen.getByRole('button', { name: 'Play' })).toBeDisabled();
  expect(screen.getByRole('checkbox', { name: 'Show heatmap' })).toBeDisabled();
  expect(screen.getByText('The readout appears once the heatmap loads.')).toBeVisible();

  session.start?.({});
  expect(await screen.findByText('0.5° lattice · 165 nodes · 1 Unknown')).toBeVisible();
  expect(session.load).toHaveBeenCalledWith(expect.stringContaining('reference'));
  expect(screen.queryByText(/^Loading the map/)).not.toBeInTheDocument();
  expect(screen.getByRole('slider', { name: 'Forecast hour' })).toBeEnabled();
  expect(window.__heatmapHarness?.load).toBeTypeOf('function');
});

test('says when the heatmap is partial', async () => {
  session.load.mockResolvedValue({ ...summary, step: 2, partial: true });
  render(<HeatmapHarness />);
  session.start?.({});
  expect(await screen.findByText('2° lattice · 165 nodes · 1 Unknown · partial')).toBeVisible();
});

test('shows the error with a retry when the fixture cannot load', async () => {
  session.load.mockRejectedValue(new Error('fixture /missing.json is not JSON (text/html)'));
  render(<HeatmapHarness />);
  session.start?.({});
  expect(await screen.findByRole('alert')).toHaveTextContent(
    'Heatmap unavailable. Could not show it: fixture /missing.json is not JSON (text/html)',
  );
  expect(screen.getByRole('button', { name: 'Retry' })).toBeEnabled();
  expect(screen.getByRole('slider', { name: 'Forecast hour' })).toBeDisabled();
});

test('a basemap that fails says so in its own words, and the alert is the only message', async () => {
  const style = 'https://tiles.openfreemap.org/styles/positron';
  render(<HeatmapHarness />);
  await act(async () => {
    session.starts[0]?.reject(
      new BasemapError({ message: 'AJAXError', status: 500, url: style }, style),
    );
  });
  expect(screen.getByRole('alert')).toHaveTextContent(
    /^Basemap unavailable\. The basemap did not load \(HTTP 500 from tiles\.openfreemap\.org\)\. Check the connection, then retry\.Retry$/,
  );
  expect(screen.getByRole('button', { name: 'Retry' })).toBeEnabled();
  expect(screen.queryByText(/The readout appears/)).not.toBeInTheDocument();
  expect(screen.queryByText('No heatmap yet')).not.toBeInTheDocument();
});

test('an unknown fixture name fails at once, without starting the map or offering Retry', async () => {
  window.history.replaceState(null, '', '/__dev/heatmap/?fixture=nope');
  vi.resetModules(); // the page reads its query once, on import
  const { HeatmapHarness: Page } = await import('./HeatmapHarness');
  render(<Page />);
  expect(screen.getByRole('alert')).toHaveTextContent(
    'Unknown fixture. There is no fixture named “nope”. Choose one from the list.',
  );
  expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument();
  expect(session.starts).toHaveLength(0);
  const select = screen.getByRole('combobox', { name: 'Fixture' });
  expect(select).toHaveDisplayValue('Choose a fixture');
  expect(screen.getByRole('option', { name: 'Choose a fixture' })).toBeDisabled();
});

test('ignores the start that StrictMode aborts and shows the one that stays', async () => {
  render(
    <StrictMode>
      <HeatmapHarness />
    </StrictMode>,
  );
  expect(session.starts).toHaveLength(2);
  expect(session.destroy).toHaveBeenCalledOnce();
  await act(async () => {
    session.starts[0]?.reject(new DOMException('map start aborted', 'AbortError'));
  });
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  session.starts[1]?.resolve({});
  expect(await screen.findByText(/^0\.5° lattice/)).toBeVisible();
  expect(screen.queryByRole('alert')).not.toBeInTheDocument();
});

test('forwards the controls to the session', async () => {
  const user = userEvent.setup();
  render(<HeatmapHarness />);
  session.start?.({});
  const slider = await screen.findByRole('slider', { name: 'Forecast hour' });
  await vi.waitFor(() => expect(slider).toBeEnabled());

  fireEvent.input(slider, { target: { value: '2' } }); // jsdom does not step a range on keys
  expect(session.requestHour).toHaveBeenLastCalledWith(2);
  await user.selectOptions(screen.getByRole('combobox', { name: 'Variable' }), 'Snow');
  expect(session.setVariable).toHaveBeenCalledWith('snow');
  await user.click(screen.getByRole('checkbox', { name: 'Show heatmap' }));
  expect(session.setVisible).toHaveBeenCalledWith(false);
});
