/**
 * The single design-token source (rule.md section 9). CSS reads these as custom properties
 * from `virtual:tokens.css`; map and WebGL code import this module directly.
 * Values are a stub: STORY-12 sets the final palette and checks its contrast.
 */
export const tokens = {
  color: {
    bg: '#f6f7f9',
    surface: '#ffffff',
    border: '#d8dde5',
    text: '#151a22',
    textMuted: '#566070',
    accent: '#1f5bd6',
    focus: '#1f5bd6',
  },
  risk: {
    low: '#f3e7a6',
    moderate: '#f2b45c',
    high: '#df7435',
    severe: '#b5303b',
    noTravel: '#56184d',
    unknown: '#8b9099',
  },
  space: { 1: '4px', 2: '8px', 3: '12px', 4: '16px', 6: '24px', 8: '32px' },
  radius: { sm: '4px', md: '8px', lg: '12px' },
  font: { sans: "Inter, system-ui, -apple-system, 'Segoe UI', sans-serif" },
  fontSize: { sm: '0.8125rem', md: '0.9375rem', lg: '1.125rem', xl: '1.5rem' },
  shadow: { panel: '0 1px 2px rgb(21 26 34 / 0.08), 0 4px 16px rgb(21 26 34 / 0.08)' },
  z: { map: 0, panel: 10, overlay: 20, toast: 30 },
  duration: { fast: '120ms', base: '180ms' },
  easing: { standard: 'cubic-bezier(0.2, 0, 0, 1)' },
} as const;
