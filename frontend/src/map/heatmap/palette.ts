import { tokens } from '../../design/tokens';
import { mapTokens } from '../mapTokens';

/** `[r, g, b, a]` bytes of a `#rgb`, `#rrggbb` or `#rrggbbaa` token. */
export function parseHexColor(hex: string): [number, number, number, number] {
  const digits = /^#([0-9a-f]{3}|[0-9a-f]{6}|[0-9a-f]{8})$/i.exec(hex)?.[1];
  if (!digits) throw new Error(`not a hex colour token: ${hex}`);
  const full = digits.length === 3 ? [...digits].map((d) => d + d).join('') : digits;
  const byte = (k: number): number => parseInt(full.slice(2 * k, 2 * k + 2), 16);
  return [byte(0), byte(1), byte(2), full.length === 8 ? byte(3) : 255];
}

/** Risk tokens in level-code order: 0…4 LOW…NO_TRAVEL, then 5 UNKNOWN. */
export const PALETTE_ORDER = ['low', 'moderate', 'high', 'severe', 'noTravel', 'unknown'] as const;

type Level = (typeof PALETTE_ORDER)[number];

/**
 * The 6×1 RGBA8 palette texture the shader maps levels through: each level's risk token,
 * with that level's field opacity in the alpha.
 */
export function paletteFromTokens(
  risk: Record<Level, string> = tokens.risk,
  opacity: Record<Level, number> = mapTokens.heatOpacity,
) {
  return Uint8Array.from(
    PALETTE_ORDER.flatMap((level) => {
      const [r, g, b, a] = parseHexColor(risk[level]);
      return [r, g, b, Math.round(a * opacity[level])];
    }),
  );
}
