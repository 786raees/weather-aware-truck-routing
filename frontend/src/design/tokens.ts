/**
 * The single design-token source (rule.md section 9). CSS reads these as custom properties
 * from `virtual:tokens.css` (`tokens.risk.noTravel` becomes `--risk-no-travel`); map and
 * WebGL code import this module directly. `tokens.a11y.test.ts` checks the contrast and
 * colour-vision rules (ARCHITECTURE 5.4), so change a colour only with that test green.
 */
export const tokens = {
  color: {
    // Low-saturation cool neutrals: risk is the only saturated colour on screen (PRD 4.4).
    bg: '#eceef1',
    surface: '#ffffff',
    surfaceMuted: '#f4f5f7',
    border: '#e1e4e8',
    // Outlines that identify a control: at least 3:1 on every surface (WCAG 1.4.11).
    borderControl: '#7b8490',
    text: '#161b22',
    textMuted: '#4e5763',
    textDisabled: '#6b737e',
    accent: '#2b5a85',
    accentHover: '#1f4568',
    onAccent: '#ffffff',
    focus: '#2b5a85',
    scrim: 'rgb(22 27 34 / 0.32)',
  },
  // Paint overrides for the OpenFreeMap Positron basemap (src/design/basemap.ts).
  map: {
    land: '#f8f8f6',
    landAlt: '#f3f4f1',
    water: '#dde3e8',
    road: '#ffffff',
    roadCasing: '#dcdfe3',
    roadMinor: '#e8eaec',
    boundary: '#b4bac2',
    label: '#6b727c',
    labelStrong: '#4e5763',
    labelHalo: '#f8f8f6',
  },
  // Ordered Low → No Travel: hue runs amber → red → wine → navy. OKLCH lightness drops at
  // least 0.12 Low → Moderate → High, then at least 0.06 for each of the last two steps, so
  // the order survives greyscale and every colour-vision type. OKLCH chroma stays >= 0.11, so no level reads as
  // black. UNKNOWN is a neutral grey (drawn with a hatch and "?").
  risk: {
    low: '#b46d0f',
    moderate: '#973e16',
    high: '#740604',
    severe: '#4a002a',
    noTravel: '#010055',
    unknown: '#71777d',
  },
  space: {
    1: '4px',
    2: '8px',
    3: '12px',
    4: '16px',
    5: '20px',
    6: '24px',
    8: '32px',
    10: '40px',
  },
  radius: { sm: '4px', md: '6px', lg: '10px', pill: '999px' },
  font: {
    sans: "'Inter Variable', Inter, system-ui, -apple-system, 'Segoe UI', Roboto, sans-serif",
  },
  // At most four sizes in the panel (PRD 4.4).
  fontSize: { xs: '0.75rem', sm: '0.875rem', md: '1rem', lg: '1.25rem' },
  fontWeight: { regular: 400, medium: 500, semibold: 600 },
  lineHeight: { tight: 1.25, base: 1.5 },
  letterSpacing: { tight: '-0.011em', caps: '0.06em' },
  shadow: {
    panel: '0 1px 2px rgb(22 27 34 / 0.06), 0 8px 24px rgb(22 27 34 / 0.10)',
    sheet: '0 -1px 0 rgb(22 27 34 / 0.06), 0 -8px 24px rgb(22 27 34 / 0.12)',
    raised: '0 1px 2px rgb(22 27 34 / 0.08), 0 2px 8px rgb(22 27 34 / 0.08)',
  },
  // mapLoading is inside the map region, just above MapLibre's own controls (z-index 2).
  z: { map: 0, mapLoading: 3, timeline: 10, panel: 20, sheet: 30, notice: 40, skipLink: 50 },
  // Motion stays under 200 ms; tokens-plugin sets every duration to 0s under
  // prefers-reduced-motion, so transitions built from these tokens switch off with it.
  duration: { fast: '120ms', base: '180ms' },
  easing: {
    standard: 'cubic-bezier(0.2, 0, 0, 1)',
    exit: 'cubic-bezier(0.3, 0, 1, 1)',
  },
  // An indeterminate progress loop; replaced by a static bar under reduced motion.
  loop: { indeterminate: '1100ms' },
  focusRing: { width: '2px', offset: '2px' },
  borderWidth: { hairline: '1px', strong: '2px' },
  size: {
    target: '44px',
    icon: '20px',
    panel: '400px',
    panelTablet: '380px',
    timeline: '64px',
    // The mobile sheet's resting height; capped so short screens keep most of the map.
    sheetPeek: 'min(240px, 34dvh)',
    sheetTopGap: '48px',
    header: '56px',
    // Line length of the empty state's value statement.
    statement: '30ch',
    // Reading width of a map notice: a blocking card, and the smaller corner banner.
    notice: '26rem',
    noticeBanner: '22rem',
  },
  breakpoint: { tablet: 768, desktop: 1280 },
} as const;

export type RiskLevel = keyof typeof tokens.risk;
