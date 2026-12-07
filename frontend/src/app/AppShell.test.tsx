import { act, render, screen } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, describe, expect, test, vi } from 'vitest';
import { mockViewport } from '../test/viewport';
import { AppShell } from './AppShell';

afterEach(() => {
  vi.unstubAllGlobals();
});

function renderShell() {
  render(
    <AppShell
      brand={<h1>Brand</h1>}
      main={<button type="button">Panel action</button>}
      footer={<p>Credits</p>}
      map={<div>Map content</div>}
      timeline={<div>Timeline content</div>}
    />,
  );
  return document.querySelector<HTMLElement>('[data-layout]');
}

describe('AppShell breakpoints', () => {
  test.each([
    [1920, 'desktop'],
    [1280, 'desktop'],
    [1279, 'tablet'],
    [768, 'tablet'],
    [767, 'mobile'],
    [360, 'mobile'],
  ])('%i px wide uses the %s layout', (width, layout) => {
    mockViewport(width);
    expect(renderShell()).toHaveAttribute('data-layout', layout);
  });

  test('switches layout live when the viewport crosses a breakpoint', () => {
    const viewport = mockViewport(1440);
    const shell = renderShell();
    act(() => viewport.resize(1024));
    expect(shell).toHaveAttribute('data-layout', 'tablet');
    act(() => viewport.resize(400));
    expect(shell).toHaveAttribute('data-layout', 'mobile');
  });

  test('has the landmarks in tab order: panel, map, timeline', () => {
    mockViewport(1440);
    renderShell();
    const regions = [
      screen.getByRole('banner'),
      screen.getByRole('main'),
      screen.getByRole('contentinfo'),
      screen.getByRole('region', { name: 'Route map' }),
      screen.getByRole('region', { name: 'Forecast timeline' }),
    ];
    regions.slice(1).forEach((region, i) => {
      const previous = regions[i];
      expect(previous?.compareDocumentPosition(region)).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    });
    expect(screen.getByRole('link', { name: 'Skip to trip planner' })).toHaveAttribute(
      'href',
      '#main',
    );
  });

  test('desktop has no panel toggle or sheet handle', () => {
    mockViewport(1440);
    renderShell();
    expect(screen.queryByRole('button', { name: 'Trip panel' })).not.toBeInTheDocument();
  });
});

describe('tablet overlay panel', () => {
  test('collapses and expands, making the hidden panel inert', async () => {
    mockViewport(1024);
    const shell = renderShell();
    const toggle = screen.getByRole('button', { name: 'Trip panel' });
    expect(toggle).toHaveAttribute('aria-expanded', 'true');

    await userEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(shell).toHaveAttribute('data-panel-open', 'false');
    expect(screen.getByRole('main', { hidden: true })).toHaveAttribute('inert');
    // The toggle itself stays usable so the panel can come back.
    expect(toggle.closest('[inert]')).toBeNull();

    await userEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByRole('main')).not.toHaveAttribute('inert');
  });

  test('the skip link reopens a collapsed panel and moves focus into it', async () => {
    mockViewport(1024);
    renderShell();
    await userEvent.click(screen.getByRole('button', { name: 'Trip panel' }));
    await userEvent.click(screen.getByRole('link', { name: 'Skip to trip planner' }));
    const main = screen.getByRole('main');
    expect(main).not.toHaveAttribute('inert');
    expect(main).toHaveFocus();
  });
});

describe('mobile bottom sheet', () => {
  test('the handle scrolls the sheet between peek and expanded', async () => {
    mockViewport(360);
    renderShell();
    const scroller = document.querySelector<HTMLElement>('[data-region="panel"]');
    if (!scroller) throw new Error('no sheet scroller');
    const scrollTo = vi.fn();
    scroller.scrollTo = scrollTo;
    const handle = screen.getByRole('button', { name: 'Trip panel' });
    expect(handle).toHaveAttribute('aria-expanded', 'false');

    await userEvent.click(handle);
    expect(scrollTo).toHaveBeenLastCalledWith({ top: expect.any(Number) });

    // The sheet reports expanded once it has scrolled past half the peek distance.
    Object.defineProperty(scroller, 'scrollTop', { value: 500, configurable: true });
    const spacer = scroller.firstElementChild as HTMLElement;
    Object.defineProperty(spacer, 'offsetHeight', { value: 560 });
    act(() => {
      scroller.dispatchEvent(new Event('scroll'));
    });
    expect(handle).toHaveAttribute('aria-expanded', 'true');

    await userEvent.click(handle);
    expect(scrollTo).toHaveBeenLastCalledWith({ top: 0 });
  });

  test.each(['Map content', 'Timeline content'])(
    'focus moving into the region with %s lowers an expanded sheet',
    (content) => {
      mockViewport(360);
      renderShell();
      const scroller = document.querySelector<HTMLElement>('[data-region="panel"]');
      if (!scroller) throw new Error('no sheet scroller');
      const scrollTo = vi.fn();
      scroller.scrollTo = scrollTo;
      const region = screen.getByText(content).closest('section');
      const focusIn = () => region?.dispatchEvent(new FocusEvent('focusin', { bubbles: true }));

      act(focusIn); // at its peek the sheet stays put
      expect(scrollTo).not.toHaveBeenCalled();

      Object.defineProperty(scroller, 'scrollTop', { value: 500, configurable: true });
      act(() => {
        scroller.dispatchEvent(new Event('scroll'));
      });
      act(focusIn);
      expect(scrollTo).toHaveBeenLastCalledWith({ top: 0 });
    },
  );
});
