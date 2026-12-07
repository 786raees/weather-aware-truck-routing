import { describe, expect, test } from 'vitest';
import { tokens } from '../src/design/tokens.ts';
import { loadTokens, reducedMotionCss, resolveTokensId, tokensToCss } from './tokens-plugin.ts';

describe('tokensToCss', () => {
  test('flattens nested keys into kebab-case custom properties', () => {
    expect(tokensToCss({ color: { textMuted: 'gray' }, space: { 2: '8px' } })).toBe(
      ':root {\n  --color-text-muted: gray;\n  --space-2: 8px;\n}\n',
    );
  });
});

describe('reducedMotionCss', () => {
  test('sets every duration to 0s under prefers-reduced-motion', () => {
    expect(reducedMotionCss({ fast: '120ms', slowFade: '300ms' })).toBe(
      '@media (prefers-reduced-motion: reduce) {\n  :root {\n' +
        '    --duration-fast: 0s;\n    --duration-slow-fade: 0s;\n  }\n}\n',
    );
  });
});

describe('virtual:tokens.css', () => {
  test('resolves only the virtual id', () => {
    const resolved = resolveTokensId('virtual:tokens.css');
    expect(resolved).toBe('\0virtual:tokens.css');
    expect(resolveTokensId('./other.css')).toBeUndefined();
    expect(loadTokens('./other.css')).toBeUndefined();
  });

  test('emits every risk level from the tokens module', () => {
    const css = loadTokens(resolveTokensId('virtual:tokens.css') ?? '');
    expect(css).toContain(`--risk-no-travel: ${tokens.risk.noTravel};`);
    expect(css).toContain(`--risk-unknown: ${tokens.risk.unknown};`);
    expect(css).toContain(`--color-focus: ${tokens.color.focus};`);
    expect(css).toContain('--duration-base: 0s;');
  });
});
