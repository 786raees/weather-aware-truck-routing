import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { expect, test, vi } from 'vitest';
import { Attributions } from './Attributions';
import { EmptyState } from './EmptyState';
import { TimelineBar } from './TimelineBar';

test('the empty state states the value and offers the example trip', async () => {
  const onTryExample = vi.fn();
  render(<EmptyState onTryExample={onTryExample} />);
  expect(screen.getByRole('heading', { level: 2 })).toHaveTextContent(
    'Compare truck routes by the weather each one meets at your ETA.',
  );
  await userEvent.click(screen.getByRole('button', { name: 'Try Dallas, TX to Denver, CO' }));
  expect(onTryExample).toHaveBeenCalledOnce();
});

test('credits only the sources in use, each opening in a new tab', () => {
  const { rerender } = render(<Attributions sources={['basemap']} />);
  expect(screen.getByRole('link', { name: /OpenStreetMap contributors/ })).toHaveAttribute(
    'href',
    'https://www.openstreetmap.org/copyright',
  );
  expect(screen.queryByRole('link', { name: /Geoapify/ })).not.toBeInTheDocument();
  expect(screen.queryByRole('link', { name: /TomTom/ })).not.toBeInTheDocument();
  expect(screen.queryByRole('link', { name: /Open-Meteo/ })).not.toBeInTheDocument();

  rerender(<Attributions sources={['basemap', 'places', 'routing', 'weather']} />);
  expect(screen.getAllByRole('link')).toHaveLength(6);
  for (const link of screen.getAllByRole('link')) {
    expect(link).toHaveAttribute('target', '_blank');
    expect(link).toHaveAccessibleName(/opens in a new tab/);
  }
});

test('the S1 timeline is a focusable, disabled slider that explains itself', () => {
  render(<TimelineBar />);
  const slider = screen.getByRole('slider', { name: 'Forecast hour' });
  expect(slider).toHaveAttribute('aria-disabled', 'true');
  expect(slider).toHaveAttribute('tabindex', '0');
  expect(slider).toHaveAttribute('aria-valuetext', 'Departure');
  expect(slider).toHaveAccessibleDescription('Available after a search');
});
