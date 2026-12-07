import { useCallback, useState, type ReactNode } from 'react';
import { AnnounceContext, type Announce } from './announce';

// Screen readers skip a live region whose text does not change, so a repeated message
// toggles a trailing no-break space to be read again.
const NBSP = '\u00a0';
const next = (previous: string, message: string): string =>
  previous === message ? message + NBSP : message;

/** One polite and one assertive live region for the whole app (ARCHITECTURE 5.3). */
export function LiveRegion({ children }: { readonly children: ReactNode }) {
  const [polite, setPolite] = useState('');
  const [assertive, setAssertive] = useState('');

  const announce = useCallback<Announce>((message, options) => {
    if (options?.assertive) setAssertive((previous) => next(previous, message));
    else setPolite((previous) => next(previous, message));
  }, []);

  return (
    <AnnounceContext value={announce}>
      {children}
      <div className="visually-hidden" role="status" aria-live="polite" aria-atomic="true">
        {polite}
      </div>
      <div className="visually-hidden" role="alert" aria-live="assertive" aria-atomic="true">
        {assertive}
      </div>
    </AnnounceContext>
  );
}
