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
    // Field errors: a plain red that sits apart from the risk scale's dark crimson and plum.
    danger: '#b42318',
    scrim: 'rgb(22 27 34 / 0.32)',
  },
  // Paint overrides for the OpenFreeMap Positron basemap (src/map/basemap.ts).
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
    // The suggestion list's height cap: five suggestions and the list's padding fit under it.
    suggestionList: '18rem',
  },
  breakpoint: { tablet: 768, desktop: 1280 },
  // Numbers for what the map draws over the basemap (the heatmap field, its hatch and No
  // Travel marks, the harness route line, the camera fit): named here, not in map code.
  mapLayer: {
    /** Heatmap field opacity over the muted basemap, per level. The risk colours are dark
     * enough for lines and badges, so the opacity carries the order on the field: Low is a
     * tint (at most 1.6:1 on the land) and each worse level stands out more against the land,
     * with neighbours at least 0.10 OKLab apart (`tokens.a11y.test.ts`). Low at 0.28 keeps
     * a No Travel–Low blend over 25 RGB from Moderate. UNKNOWN's hatch sits mid-range. */
    heatOpacity: {
      low: 0.28,
      moderate: 0.45,
      high: 0.6,
      severe: 0.74,
      noTravel: 0.88,
      unknown: 0.62,
    },
    /** Half-width, in lattice cells, of the colour transition around the midline between two
     * nodes: wide enough that a lone node reads as a soft patch, not a block, at zoom 5–8.
     * Each cell's core (±0.17 cell) shows its node's exact level colour, and its centre half
     * stays within ΔE 5 of it (FR-19); 0.35 broke that with Low to High at 0.70–0.78 opacity. */
    heatBlendHalfWidth: 0.33,
    /** Heatmap hour cross-fade (PRD §4.4: at most 150 ms). */
    heatFadeMs: 150,
    /** UNKNOWN/no-data hatch: stripe period and stripe width in CSS pixels, and the alpha of
     * the gaps between stripes, so the area still reads as covered but not as a risk colour. */
    hatchPeriodPx: 7,
    hatchWidthPx: 2,
    hatchGapAlpha: 0.18,
    /** No Travel cells carry sparse round dots, so the worst level is not told by hue alone
     * (no legend repeats it): dot period and radius in CSS pixels, and how far a dot moves the
     * No Travel colour toward the surface colour. */
    noTravelMarkPeriodPx: 10,
    noTravelMarkRadiusPx: 1.5,
    noTravelMarkStrength: 0.3,
    /** Placeholder route line on the dev harness (STORY-15 draws the real routes): widths in
     * CSS pixels at `routeThinZoom` and below and at `routeFullZoom` and above, linear between.
     * At a whole-trip view a 60 mi corridor is a few pixels wide, so a full-width line and
     * casing would cover its field. */
    routeThinZoom: 3,
    routeFullZoom: 6,
    routeWidthPx: { thin: 1.5, full: 3 },
    routeCasingWidthPx: { thin: 3, full: 6 },
    /** Space kept between the fitted corridor and the map's edges, the floating panel or the
     * attribution. */
    fitPaddingPx: 48,
  },
} as const;

export type RiskLevel = keyof typeof tokens.risk;
