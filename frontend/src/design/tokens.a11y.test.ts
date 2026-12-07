import { describe, expect, test } from 'vitest';
import {
  contrastRatio,
  deltaE,
  hexToLinear,
  luminance,
  oklab,
  simulate,
  type Vision,
} from './color';
import { tokens, type RiskLevel } from './tokens';

const ORDER: readonly RiskLevel[] = ['low', 'moderate', 'high', 'severe', 'noTravel'];
const VISIONS: readonly Vision[] = ['normal', 'protan', 'deutan', 'tritan'];
// OKLab ΔE ×100: 2 is barely noticeable; 10 keeps neighbouring levels apart on a map line.
const MIN_DELTA_E = 10;
// OKLCH lightness each level drops from the one before. The darkest steps are smaller: below
// L ≈ 0.27 there is no room for 0.12 steps that still carry colour.
const MIN_LIGHTNESS_STEP: Record<Exclude<RiskLevel, 'low' | 'unknown'>, number> = {
  moderate: 0.12,
  high: 0.12,
  severe: 0.06,
  noTravel: 0.06,
};
// OKLCH chroma, so no level reads as black or grey. Severe and No Travel get 0.11: at 0.12
// for every level, no palette inside sRGB also keeps protan ΔE above MIN_DELTA_E.
const MIN_CHROMA = { low: 0.12, moderate: 0.12, high: 0.12, severe: 0.11, noTravel: 0.11 };

// The backgrounds risk colour is drawn on: the panel, the basemap land and water a route runs
// over, and the road casing beside it.
const RISK_BACKGROUNDS = {
  surface: tokens.color.surface,
  land: tokens.map.land,
  landAlt: tokens.map.landAlt,
  water: tokens.map.water,
  roadCasing: tokens.map.roadCasing,
} as const;

const TEXT_BACKGROUNDS = {
  surface: tokens.color.surface,
  surfaceMuted: tokens.color.surfaceMuted,
  bg: tokens.color.bg,
} as const;

const lightness = (hex: string): number => oklab(hexToLinear(hex))[0];

