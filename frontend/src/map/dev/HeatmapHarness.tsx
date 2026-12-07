import { useEffect, useRef, useState } from 'react';
import { HEAT_VARIABLES } from '../heatmap/types';
import { BasemapError, type MapController } from '../MapController';
import { FIXTURE_NAMES, fixtureUrl } from './fixture';
import { HarnessSession, type HarnessSummary } from './HarnessSession';
import styles from './HeatmapHarness.module.css';
import { HOVER_HINTS, VARIABLE_NAMES } from './labels';

/** What the Playwright specs and `npm run perf:slider` drive. */
export interface HarnessHandle {
  readonly controller: MapController;
  load(src: string): Promise<HarnessSummary>;
}

declare global {
  interface Window {
    __heatmapHarness?: HarnessHandle;
  }
}

type Status =
  | { readonly kind: 'loading' }
  | { readonly kind: 'ready'; readonly summary: HarnessSummary }
  | { readonly kind: 'error'; readonly message: string; readonly retry: boolean };

const params = new URLSearchParams(window.location.search);
const fixtureName = params.get('fixture') ?? 'reference';
// `?src=` loads any file; otherwise the name must be one the select lists.
const knownFixture = params.has('src') || FIXTURE_NAMES.includes(fixtureName);

// Short enough for one line in the phone panel, so the summary never moves the panel.
function describe({ step, nodes, unknownNodes, partial }: HarnessSummary): string {
  const parts = [`${step}° lattice`, `${nodes} nodes`, `${unknownNodes} Unknown`];
  if (partial) parts.push('partial');
  return parts.join(' · ');
}

