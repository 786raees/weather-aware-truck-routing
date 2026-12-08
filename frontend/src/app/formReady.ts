/**
 * Settles once the trip form has mounted (or failed to load). The map waits for it: the form
 * is what a visitor uses first, and the map's chunk and WebGL setup would otherwise delay it.
 */
export let markFormReady!: () => void;
export const formReady = new Promise<void>((resolve) => {
  markFormReady = () => resolve();
});
