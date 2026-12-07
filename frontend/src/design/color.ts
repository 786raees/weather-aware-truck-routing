/** Colour maths for the token checks: WCAG contrast, OKLab and colour-vision simulation. */

export type LinearRgb = readonly [number, number, number];

const toLinear = (c: number): number => (c <= 0.04045 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4);

/** `#rrggbb` to linear-light sRGB channels in 0–1. */
export function hexToLinear(hex: string): LinearRgb {
  const match = /^#([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(hex);
  if (!match) throw new Error(`Not a #rrggbb colour: ${hex}`);
  const [r, g, b] = [match[1], match[2], match[3]].map((h) =>
    toLinear(parseInt(h ?? '', 16) / 255),
  );
  return [r ?? 0, g ?? 0, b ?? 0];
}

/** WCAG 2.1 relative luminance. */
export const luminance = ([r, g, b]: LinearRgb): number => 0.2126 * r + 0.7152 * g + 0.0722 * b;

/** WCAG 2.1 contrast ratio between two `#rrggbb` colours (1–21). */
export function contrastRatio(a: string, b: string): number {
  const [hi, lo] = [luminance(hexToLinear(a)), luminance(hexToLinear(b))].sort((x, y) => y - x);
  return ((hi ?? 0) + 0.05) / ((lo ?? 0) + 0.05);
}

/** Linear sRGB to OKLab (Björn Ottosson, 2020); L is 0–1. */
export function oklab([r, g, b]: LinearRgb): LinearRgb {
  const l = Math.cbrt(0.4122214708 * r + 0.5363325363 * g + 0.0514459929 * b);
  const m = Math.cbrt(0.2119034982 * r + 0.6806995451 * g + 0.1073969566 * b);
  const s = Math.cbrt(0.0883024619 * r + 0.2817188376 * g + 0.6299787005 * b);
  return [
    0.2104542553 * l + 0.793617785 * m - 0.0040720468 * s,
    1.9779984951 * l - 2.428592205 * m + 0.4505937099 * s,
    0.0259040371 * l + 0.7827717662 * m - 0.808675766 * s,
  ];
}

/** Euclidean distance in OKLab, scaled ×100 (about 2 is a just-noticeable difference). */
export function deltaE(a: LinearRgb, b: LinearRgb): number {
  const [x, y] = [oklab(a), oklab(b)];
  return 100 * Math.hypot(x[0] - y[0], x[1] - y[1], x[2] - y[2]);
}

type Matrix = readonly number[];

const apply = (m: Matrix, [r, g, b]: LinearRgb): LinearRgb => {
  const row = (i: number): number => {
    const v = (m[i] ?? 0) * r + (m[i + 1] ?? 0) * g + (m[i + 2] ?? 0) * b;
    return Math.min(1, Math.max(0, v));
  };
  return [row(0), row(3), row(6)];
};

// Viénot, Brettel & Mollon (1999) for protanopia and deuteranopia, and Brettel, Viénot &
// Mollon (1997) for tritanopia, as linear-RGB matrices (from DaltonLens' libDaltonLens).
const PROTAN = [0.11238, 0.88762, 0, 0.11238, 0.88762, 0, 0.00401, -0.00401, 1];
const DEUTAN = [0.29275, 0.70725, 0, 0.29275, 0.70725, 0, -0.02234, 0.02234, 1];
const TRITAN_1 = [1.01277, 0.13548, -0.14826, -0.01243, 0.86812, 0.14431, 0.07589, 0.805, 0.11911];
const TRITAN_2 = [0.93678, 0.18979, -0.12657, 0.06154, 0.81526, 0.1232, -0.37562, 1.12767, 0.24796];
const TRITAN_PLANE = [0.03901, -0.02788, -0.01113] as const;

export type Vision = 'normal' | 'protan' | 'deutan' | 'tritan';

/** The colour a viewer with full dichromacy of the given type sees. */
export function simulate(vision: Vision, rgb: LinearRgb): LinearRgb {
  switch (vision) {
    case 'normal':
      return rgb;
    case 'protan':
      return apply(PROTAN, rgb);
    case 'deutan':
      return apply(DEUTAN, rgb);
    case 'tritan': {
      const side = rgb[0] * TRITAN_PLANE[0] + rgb[1] * TRITAN_PLANE[1] + rgb[2] * TRITAN_PLANE[2];
      return apply(side >= 0 ? TRITAN_1 : TRITAN_2, rgb);
    }
  }
}
