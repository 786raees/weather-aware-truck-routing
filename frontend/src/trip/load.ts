import { limits } from '../api/limits';

const fmt = (lb: number): string => lb.toLocaleString('en-US');

/** "Enter whole pounds from 0 to 80,000 lb." */
export const LOAD_ERROR = `Enter whole pounds from ${fmt(limits.load_min_lb)} to ${fmt(limits.load_max_lb)} lb.`;

// Digits, optionally grouped in thousands with commas: "42000" or "42,000", not "4,20,00".
const WHOLE_POUNDS = /^(\d+|\d{1,3}(,\d{3})+)$/;

/** Cargo weight in whole pounds (FR-03), or null when the text is not one. */
export function parseLoad(text: string): number | null {
  const trimmed = text.trim();
  if (!WHOLE_POUNDS.test(trimmed)) return null;
  const lb = Number(trimmed.replaceAll(',', ''));
  return lb >= limits.load_min_lb && lb <= limits.load_max_lb ? lb : null;
}

/** "42000" becomes "42,000" once the field is left, so the value reads as it will be sent. */
export const formatLoad = (lb: number): string => fmt(lb);
