import { randomBytes } from 'node:crypto';
import { describe, expect, test } from 'vitest';
import { checkBundle, formatReport, initialFiles } from './check-bundle.mjs';

const manifest = {
  'index.html': {
    file: 'assets/index.js',
    isEntry: true,
    imports: ['_vendor.js'],
    dynamicImports: ['src/map.tsx'],
    css: ['assets/index.css'],
  },
  '_vendor.js': { file: 'assets/vendor.js' },
  'src/map.tsx': { file: 'assets/map.js', isDynamicEntry: true, imports: ['_vendor.js'] },
};

// Random bytes do not compress, so gzip size is about the raw size.
const files = (vendorBytes) => ({
  'assets/index.js': randomBytes(10_000),
  'assets/index.css': randomBytes(2_000),
  'assets/vendor.js': randomBytes(vendorBytes),
  'assets/map.js': randomBytes(400_000),
});

describe('check-bundle', () => {
  test('initial files follow static imports but not dynamic ones', () => {
    expect([...initialFiles(manifest)].sort()).toEqual([
      'assets/index.css',
      'assets/index.js',
      'assets/vendor.js',
    ]);
  });

  test('passes under budget even with a large lazy chunk', () => {
    const bytes = files(100_000);
    const result = checkBundle(manifest, (f) => bytes[f]);
    expect(result.ok).toBe(true);
    expect(result.initialBytes).toBeLessThan(250_000);
  });

  test('fails when the initial chunks exceed 250 KB gzip', () => {
    const bytes = files(260_000);
    const result = checkBundle(manifest, (f) => bytes[f]);
    expect(result.ok).toBe(false);
    expect(formatReport(result)).toContain('OVER BUDGET');
  });

  test('reports every chunk with its gzip size', () => {
    const bytes = files(100_000);
    const report = formatReport(checkBundle(manifest, (f) => bytes[f]));
    for (const file of Object.keys(bytes)) expect(report).toContain(file);
    expect(report).toMatch(/lazy\s+\d+\.\d KB {2}assets\/map\.js/);
  });
});
