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
// ARCHITECTURE 5.4: each step darkens by at least 12 OKLCH lightness points.
const MIN_LIGHTNESS_STEP = 0.12;

// The backgrounds risk colour is drawn on: the panel, and the basemap land a route runs
// over. Water is left out: routes cross it only on bridges, where the casing line separates.
const RISK_BACKGROUNDS = {
  surface: tokens.color.surface,
  land: tokens.map.land,
  landAlt: tokens.map.landAlt,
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

  test('darkens by at least 12 OKLCH lightness points per level, Low to No Travel', () => {
    ORDER.slice(1).forEach((level, i) => {
      const previous = ORDER[i] ?? level;
      const step = lightness(tokens.risk[previous]) - lightness(tokens.risk[level]);
      expect(step, `${previous} → ${level}`).toBeGreaterThanOrEqual(MIN_LIGHTNESS_STEP);
    });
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

describe('text and control colours', () => {
  test.each(['text', 'textMuted', 'accent'] as const)(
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
