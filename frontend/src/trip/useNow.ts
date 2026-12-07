import { useSyncExternalStore } from 'react';

const TICK_MS = 10_000;

const subscribe = (onTick: () => void): (() => void) => {
  const timer = setInterval(onTick, TICK_MS);
  return () => clearInterval(timer);
};

// Floored to the tick so the snapshot is stable between renders.
const snapshot = (): number => Math.floor(Date.now() / TICK_MS) * TICK_MS;

/** The current time, refreshed every 10 s, so the departure window stays current. */
export const useNow = (): number => useSyncExternalStore(subscribe, snapshot);
