import { useEffect, useRef, useState, type MouseEvent, type ReactNode } from 'react';
import { flushSync } from 'react-dom';
import { ChevronLeft, ChevronRight } from './icons';
import { MapInsetContext, NO_INSET, overlayInset, type MapInset } from './mapInset';
import { useLayout } from './useLayout';
import styles from './AppShell.module.css';

interface AppShellProps {
  /** Product name and mark, at the top of the panel. */
  readonly brand: ReactNode;
  /** Panel body: trip form, progress, banners, results. */
  readonly main: ReactNode;
  /** Panel footnotes: data sources and attributions. */
  readonly footer: ReactNode;
  readonly map: ReactNode;
  readonly timeline: ReactNode;
}

/**
 * The responsive frame (PRD 3.4, ARCHITECTURE 5.3): a side panel from 1280 px, a collapsible
 * overlay panel from 768 px, and below that the map on top with the panel as a bottom sheet
 * that snaps between a peek and expanded (CSS scroll-snap, no gesture library).
 * DOM order is the tab order: skip link → panel → map → timeline.
 */
export function AppShell({ brand, main, footer, map, timeline }: AppShellProps) {
  const layout = useLayout();
  const [panelOpen, setPanelOpen] = useState(true);
  const [sheetExpanded, setSheetExpanded] = useState(false);
  const sheetScroller = useRef<HTMLDivElement>(null);
  const spacer = useRef<HTMLDivElement>(null);
  const mainRef = useRef<HTMLElement>(null);
  const panelRef = useRef<HTMLDivElement>(null);
  const mapRef = useRef<HTMLElement>(null);
  const [overlay, setOverlay] = useState<MapInset>(NO_INSET);

  // The tablet panel's footprint on the map, re-measured as the panel or the map resizes.
  useEffect(() => {
    const frame = sheetScroller.current;
    const map = mapRef.current;
    if (layout !== 'tablet' || !frame || !map) return;
    const observer = new ResizeObserver(() => {
      const bottom = frame.getBoundingClientRect().bottom - map.getBoundingClientRect().top;
      const next = overlayInset(map.clientWidth, map.clientHeight, bottom);
      setOverlay((prev) => (prev.top === next.top && prev.left === next.left ? prev : next));
    });
    observer.observe(frame);
    observer.observe(map);
    return () => observer.disconnect();
  }, [layout]);

  const collapsed = layout === 'tablet' && !panelOpen;

  const skipToPanel = (event: MouseEvent<HTMLAnchorElement>) => {
    event.preventDefault();
    flushSync(() => setPanelOpen(true)); // un-inert the panel before moving focus into it
    mainRef.current?.focus();
  };

  const onSheetScroll = () => {
    const scroller = sheetScroller.current;
    const peekTop = spacer.current?.offsetHeight ?? 0;
    if (scroller) setSheetExpanded(scroller.scrollTop > peekTop / 2);
  };

  // The expanded sheet covers the map and timeline; focus moving there brings it back down.
  const lowerSheet = () => {
    if (layout === 'mobile' && sheetExpanded) sheetScroller.current?.scrollTo({ top: 0 });
  };

  // The expanded snap point leaves the sheet's scroll-margin of map visible above it.
  const expandedTop = (sheet: HTMLElement) =>
    sheet.offsetTop - parseFloat(getComputedStyle(sheet).scrollMarginTop);

  const toggleSheet = () => {
    const sheet = panelRef.current;
    if (!sheet) return;
    // Scroll behaviour (smooth, or instant under reduced motion) comes from the CSS.
    sheetScroller.current?.scrollTo({ top: sheetExpanded ? 0 : expandedTop(sheet) });
  };

  // Focus moving into the panel's content raises the sheet: below the peek, a focused field
  // would be off screen, and the mandatory snap would pull a focus scroll back to the peek.
  const raiseSheet = () => {
    const sheet = panelRef.current;
    const scroller = sheetScroller.current;
    if (layout !== 'mobile' || !sheet || !scroller) return;
    const top = expandedTop(sheet);
    if (scroller.scrollTop < top - 1) scroller.scrollTo({ top });
  };

  return (
    <div
      className={styles.shell}
      data-layout={layout}
      data-panel-open={layout === 'tablet' ? panelOpen : undefined}
    >
      <a className={styles.skipLink} href="#main" onClick={skipToPanel}>
        Skip to trip planner
      </a>

      <div
        ref={sheetScroller}
        className={styles.frame}
        data-region="panel"
        onScroll={layout === 'mobile' ? onSheetScroll : undefined}
      >
        {layout === 'mobile' && <div ref={spacer} className={styles.spacer} />}
        <div id="panel" ref={panelRef} className={styles.panel}>
          <header className={styles.header}>
            {layout === 'mobile' && (
              <button
                type="button"
                className={styles.sheetHandle}
                aria-expanded={sheetExpanded}
                aria-controls="main"
                onClick={toggleSheet}
              >
                <span className={styles.grabber} aria-hidden="true" />
                <span className="visually-hidden">Trip panel</span>
              </button>
            )}
            <div className={styles.brand} inert={collapsed}>
              {brand}
            </div>
            {layout === 'tablet' && (
              <button
                type="button"
                className={styles.panelToggle}
                aria-expanded={panelOpen}
                aria-controls="main"
                onClick={() => setPanelOpen((open) => !open)}
              >
                {panelOpen ? <ChevronLeft /> : <ChevronRight />}
                <span className="visually-hidden">Trip panel</span>
              </button>
            )}
          </header>
          <main
            id="main"
            ref={mainRef}
            tabIndex={-1}
            className={styles.main}
            inert={collapsed}
            onFocus={raiseSheet}
          >
            {main}
          </main>
          <footer className={styles.footer} inert={collapsed}>
            {footer}
          </footer>
        </div>
      </div>

      <section
        ref={mapRef}
        className={styles.map}
        aria-label="Route map"
        data-region="map"
        onFocus={lowerSheet}
      >
        <MapInsetContext value={layout === 'tablet' && panelOpen ? overlay : NO_INSET}>
          {map}
        </MapInsetContext>
      </section>
      <section
        className={styles.timeline}
        aria-label="Forecast timeline"
        data-region="timeline"
        onFocus={lowerSheet}
      >
        {timeline}
      </section>
    </div>
  );
}
