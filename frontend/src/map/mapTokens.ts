/**
 * Map values the shared tokens module does not define yet.
 * TODO(STORY-12): move these into src/design/tokens.ts and import them from there.
 */
export const mapTokens = {
  /** Heatmap field opacity over the muted basemap. */
  heatOpacity: 0.62,
  /** Half-width, in lattice cells, of the colour transition around the midline between two
   * nodes. The rest of each node's cell shows its exact level colour (FR-19). */
  heatBlendHalfWidth: 0.2,
  /** Heatmap hour cross-fade (PRD §4.4: at most 150 ms). */
  heatFadeMs: 150,
  /** UNKNOWN/no-data hatch: stripe period and stripe width in CSS pixels, and the alpha of
   * the gaps between stripes, so the area still reads as covered but not as a risk colour. */
  hatchPeriodPx: 7,
  hatchWidthPx: 2,
  hatchGapAlpha: 0.18,
  /** Placeholder route line on the dev harness (STORY-15 draws the real routes). */
  routeWidthPx: 3,
  routeCasingWidthPx: 6,
} as const;