/** Dev-only page (`/__dev/heatmap/`) that renders a fixture heatmap with plain controls. */
export function HeatmapHarness() {
  const mapRef = useRef<HTMLDivElement>(null);
  const sliderRef = useRef<HTMLInputElement>(null);
  const timeRef = useRef<HTMLOutputElement>(null);
  const hoverRef = useRef<HTMLOutputElement>(null);
  const playRef = useRef<HTMLButtonElement>(null);
  const panelRef = useRef<HTMLElement>(null);
  const sessionRef = useRef<HarnessSession | null>(null);
  const [status, setStatus] = useState<Status>(() =>
    knownFixture
      ? { kind: 'loading' }
      : {
          kind: 'error',
          message: `Unknown fixture. There is no fixture named “${fixtureName}”. Choose one from the list.`,
          retry: false, // reloading would ask for the same name
        },
  );

  useEffect(() => {
    if (!knownFixture) return; // no map to start until a fixture is chosen
    const [container, slider, time, hover, play, panel] = [
      mapRef.current,
      sliderRef.current,
      timeRef.current,
      hoverRef.current,
      playRef.current,
      panelRef.current,
    ];
    if (!container || !slider || !time || !hover || !play || !panel) return;
    const session = new HarnessSession({ slider, time, hover, play, panel });
    sessionRef.current = session;
    const fail = (error: unknown) => {
      if (error instanceof DOMException && error.name === 'AbortError') return; // unmounted
      // Each failure starts with a short lead, so the alert reads apart from the loading toast.
      const message =
        error instanceof BasemapError
          ? `Basemap unavailable. ${error.message}`
          : `Heatmap unavailable. Could not show it: ${error instanceof Error ? error.message : String(error)}`;
      setStatus({ kind: 'error', message, retry: true });
    };
    session
      .start(container)
      .then(async (controller) => {
        const fixtureSrc = params.get('src') ?? (await fixtureUrl(fixtureName));
        if (!fixtureSrc) throw new Error(`no fixture named "${fixtureName}"`);
        const load = async (src: string) => {
          const summary = await session.load(src);
          setStatus({ kind: 'ready', summary });
          return summary;
        };
        await load(fixtureSrc);
        window.__heatmapHarness = { controller, load };
      })
      .catch(fail);
    return () => {
      session.destroy();
      sessionRef.current = null;
      delete window.__heatmapHarness;
    };
  }, []);

  return (
    <div className={styles.root}>
      {/* The panel comes first so Tab reaches the controls before the map and its links;
          CSS places it over the map (≥ 768 px) or under it. */}
      <section ref={panelRef} className={styles.panel} aria-labelledby="harness-title">
        <header className={styles.header}>
          <h1 id="harness-title" className={styles.title}>
            Heatmap harness <span className={styles.tag}>dev only</span>
          </h1>
          <label className={styles.field}>
            <span className={styles.label}>Fixture</span>
            <select
              className={styles.select}
              defaultValue={knownFixture ? fixtureName : ''}
              onChange={(e) => {
                params.set('fixture', e.currentTarget.value);
                params.delete('src');
                location.search = params.toString();
              }}
            >
              {!knownFixture && (
                <option value="" disabled>
                  Choose a fixture
                </option>
              )}
              {FIXTURE_NAMES.map((name) => (
                <option key={name} value={name}>
                  {name}
                </option>
              ))}
            </select>
          </label>
          <p className={styles.meta}>
            {status.kind === 'ready'
              ? describe(status.summary)
              : status.kind === 'loading'
                ? 'No heatmap yet'
                : ''}
          </p>
        </header>

        <div className={styles.field}>
          <label className={styles.label} htmlFor="harness-hour">
            Forecast hour
          </label>
          {/* The slider's aria-valuetext already announces the hour; a live output would
              repeat it, twice a second while playing. */}
          <output ref={timeRef} className={styles.time} htmlFor="harness-hour" aria-live="off">
            +0 h
          </output>
          <div className={styles.row}>
            <input
              ref={sliderRef}
              id="harness-hour"
              className={styles.slider}
              type="range"
              min={0}
              max={48}
              step={1}
              defaultValue={0}
              disabled={status.kind !== 'ready'}
              onInput={(e) => sessionRef.current?.requestHour(e.currentTarget.valueAsNumber)}
            />
            <button
              ref={playRef}
              type="button"
              className={styles.button}
              aria-pressed="false"
              disabled={status.kind !== 'ready'}
              onClick={() => sessionRef.current?.togglePlay()}
            >
              Play
            </button>
          </div>
        </div>

        <div className={styles.row}>
          <label className={styles.field}>
            <span className={styles.label}>Variable</span>
            <select
              className={styles.select}
              defaultValue="overall"
              disabled={status.kind !== 'ready'}
              onChange={(e) => {
                const variable = HEAT_VARIABLES.find((v) => v === e.currentTarget.value);
                if (variable) sessionRef.current?.setVariable(variable);
              }}
            >
              {HEAT_VARIABLES.map((v) => (
                <option key={v} value={v}>
                  {VARIABLE_NAMES[v]}
                </option>
              ))}
            </select>
          </label>
          <label className={styles.check}>
            <input
              type="checkbox"
              defaultChecked
              disabled={status.kind !== 'ready'}
              onChange={(e) => sessionRef.current?.setVisible(e.currentTarget.checked)}
            />
            Show heatmap
          </label>
        </div>

        {/* The session writes the readout once the heatmap loads; in the error state the alert
            is the only message. */}
        <output ref={hoverRef} className={styles.hover} aria-live="off">
          {status.kind === 'error' ? '' : HOVER_HINTS.loading}
        </output>
      </section>
      {status.kind !== 'ready' && (
        <div className={styles.status} role={status.kind === 'error' ? 'alert' : 'status'}>
          {status.kind === 'loading' ? (
            <>
              <span>Loading the map and the fixture heatmap…</span>
              <span className={styles.progress} aria-hidden="true" />
            </>
          ) : (
            <>
              <span>{status.message}</span>
              {status.retry && (
                <button type="button" className={styles.button} onClick={() => location.reload()}>
                  Retry
                </button>
              )}
            </>
          )}
        </div>
      )}
      <div className={styles.mapArea}>
        {/* MapLibre styles its container (position: relative), so it fills a wrapper. Its
            canvas is a labelled, keyboard-pannable region, so the map is not aria-hidden. */}
        <div ref={mapRef} className={styles.map} />
      </div>
    </div>
  );
}