describe('colour maths', () => {
  test('matches the WCAG reference ratios', () => {
    expect(contrastRatio('#000000', '#ffffff')).toBeCloseTo(21, 5);
    expect(contrastRatio('#ffffff', '#ffffff')).toBe(1);
    expect(contrastRatio('#767676', '#ffffff')).toBeCloseTo(4.54, 2);
    expect(luminance(hexToLinear('#ffffff'))).toBeCloseTo(1, 5);
  });

  test('maps white to OKLab L = 1 and grey has no chroma', () => {
    const [l, a, b] = oklab(hexToLinear('#ffffff'));
    expect(l).toBeCloseTo(1, 4);
    expect(Math.abs(a) + Math.abs(b)).toBeLessThan(1e-4);
  });

  test('dichromat simulation keeps greys grey and merges confusion colours', () => {
    const grey = hexToLinear('#808080');
    for (const vision of VISIONS) {
      expect(deltaE(simulate(vision, grey), grey)).toBeLessThan(1);
    }
    // Red and its dichromat projection differ for normal vision but look the same to the
    // dichromat: the projection is what makes a red/green pair collapse.
    const red = hexToLinear('#d03b3b');
    for (const vision of ['protan', 'deutan'] as const) {
      const seen = simulate(vision, red);
      expect(deltaE(red, seen)).toBeGreaterThan(MIN_DELTA_E);
      expect(deltaE(simulate(vision, seen), seen)).toBeLessThan(1);
    }
  });

  test('rejects anything but #rrggbb', () => {
    expect(() => hexToLinear('rgb(0 0 0)')).toThrow(/Not a #rrggbb/);
  });
});

describe('risk palette', () => {
  test.each(Object.entries(tokens.risk))('%s is at least 3:1 on every background', (_, hex) => {
    for (const background of Object.values(RISK_BACKGROUNDS)) {
      expect(contrastRatio(hex, background)).toBeGreaterThanOrEqual(3);
    }
  });

  test('darkens at every level, Low to No Travel, by the minimum OKLCH lightness step', () => {
    for (const [level, minStep] of Object.entries(MIN_LIGHTNESS_STEP)) {
      const previous = ORDER[ORDER.indexOf(level as RiskLevel) - 1] ?? 'low';
      const step = lightness(tokens.risk[previous]) - lightness(tokens.risk[level as RiskLevel]);
      expect(step, `${previous} → ${level}`).toBeGreaterThanOrEqual(minStep);
    }
  });

  test.each(Object.entries(MIN_CHROMA))('%s has OKLCH chroma of at least %s', (level, min) => {
    const [, a, b] = oklab(hexToLinear(tokens.risk[level as RiskLevel]));
    expect(Math.hypot(a, b)).toBeGreaterThanOrEqual(min);
  });

  test.each(VISIONS)('adjacent levels stay apart for %s vision', (vision) => {
    const seen = ORDER.map((level) => simulate(vision, hexToLinear(tokens.risk[level])));
    seen.slice(1).forEach((colour, i) => {
      expect(deltaE(seen[i] ?? colour, colour), `${ORDER[i]} vs ${ORDER[i + 1]}`).toBeGreaterThan(
        MIN_DELTA_E,
      );
    });
  });

  test.each(VISIONS)('UNKNOWN never looks like a risk level for %s vision', (vision) => {
    const unknown = simulate(vision, hexToLinear(tokens.risk.unknown));
    for (const level of ORDER) {
      const colour = simulate(vision, hexToLinear(tokens.risk[level]));
      expect(deltaE(unknown, colour), level).toBeGreaterThan(MIN_DELTA_E);
    }
  });

  test('UNKNOWN is neutral (no hue to mistake for a level)', () => {
    const [, a, b] = oklab(hexToLinear(tokens.risk.unknown));
    expect(Math.hypot(a, b)).toBeLessThan(0.02);
  });
});

// A level's heatmap field as drawn on the land: its colour at its field opacity, blended per
// sRGB channel as the premultiplied layer draws it.
function drawnField(level: RiskLevel): string {
  const opacity = tokens.mapLayer.heatOpacity[level];
  const channels = (hex: string) => [1, 3, 5].map((k) => parseInt(hex.slice(k, k + 2), 16));
  const land = channels(tokens.map.land);
  const mixed = channels(tokens.risk[level]).map((c, k) =>
    Math.round(c * opacity + (land[k] ?? 0) * (1 - opacity)),
  );
  return `#${mixed.map((c) => c.toString(16).padStart(2, '0')).join('')}`;
}

describe('heatmap field (risk colour at its field opacity, over the land)', () => {
  const fields = ORDER.map(drawnField);

  test('Low is a tint: at most 1.6:1 against the land', () => {
    expect(contrastRatio(drawnField('low'), tokens.map.land)).toBeLessThanOrEqual(1.6);
  });

  test('contrast against the land rises strictly, Low to No Travel', () => {
    const ratios = fields.map((hex) => contrastRatio(hex, tokens.map.land));
    ratios.slice(1).forEach((ratio, i) => {
      expect(ratio, `${ORDER[i]} → ${ORDER[i + 1]}`).toBeGreaterThan(ratios[i] ?? ratio);
    });
  });

  test('neighbouring levels are at least 0.10 OKLab apart', () => {
    const seen = fields.map(hexToLinear);
    seen.slice(1).forEach((colour, i) => {
      expect(
        deltaE(seen[i] ?? colour, colour),
        `${ORDER[i]} vs ${ORDER[i + 1]}`,
      ).toBeGreaterThanOrEqual(MIN_DELTA_E);
    });
  });
});

describe('text and control colours', () => {
  test.each(['text', 'textMuted', 'accent', 'danger'] as const)(
    '%s is at least 4.5:1 on every panel background',
    (name) => {
      for (const background of Object.values(TEXT_BACKGROUNDS)) {
        expect(contrastRatio(tokens.color[name], background)).toBeGreaterThanOrEqual(4.5);
      }
    },
  );

  test('text on the accent and on hover is at least 4.5:1', () => {
    expect(contrastRatio(tokens.color.onAccent, tokens.color.accent)).toBeGreaterThanOrEqual(4.5);
    expect(contrastRatio(tokens.color.onAccent, tokens.color.accentHover)).toBeGreaterThanOrEqual(
      4.5,
    );
  });

  test('map labels are at least 4.5:1 on the land they sit on', () => {
    for (const label of [tokens.map.label, tokens.map.labelStrong]) {
      expect(contrastRatio(label, tokens.map.land)).toBeGreaterThanOrEqual(4.5);
    }
  });

  test('focus ring and control outlines are at least 3:1 on panel and map', () => {
    const backgrounds = [...Object.values(TEXT_BACKGROUNDS), tokens.map.land];
    for (const background of backgrounds) {
      expect(contrastRatio(tokens.color.focus, background)).toBeGreaterThanOrEqual(3);
      expect(contrastRatio(tokens.color.borderControl, background)).toBeGreaterThanOrEqual(3);
    }
  });
});

describe('motion and type scale', () => {
  test('every transition is at most 200 ms', () => {
    for (const duration of Object.values(tokens.duration)) {
      expect(Number.parseFloat(duration)).toBeLessThanOrEqual(200);
    }
  });

  test('the panel uses at most four font sizes', () => {
    expect(Object.keys(tokens.fontSize).length).toBeLessThanOrEqual(4);
  });
});
