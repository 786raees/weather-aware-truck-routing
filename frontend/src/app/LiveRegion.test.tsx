import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, test } from 'vitest';
import { useAnnounce } from './announce';
import { LiveRegion } from './LiveRegion';

function Announcer({ message, assertive }: { message: string; assertive?: boolean }) {
  const announce = useAnnounce();
  return (
    <button type="button" onClick={() => announce(message, { assertive })}>
      Announce
    </button>
  );
}

test('polite messages go to the status region', async () => {
  render(
    <LiveRegion>
      <Announcer message="3 routes found. Route B recommended." />
    </LiveRegion>,
  );
  const status = screen.getByRole('status');
  expect(status).toHaveAttribute('aria-live', 'polite');
  expect(status).toBeEmptyDOMElement();

  await userEvent.click(screen.getByRole('button'));
  expect(status).toHaveTextContent('3 routes found. Route B recommended.');
  expect(screen.getByRole('alert')).toBeEmptyDOMElement();
});

test('assertive messages go to the alert region', async () => {
  render(
    <LiveRegion>
      <Announcer message="Every route has No Travel stretches." assertive />
    </LiveRegion>,
  );
  await userEvent.click(screen.getByRole('button'));
  const alert = screen.getByRole('alert');
  expect(alert).toHaveAttribute('aria-live', 'assertive');
  expect(alert).toHaveTextContent('Every route has No Travel stretches.');
  expect(screen.getByRole('status')).toBeEmptyDOMElement();
});

test('a repeated message changes the region text so it is read again', async () => {
  render(
    <LiveRegion>
      <Announcer message="Basemap unavailable." />
    </LiveRegion>,
  );
  const status = screen.getByRole('status');
  await userEvent.click(screen.getByRole('button'));
  const first = status.textContent;
  await userEvent.click(screen.getByRole('button'));
  const second = status.textContent;
  await userEvent.click(screen.getByRole('button'));
  expect(second).not.toBe(first);
  expect(second?.trim()).toBe('Basemap unavailable.');
  expect(status.textContent).not.toBe(second);
});

test('announcing outside a LiveRegion is a harmless no-op', async () => {
  render(<Announcer message="nobody hears this" />);
  await userEvent.click(screen.getByRole('button'));
  expect(screen.queryByRole('status')).not.toBeInTheDocument();
});
