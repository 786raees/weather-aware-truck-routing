import { CalendarDate, resetLocalTimeZone, setLocalTimeZone, Time } from '@internationalized/date';
import { QueryClientProvider } from '@tanstack/react-query';
import { act, configure, render, screen, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { http, HttpResponse } from 'msw';
import { afterEach, beforeAll, beforeEach, describe, expect, test, vi } from 'vitest';
import { AnnounceContext } from '../app/announce';
import { LiveRegion } from '../app/LiveRegion';
import { placesHandler, PLACES_URL } from '../test/places';
import denver from '../test/fixtures/api/places/denver.json';
import { testQueryClient } from '../test/query';
import { server } from '../test/server';
import { formChunk } from './formChunk';
import { initialTripForm, useTripForm } from './store';
import { TripPanel } from './TripPanel';
import type { Trip } from './validate';

// Typing through React Aria in jsdom is slow on a busy machine: allow for it.
vi.setConfig({ testTimeout: 30_000 });
configure({ asyncUtilTimeout: 5_000 });

// The injected clock: 2026-12-08 07:52 in Chicago, the browser's zone. Only Date is faked;
// timers stay real, so the 250 ms debounce runs and findBy* waits for it.
const NOW = Date.parse('2026-12-08T07:52:00-06:00');

// The lazy form's module graph is transformed once, here, not inside the first test's wait.
beforeAll(() => formChunk.load(), 60_000);

let seen: string[];
beforeEach(() => {
  vi.useFakeTimers({ toFake: ['Date'], now: NOW });
  setLocalTimeZone('America/Chicago');
  useTripForm.setState(initialTripForm(NOW));
  seen = [];
  server.use(placesHandler(seen));
});
afterEach(() => {
  vi.useRealTimers();
  resetLocalTimeZone();
});

/** Renders the panel and waits for its lazy form. */
async function setup() {
  const onSubmit = vi.fn<(trip: Trip) => void>();
  const user = userEvent.setup();
  render(
    <QueryClientProvider client={testQueryClient()}>
      <LiveRegion>
        <TripPanel onSubmit={onSubmit} />
      </LiveRegion>
    </QueryClientProvider>,
  );
  await screen.findByRole('form', { name: 'Trip' });
  return { user, onSubmit };
}

const origin = () => screen.getByRole('combobox', { name: 'Origin' });
const destination = () => screen.getByRole('combobox', { name: 'Destination' });
const load = () => screen.getByRole('textbox', { name: 'Load weight (cargo)' });
// An open suggestion list aria-hides the rest of the page (React Aria): look past it.
const submit = () => screen.getByRole('button', { name: 'Find routes', hidden: true });
const reason = () => {
  const id = submit().getAttribute('aria-describedby');
  return id ? document.getElementById(id)?.textContent : null;
};
const status = () => screen.getByRole('status', { hidden: true });
const form = () => within(screen.getByRole('form', { name: 'Trip', hidden: true }));
// "8:00 AM CST": the time segments (Intl adds bidi isolates and a narrow space) and the zone.
const timeText = () => {
  const time = screen.getByRole('group', { name: 'Time', hidden: true }).textContent ?? '';
  const zone = form().getByText(/^[A-Z]{3}$/).textContent;
  return `${time.replace(/[\u2066-\u2069]/g, '').replace(/\u202f/g, ' ')} ${zone}`;
};
// The departure's helper: the day (kept whole on its line), then the zone.
const zoneHelper = () => form().getByText(/time zone/).textContent;
const describedBy = (element: HTMLElement) =>
  (element.getAttribute('aria-describedby') ?? '')
    .split(' ')
    .map((id) => document.getElementById(id)?.textContent ?? '')
    .join(' | ');

/** Types `text` into a place field and picks the suggestion named `option` by keyboard. */
async function pick(
  user: ReturnType<typeof userEvent.setup>,
  field: HTMLElement,
  text: string,
  option: string,
) {
  await user.clear(field);
  await user.keyboard(text);
  const target = await screen.findByRole('option', { name: option });
  const index = screen.getAllByRole('option').indexOf(target);
  for (let i = 0; i <= index; i += 1) {
    await user.keyboard('{ArrowDown}');
  }
  await user.keyboard('{Enter}');
}

describe('place comboboxes', () => {
  test('AC 2: arrows move the highlight, Enter resolves, Esc closes', async () => {
    const { user } = await setup();
    const input = origin();
    expect(input).toHaveAttribute('aria-expanded', 'false');

    await user.type(input, 'dall');
    const dallas = await screen.findByRole('option', { name: 'Dallas, TX' });
    expect(input).toHaveAttribute('aria-expanded', 'true');
    expect(input).not.toHaveAttribute('aria-activedescendant');

    await user.keyboard('{ArrowDown}');
    expect(input).toHaveAttribute('aria-activedescendant', dallas.id);
    const options = screen.getAllByRole('option');
    await user.keyboard('{ArrowDown}');
    expect(input).toHaveAttribute('aria-activedescendant', options[1]?.id);
    await user.keyboard('{ArrowUp}');
    expect(input).toHaveAttribute('aria-activedescendant', dallas.id);

    await user.keyboard('{Enter}');
    expect(input).toHaveValue('Dallas, TX');
    expect(input).toHaveAttribute('aria-expanded', 'false');
    expect(useTripForm.getState().origin.place?.timezone).toBe('America/Chicago');

    await user.type(destination(), 'denver');
    await screen.findByRole('listbox');
    expect(destination()).toHaveAttribute('aria-expanded', 'true');
    await user.keyboard('{ArrowDown}{ArrowDown}'); // a highlight before Esc
    await user.keyboard('{Escape}');
    expect(destination()).toHaveAttribute('aria-expanded', 'false');
    expect(destination()).toHaveValue('denver'); // closing keeps the typed text
    // ↓ reopens it on the first option, so Enter at once picks it (APG combobox pattern).
    await user.keyboard('{ArrowDown}');
    expect(destination()).toHaveAttribute('aria-expanded', 'true');
    const first = (await screen.findAllByRole('option'))[0];
    expect(destination()).toHaveAttribute('aria-activedescendant', first?.id);
  });

  test('suggestions show the name with the region as secondary text', async () => {
    const { user } = await setup();
    await user.type(origin(), 'dall');
    const dallas = await screen.findByRole('option', { name: 'Dallas, TX' });
    expect(within(dallas).getByText('TX')).toBeInTheDocument();
  });

  test('a first search keeps the list shut with "Searching…" under the field', async () => {
    let released = false;
    const pending: (() => void)[] = [];
    const release = () => {
      released = true;
      pending.forEach((resolve) => resolve());
    };
    server.use(
      http.get(PLACES_URL, async () => {
        if (!released) await new Promise<void>((resolve) => pending.push(resolve));
        return HttpResponse.json({ results: [] });
      }),
    );
    const { user } = await setup();
    await user.click(origin());
    await user.paste('zzzz'); // no earlier list: it stays shut while the search runs
    expect(await form().findByText('Searching…')).toBeInTheDocument();
    expect(origin()).toHaveAttribute('aria-expanded', 'false');
    await act(async () => release());
    // The answer opens it, so "nothing found" is said in the list.
    expect(await screen.findByText('No US places match.')).toBeInTheDocument();
    expect(origin()).toHaveAttribute('aria-expanded', 'true');
    expect(form().queryByText('Searching…')).not.toBeInTheDocument();
  });

  test('an open list stays open, saying "Searching…", while a search runs', async () => {
    const pending: (() => void)[] = [];
    server.use(
      http.get(PLACES_URL, async ({ request }) => {
        // "zzzz" answers at once; the longer text waits until released.
        if (new URL(request.url).searchParams.get('q') !== 'zzzz')
          await new Promise<void>((resolve) => pending.push(resolve));
        return HttpResponse.json({ results: [] });
      }),
    );
    const { user } = await setup();
    await user.type(origin(), 'zzzz');
    expect(await screen.findByText('No US places match.')).toBeInTheDocument();
    await user.keyboard('q');
    expect(await screen.findByRole('listbox')).toHaveTextContent('Searching…');
    expect(origin()).toHaveAttribute('aria-expanded', 'true');
    await vi.waitFor(() => expect(pending).toHaveLength(1)); // the debounced search is sent
    await act(async () => pending.forEach((resolve) => resolve()));
    expect(await screen.findByText('No US places match.')).toBeInTheDocument();
  });

  test('replacing the text drops the old suggestions: none shows or resolves', async () => {
    const pending: (() => void)[] = [];
    const austin = {
      ...denver.results[0],
      id: 'austin',
      label: 'Austin, TX, USA',
      name: 'Austin',
      region: 'TX',
      timezone: 'America/Chicago',
    };
    server.use(
      http.get(PLACES_URL, async ({ request }) => {
        if (new URL(request.url).searchParams.get('q') !== 'austin')
          return HttpResponse.json(denver);
        await new Promise<void>((resolve) => pending.push(resolve)); // answers late
        return HttpResponse.json({ results: [austin] });
      }),
    );
    const { user } = await setup();
    await user.type(origin(), 'denver');
    expect(await screen.findAllByRole('option', { name: /Denver/ })).not.toHaveLength(0);
    // Select all and type over it, as people change a place: no short text in between.
    (origin() as HTMLInputElement).setSelectionRange(0, 'denver'.length);
    await user.paste('austin');
    expect(screen.queryAllByRole('option', { name: /Denver/ })).toHaveLength(0);
    await vi.waitFor(() => expect(pending).toHaveLength(1)); // the austin search is out
    expect(screen.queryAllByRole('option', { name: /Denver/ })).toHaveLength(0);
    expect(await screen.findByText('Searching…')).toBeInTheDocument();
    await user.keyboard('{ArrowDown}{Enter}');
    expect(useTripForm.getState().origin.place).toBeNull();
    await act(async () => pending.forEach((resolve) => resolve()));
    expect(await screen.findByRole('option', { name: /Austin/ })).toBeInTheDocument();
    expect(screen.queryAllByRole('option', { name: /Denver/ })).toHaveLength(0);
  });

  test('too few letters: a hint under the field, and no list', async () => {
    const { user } = await setup();
    await user.type(origin(), 'sp');
    expect(form().getByText('Type 3 or more letters.')).toBeInTheDocument();
    expect(describedBy(origin())).toBe('Type 3 or more letters.');
    expect(origin()).toHaveAttribute('aria-expanded', 'false');
    await user.clear(origin());
    expect(form().queryByText('Type 3 or more letters.')).not.toBeInTheDocument();
  });

  test('AC 3: editing one character after choosing un-resolves the field', async () => {
    const { user } = await setup();
    await user.click(screen.getByRole('button', { name: /Try Dallas, TX/ }));
    expect(reason()).toBeNull();

    await user.type(origin(), '{Backspace}');
    expect(origin()).toHaveValue('Dallas, T');
    expect(useTripForm.getState().origin.place).toBeNull();
    expect(submit()).toHaveAttribute('aria-disabled', 'true');
    expect(reason()).toBe('Choose an origin from the list.');

    await pick(user, origin(), 'dall', 'Dallas, TX');
    expect(reason()).toBeNull();
    await user.type(destination(), 'x');
    expect(reason()).toBe('Choose a destination from the list.');
  });

  test('AC 4: places 0.4 mi apart are the same place', async () => {
    const dallas = {
      id: 'a',
      label: 'Dallas, TX, USA',
      name: 'Dallas',
      region: 'TX',
      lat: 32.7763,
      lon: -96.7969,
      timezone: 'America/Chicago',
    };
    const near = {
      ...dallas,
      id: 'b',
      label: 'Reunion Tower, Dallas, TX, USA',
      name: 'Reunion Tower',
      lat: 32.7763 + 0.4 / 69.09,
    };
    server.use(
      http.get(PLACES_URL, ({ request }) =>
        HttpResponse.json({
          results: new URL(request.url).searchParams.get('q') === 'reunion' ? [near] : [dallas],
        }),
      ),
    );
    const { user } = await setup();
    await pick(user, origin(), 'dall', 'Dallas, TX');
    await pick(user, destination(), 'reunion', 'Reunion Tower, Dallas, TX');

    const message = 'Origin and destination are the same place.';
    expect(describedBy(destination())).toContain(message);
    expect(destination()).toHaveAttribute('aria-invalid', 'true');
    expect(status()).toHaveTextContent(message);
    expect(reason()).toBe(message);
  });

  test('AC 5: a 503 shows the inline message with a retry, and keeps the text', async () => {
    let down = true;
    server.use(
      http.get(PLACES_URL, () =>
        down
          ? HttpResponse.json(
              {
                error: {
                  code: 'upstream_unavailable',
                  message: 'Place search is unavailable. Try again.',
                },
              },
              { status: 503 },
            )
          : HttpResponse.json({ results: [] }),
      ),
    );
    const { user } = await setup();
    await user.type(origin(), 'dall');
    const message = 'Place search is unavailable. Try again.';
    expect(await form().findByText(message)).toBeInTheDocument();
    expect(describedBy(origin())).toContain(message);
    expect(status()).toHaveTextContent(message);
    expect(origin()).toHaveValue('dall');

    down = false;
    server.use(placesHandler(seen));
    await user.click(screen.getByRole('button', { name: 'Retry' }));
    expect(origin()).toHaveFocus();
    expect(await screen.findByRole('option', { name: 'Dallas, TX' })).toBeInTheDocument();
    expect(form().queryByText(message)).not.toBeInTheDocument();
    expect(origin()).toHaveValue('dall');
    // Choosing after the retry closes the list for good.
    await user.keyboard('{ArrowDown}{Enter}');
    expect(origin()).toHaveValue('Dallas, TX');
    expect(origin()).toHaveAttribute('aria-expanded', 'false');
  });

  test('a retry that finds nothing opens the list on "No US places match."', async () => {
    let down = true;
    server.use(
      http.get(PLACES_URL, () =>
        down
          ? HttpResponse.json(
              { error: { code: 'upstream_unavailable', message: 'x' } },
              { status: 503 },
            )
          : HttpResponse.json({ results: [] }),
      ),
    );
    const { user } = await setup();
    await user.type(origin(), 'zzzz');
    expect(await form().findByText('Place search is unavailable. Try again.')).toBeInTheDocument();
    down = false;
    await user.click(screen.getByRole('button', { name: 'Retry' }));
    expect(await screen.findByText('No US places match.')).toBeInTheDocument();
    expect(origin()).toHaveAttribute('aria-expanded', 'true');
    expect(form().queryByText('Place search is unavailable. Try again.')).not.toBeInTheDocument();
  });

  test('a retry that fails again keeps the message and does not open the list later', async () => {
    let calls = 0;
    server.use(
      http.get(PLACES_URL, () => {
        calls += 1;
        return calls < 3
          ? HttpResponse.json(
              { error: { code: 'upstream_unavailable', message: 'x' } },
              { status: 503 },
            )
          : HttpResponse.json({ results: [] });
      }),
    );
    const { user } = await setup();
    await user.type(origin(), 'zzzz');
    const message = 'Place search is unavailable. Try again.';
    expect(await form().findByText(message)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Retry' }));
    await act(() => new Promise((resolve) => setTimeout(resolve, 200)));
    expect(form().getByText(message)).toBeInTheDocument();
    expect(origin()).toHaveAttribute('aria-expanded', 'false');
    await user.keyboard('{Escape}');
    await user.type(origin(), 'z'); // a fresh search succeeds: the list opens as typed, once
    expect(await screen.findByText('No US places match.')).toBeInTheDocument();
  });

  test('swap exchanges origin and destination', async () => {
    const { user } = await setup();
    await user.click(screen.getByRole('button', { name: /Try Dallas, TX/ }));
    await user.click(screen.getByRole('button', { name: 'Swap origin and destination' }));
    expect(origin()).toHaveValue('Denver, CO');
    expect(destination()).toHaveValue('Dallas, TX');
    expect(useTripForm.getState().origin.place?.timezone).toBe('America/Denver');
  });

  test('a chosen place is never searched again', async () => {
    const { user } = await setup();
    await pick(user, origin(), 'dall', 'Dallas, TX');
    await act(() => new Promise((resolve) => setTimeout(resolve, 400))); // past the debounce
    expect(seen).toEqual(['dall']);
  });
});

describe('departure', () => {
  test('AC 6: 07:52 CST defaults to 08:00 CST; "Now" resets to it', async () => {
    const { user } = await setup();
    expect(timeText()).toBe('08:00 AM CST');
    expect(screen.getByRole('group', { name: 'Departure date' })).toHaveTextContent('12/08/2026');
    expect(zoneHelper()).toBe('Today · Central Time, your time zone until you choose an origin.');

    act(() => useTripForm.getState().setTime(new Time(13, 45)));
    expect(timeText()).toBe('01:45 PM CST');
    vi.setSystemTime(Date.parse('2026-12-08T09:20:00-06:00'));
    await user.click(screen.getByRole('button', { name: 'Now' }));
    expect(timeText()).toBe('09:30 AM CST');
  });

  test('AC 7: Denver sends -07:00; switching to Chicago keeps 08:00 and notes the zone', async () => {
    const { user, onSubmit } = await setup();
    await pick(user, origin(), 'denver', 'Denver, CO');
    await pick(user, destination(), 'dall', 'Dallas, TX');
    await user.type(load(), '42000');
    expect(timeText()).toBe('07:00 AM MST'); // the default: 06:52 in Denver, rounded up
    act(() => useTripForm.getState().setTime(new Time(8, 0)));

    expect(timeText()).toBe('08:00 AM MST');
    expect(zoneHelper()).toBe("Today · Mountain Time, the origin's time zone.");
    await user.click(submit());
    expect(onSubmit).toHaveBeenLastCalledWith(
      expect.objectContaining({
        departure: '2026-12-08T08:00:00-07:00',
        timezone: 'America/Denver',
      }),
    );

    await pick(user, origin(), 'chicago', 'Chicago, IL');
    expect(timeText()).toBe('08:00 AM CST');
    const note = 'Time zone changed to Central Time. Departure kept at 8:00 AM.';
    expect(form().getByText(note)).toBeInTheDocument();
    expect(status()).toHaveTextContent(note);
    await user.click(submit());
    expect(onSubmit).toHaveBeenLastCalledWith(
      expect.objectContaining({
        departure: '2026-12-08T08:00:00-06:00',
        timezone: 'America/Chicago',
      }),
    );
  });

  test('an untouched default follows the zone; un-resolving keeps it, emptying drops it', async () => {
    setLocalTimeZone('America/Los_Angeles');
    useTripForm.setState(initialTripForm(NOW));
    const { user } = await setup();
    expect(timeText()).toBe('06:00 AM PST'); // 05:52 in Los Angeles, rounded up
    await pick(user, origin(), 'dall', 'Dallas, TX');
    expect(timeText()).toBe('08:00 AM CST'); // the next quarter hour in the origin's zone
    expect(form().queryByText(/^Time zone changed/)).not.toBeInTheDocument();

    await user.type(origin(), '{Backspace}'); // un-resolved: still the origin's zone
    expect(timeText()).toBe('08:00 AM CST');
    expect(form().getByText(/^Central Time, the origin's time zone/)).toBeInTheDocument();
    await user.clear(origin()); // emptied: back to the browser's zone
    expect(timeText()).toBe('06:00 AM PST');
    expect(form().queryByText(/^Time zone changed/)).not.toBeInTheDocument();
  });

  test('a departure the user set keeps its wall clock across a zone change, with a note', async () => {
    const { user } = await setup();
    await user.click(screen.getByRole('button', { name: /Try Dallas, TX/ }));
    act(() => useTripForm.getState().setTime(new Time(9, 0)));
    await user.click(screen.getByRole('button', { name: 'Swap origin and destination' }));
    expect(timeText()).toBe('09:00 AM MST');
    const note = 'Time zone changed to Mountain Time. Departure kept at 9:00 AM.';
    expect(form().getByText(note)).toBeInTheDocument();
    expect(status()).toHaveTextContent(note);

    act(() => useTripForm.getState().setTime(new Time(9, 15))); // any edit clears the note
    expect(form().queryByText(/^Time zone changed/)).not.toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Swap origin and destination' }));
    expect(form().getByText(/^Time zone changed to Central Time/)).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Now' })); // back to the default
    expect(timeText()).toBe('08:00 AM CST');
    expect(form().queryByText(/^Time zone changed/)).not.toBeInTheDocument();
  });

  test('an untouched default rolls forward: 31 idle minutes later it is still valid', async () => {
    vi.useFakeTimers({ toFake: ['Date', 'setInterval', 'clearInterval'], now: NOW });
    await setup();
    expect(timeText()).toBe('08:00 AM CST');
    act(() => vi.advanceTimersByTime(31 * 60_000)); // 08:23
    expect(timeText()).toBe('08:30 AM CST');
    expect(form().queryByText(/^Departure must be between/)).not.toBeInTheDocument();
    expect(useTripForm.getState().departureTouched).toBe(false);
  });

  test.each([
    ['49 h ahead', new CalendarDate(2026, 12, 10), new Time(8, 52)],
    ['20 min in the past', new CalendarDate(2026, 12, 8), new Time(7, 32)],
  ])('AC 8: %s shows the allowed window inline', async (_, date, time) => {
    const { user } = await setup();
    await user.click(screen.getByRole('button', { name: /Try Dallas, TX/ }));
    act(() => {
      useTripForm.getState().setDate(date);
      useTripForm.getState().setTime(time);
    });
    const message =
      'Departure must be between Dec 8, 7:45 AM and Dec 10, 7:45 AM CST (up to 48 h ahead).';
    expect(form().getByText(message)).toBeInTheDocument();
    expect(describedBy(screen.getByRole('group', { name: 'Time' }))).toContain(message);
    expect(describedBy(screen.getByRole('group', { name: 'Departure date' }))).toContain(message);
    expect(status()).toHaveTextContent(message);
    expect(reason()).toBe('Fix the departure date and time.');
  });

  test('AC 8: typing an hour in the past by keyboard shows the window', async () => {
    const { user } = await setup();
    const hour = screen.getByRole('spinbutton', { name: /hour/i });
    await user.click(hour);
    await user.keyboard('{ArrowDown}'); // 08:00 → 07:00, 52 min ago
    expect(timeText()).toBe('07:00 AM CST');
    expect(form().getByText(/^Departure must be between/)).toBeInTheDocument();
  });

  test('the window error is announced once, not again as the clock moves its times', async () => {
    vi.useFakeTimers({ toFake: ['Date', 'setInterval', 'clearInterval'], now: NOW });
    const spoken: string[] = [];
    render(
      <QueryClientProvider client={testQueryClient()}>
        <AnnounceContext value={(message) => spoken.push(message)}>
          <TripPanel />
        </AnnounceContext>
      </QueryClientProvider>,
    );
    await screen.findByRole('form', { name: 'Trip' });
    act(() => useTripForm.getState().setTime(new Time(7, 0))); // 52 min ago
    const windowSpoken = () => spoken.filter((m) => m.startsWith('Departure must be between'));
    expect(windowSpoken()).toEqual([
      'Departure must be between Dec 8, 7:45 AM and Dec 10, 7:45 AM CST (up to 48 h ahead).',
    ]);
    act(() => vi.advanceTimersByTime(20 * 60_000)); // the named times move to 8:00 AM
    expect(form().getByText(/^Departure must be between Dec 8, 8:00 AM/)).toBeInTheDocument();
    expect(windowSpoken()).toHaveLength(1);
  });

  test('AC 9: a time in the spring-forward gap is an error; fall-back takes the first 01:30', async () => {
    vi.setSystemTime(Date.parse('2027-03-13T12:00:00-06:00'));
    useTripForm.setState(initialTripForm(Date.now()));
    const { user, onSubmit } = await setup();
    await user.click(screen.getByRole('button', { name: /Try Dallas, TX/ }));
    act(() => {
      useTripForm.getState().setDate(new CalendarDate(2027, 3, 14));
      useTripForm.getState().setTime(new Time(2, 30));
    });
    expect(
      form().getByText('This time does not exist in Central Time on that date.'),
    ).toBeInTheDocument();

    vi.setSystemTime(Date.parse('2026-10-31T12:00:00-05:00'));
    act(() => {
      useTripForm.getState().setDate(new CalendarDate(2026, 11, 1));
      useTripForm.getState().setTime(new Time(1, 30));
    });
    await user.click(submit());
    expect(onSubmit).toHaveBeenLastCalledWith(
      expect.objectContaining({ departure: '2026-11-01T01:30:00-05:00' }),
    );
  });
});

describe('load weight', () => {
  test.each(['42,000', '42000'])('AC 10: "%s" submits 42000', async (text) => {
    const { user, onSubmit } = await setup();
    await user.click(screen.getByRole('button', { name: /Try Dallas, TX/ }));
    await user.clear(load());
    await user.type(load(), `${text}{Enter}`);
    expect(onSubmit).toHaveBeenCalledWith(expect.objectContaining({ loadLb: 42000 }));
  });

  test.each(['80001', '-1', '4.5'])(
    'AC 10: "%s" is a field error, linked and announced',
    async (text) => {
      const { user } = await setup();
      await user.click(load());
      await user.type(load(), text);
      await user.tab();
      const message = 'Enter whole pounds from 0 to 80,000 lb.';
      expect(describedBy(load())).toContain(message);
      expect(load()).toHaveAttribute('aria-invalid', 'true');
      expect(status()).toHaveTextContent(message);
    },
  );

  test('AC 10: "" is a field error once a submit is tried, not on tabbing past', async () => {
    const { user } = await setup();
    await user.click(load());
    await user.tab();
    expect(load()).not.toHaveAttribute('aria-invalid');
    await user.click(load());
    await user.keyboard('{Enter}'); // a blocked submit
    const message = 'Enter whole pounds from 0 to 80,000 lb.';
    expect(describedBy(load())).toContain(message);
    expect(load()).toHaveAttribute('aria-invalid', 'true');
    expect(status()).toHaveTextContent(message);
  });

  test('the field shows the helper, a numeric keyboard and formats on leaving', async () => {
    const { user } = await setup();
    expect(describedBy(load())).toContain('Cargo only, not gross vehicle weight.');
    expect(load()).toHaveAttribute('inputmode', 'numeric');
    await user.type(load(), '42000');
    await user.tab();
    expect(load()).toHaveValue('42,000');
    expect(load()).not.toHaveAttribute('aria-invalid');
  });
});

test('AC 11: the interval is a radio group, 25 by default, moved by arrow keys', async () => {
  const { user } = await setup();
  const group = screen.getByRole('radiogroup', { name: 'Checkpoint every' });
  const radio = (mi: number) => within(group).getByRole('radio', { name: `${mi} mi` });
  expect(radio(25)).toBeChecked();
  await user.click(radio(25));
  await user.keyboard('{ArrowRight}');
  expect(radio(50)).toBeChecked();
  expect(radio(50)).toHaveFocus();
  await user.keyboard('{ArrowLeft}{ArrowLeft}');
  expect(radio(10)).toBeChecked();
  expect(useTripForm.getState().intervalMi).toBe(10);
});

describe('example trip and submit', () => {
  test.each([
    ['America/Los_Angeles', '06:00 AM PST'],
    ['Pacific/Honolulu', '04:00 AM HST'],
  ])('AC 12: in %s the example gives a valid trip from the origin', async (zone, local) => {
    setLocalTimeZone(zone);
    useTripForm.setState(initialTripForm(NOW));
    const { user, onSubmit } = await setup();
    expect(timeText()).toBe(local);
    await user.click(screen.getByRole('button', { name: /Try Dallas, TX/ }));
    expect(timeText()).toBe('08:00 AM CST');
    expect(form().queryByText(/^Time zone changed/)).not.toBeInTheDocument();
    expect(reason()).toBeNull();
    await user.click(submit());
    expect(onSubmit).toHaveBeenCalledWith(
      expect.objectContaining({ departure: '2026-12-08T08:00:00-06:00' }),
    );
  });

  test('AC 12: the chip fills both places, keeps the departure and sets 42,000 lb', async () => {
    const { user, onSubmit } = await setup();
    await user.click(screen.getByRole('button', { name: /Try Dallas, TX/ }));
    expect(origin()).toHaveValue('Dallas, TX');
    expect(destination()).toHaveValue('Denver, CO');
    expect(load()).toHaveValue('42,000');
    expect(timeText()).toBe('08:00 AM CST');
    expect(submit()).not.toHaveAttribute('aria-disabled');
    expect(status()).toHaveTextContent('Example trip filled: Dallas, TX to Denver, CO, 42,000 lb.');

    await user.click(submit());
    expect(onSubmit).toHaveBeenCalledWith({
      origin: expect.objectContaining({ label: 'Dallas, TX, USA' }),
      destination: expect.objectContaining({ label: 'Denver, CO, USA' }),
      departure: '2026-12-08T08:00:00-06:00',
      timezone: 'America/Chicago',
      loadLb: 42000,
      intervalMi: 25,
    });
    expect(seen).toEqual([]); // filled without a search
  });

  test('Enter in a field submits a valid form once; an invalid one announces why', async () => {
    const { user, onSubmit } = await setup();
    await user.type(load(), '{Enter}');
    expect(onSubmit).not.toHaveBeenCalled();
    expect(screen.getByRole('alert', { hidden: true })).toHaveTextContent(
      'Choose an origin from the list',
    );
    expect(status()).toHaveTextContent('Enter whole pounds from 0 to 80,000 lb.');

    await user.click(screen.getByRole('button', { name: /Try Dallas, TX/ }));
    await user.click(origin());
    await user.keyboard('{Enter}');
    expect(onSubmit).toHaveBeenCalledTimes(1);
  });

  test('S2: a blocked submit marks every unfinished field and focuses the first', async () => {
    const { user } = await setup();
    expect(origin()).not.toHaveAttribute('aria-invalid'); // nothing is red before a submit
    await user.click(submit());
    expect(origin()).toHaveAttribute('aria-invalid', 'true');
    expect(describedBy(origin())).toContain('Choose an origin from the list.');
    expect(destination()).toHaveAttribute('aria-invalid', 'true');
    expect(describedBy(destination())).toContain('Choose a destination from the list.');
    expect(load()).toHaveAttribute('aria-invalid', 'true');
    expect(origin()).toHaveFocus();

    await pick(user, origin(), 'dall', 'Dallas, TX');
    expect(origin()).not.toHaveAttribute('aria-invalid');
    await user.click(submit());
    expect(destination()).toHaveFocus();
  });

  test('S2: a blocked submit with only the departure wrong focuses the part at fault', async () => {
    const { user } = await setup();
    await user.click(screen.getByRole('button', { name: /Try Dallas, TX/ }));
    act(() => useTripForm.getState().setTime(null)); // the time is cleared
    await user.click(submit());
    expect(screen.getByRole('spinbutton', { name: /hour/i })).toHaveFocus();
    expect(screen.getByRole('spinbutton', { name: /month/i })).not.toHaveAttribute('aria-invalid');

    act(() => useTripForm.getState().setTime(new Time(8, 0)));
    act(() => useTripForm.getState().setDate(null)); // now the date is
    await user.click(submit());
    expect(screen.getByRole('spinbutton', { name: /month/i })).toHaveFocus();
  });

  test('S2: the disabled reason follows field order', async () => {
    const { user } = await setup();
    expect(submit()).toHaveAttribute('aria-disabled', 'true');
    expect(reason()).toBe('Choose an origin from the list.');
    await user.click(screen.getByRole('button', { name: /Try Dallas, TX/ }));
    await user.clear(load());
    expect(reason()).toBe('Enter the load weight.');
    await user.type(load(), '4.5');
    expect(reason()).toBe('Fix the load weight.');
  });
});
