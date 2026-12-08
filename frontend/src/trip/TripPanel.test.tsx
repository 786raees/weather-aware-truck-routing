import { render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeAll, expect, test, vi } from 'vitest';
import { formChunk } from './formChunk';
import { TripPanel } from './TripPanel';

// Importing the panel starts the real form download; it is transformed once, here.
beforeAll(() => formChunk.load(), 60_000);

afterEach(() => {
  vi.restoreAllMocks();
});

const fakeForm = () =>
  Promise.resolve({ TripForm: () => <form aria-label="Trip" /> } as unknown as Awaited<
    ReturnType<typeof formChunk.load>
  >);

test('the statement shows at once; the form arrives as a lazy chunk', async () => {
  vi.spyOn(formChunk, 'load').mockImplementation(fakeForm);
  render(<TripPanel />);
  expect(screen.getByRole('button', { name: /Try Dallas, TX/ })).toBeInTheDocument();
  expect(screen.getByTestId('form-skeleton')).toHaveAttribute('aria-hidden', 'true');
  expect(await screen.findByRole('form', { name: 'Trip' })).toBeInTheDocument();
  expect(screen.queryByTestId('form-skeleton')).not.toBeInTheDocument();
});

test('a failed form download shows an error with a retry that loads it again', async () => {
  const load = vi
    .spyOn(formChunk, 'load')
    .mockRejectedValueOnce(new Error('Failed to fetch dynamically imported module'))
    .mockImplementation(fakeForm);
  // React reports the caught render error to the console; the boundary handles it.
  vi.spyOn(console, 'error').mockImplementation(() => undefined);

  render(<TripPanel />);
  expect(await screen.findByRole('alert')).toHaveTextContent('The trip form could not load.');
  await userEvent.click(screen.getByRole('button', { name: 'Retry' }));
  expect(await screen.findByRole('form', { name: 'Trip' })).toBeInTheDocument();
  expect(load).toHaveBeenCalledTimes(2);
});
