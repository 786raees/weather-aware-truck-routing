import { createContext, useContext } from 'react';

export interface AnnounceOptions {
  /** Interrupts the screen reader: reserved for No Travel and blocking errors. */
  readonly assertive?: boolean;
}

export type Announce = (message: string, options?: AnnounceOptions) => void;

export const AnnounceContext = createContext<Announce>(() => undefined);

/** Speaks a message through the app's single `LiveRegion` (PRD 3.3). */
export const useAnnounce = (): Announce => useContext(AnnounceContext);
