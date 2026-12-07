import { Fragment } from 'react';
import styles from './Panel.module.css';

/** A data source the app has used and must credit (each provider's terms). */
export type Source = 'basemap' | 'places' | 'routing' | 'weather';

interface Credit {
  readonly label: string;
  readonly href: string;
}

const CREDITS: Readonly<Record<Source, readonly Credit[]>> = {
  basemap: [
    { label: 'OpenFreeMap', href: 'https://openfreemap.org/' },
    { label: '© OpenMapTiles', href: 'https://www.openmaptiles.org/' },
    { label: '© OpenStreetMap contributors', href: 'https://www.openstreetmap.org/copyright' },
  ],
  places: [{ label: 'Powered by Geoapify', href: 'https://www.geoapify.com/' }],
  routing: [{ label: 'Routing © TomTom', href: 'https://www.tomtom.com/' }],
  weather: [{ label: 'Weather data by Open-Meteo.com', href: 'https://open-meteo.com/' }],
};

/** The panel footnote credits: only the sources this session has shown data from. */
export function Attributions({ sources }: { readonly sources: readonly Source[] }) {
  const credits = sources.flatMap((source) => CREDITS[source]);
  return (
    <p className={styles.credits}>
      <span className={styles.creditsLabel}>Data</span>{' '}
      {/* Inline links in running text, separated by middots (WCAG 2.5.8 inline exception). */}
      {credits.map((credit, i) => (
        <Fragment key={credit.href}>
          {i > 0 && <span aria-hidden="true"> · </span>}
          <a href={credit.href} target="_blank" rel="noreferrer">
            {credit.label}
            <span className="visually-hidden"> (opens in a new tab)</span>
          </a>
        </Fragment>
      ))}
    </p>
  );
}
