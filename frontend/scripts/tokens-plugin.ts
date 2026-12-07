import type { Plugin } from 'vite';
import { tokens } from '../src/design/tokens.ts';

const VIRTUAL_ID = 'virtual:tokens.css';
const RESOLVED_ID = `\0${VIRTUAL_ID}`;

interface TokenTree {
  readonly [key: string]: string | number | TokenTree;
}

const kebab = (key: string): string => key.replace(/[A-Z]/g, (c) => `-${c.toLowerCase()}`);

/** `{ risk: { noTravel: 'x' } }` becomes `:root { --risk-no-travel: x; }`. */
export function tokensToCss(tree: TokenTree): string {
  const lines: string[] = [];
  const walk = (node: TokenTree, path: readonly string[]): void => {
    for (const [key, value] of Object.entries(node)) {
      const name = [...path, kebab(key)];
      if (typeof value === 'object') walk(value, name);
      else lines.push(`  --${name.join('-')}: ${value};`);
    }
  };
  walk(tree, []);
  return `:root {\n${lines.join('\n')}\n}\n`;
}

/** Zeroes every duration token under `prefers-reduced-motion: reduce` (rule.md section 11). */
export function reducedMotionCss(durations: Readonly<Record<string, string>>): string {
  const lines = Object.keys(durations).map((key) => `    --duration-${kebab(key)}: 0s;`);
  return `@media (prefers-reduced-motion: reduce) {\n  :root {\n${lines.join('\n')}\n  }\n}\n`;
}

export const resolveTokensId = (id: string): string | undefined =>
  id === VIRTUAL_ID ? RESOLVED_ID : undefined;

export const loadTokens = (id: string): string | undefined =>
  id === RESOLVED_ID ? tokensToCss(tokens) + reducedMotionCss(tokens.duration) : undefined;

/** Serves `virtual:tokens.css` generated from `src/design/tokens.ts`. */
export function tokensPlugin(): Plugin {
  return { name: 'truckwx-tokens', resolveId: resolveTokensId, load: loadTokens };
}
