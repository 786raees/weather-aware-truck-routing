// @vitest-environment node
import { spawnSync } from 'node:child_process';
import { randomBytes } from 'node:crypto';
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';
import { describe, expect, test } from 'vitest';
import { checkBundle, checkLazy, formatLazy, formatReport, initialFiles } from './check-bundle.mjs';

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

// Exact gzip sizes in bytes; index + css = 12,000, so vendor decides the initial total.
const sizes = (vendorBytes) => ({
  'assets/index.js': 10_000,
  'assets/index.css': 2_000,
  'assets/vendor.js': vendorBytes,
  'assets/map.js': 400_000,
});
const run = (vendorBytes) => {
  const table = sizes(vendorBytes);
  return checkBundle(manifest, (file) => table[file]);
};

describe('check-bundle', () => {
  test('initial files follow static imports but not dynamic ones', () => {
    expect([...initialFiles(manifest)].sort()).toEqual([
      'assets/index.css',
      'assets/index.js',
      'assets/vendor.js',
    ]);
  });

  test('exactly 250,000 bytes passes, even with a large lazy chunk', () => {
    const result = run(238_000);
    expect(result.initialBytes).toBe(250_000);
    expect(result.ok).toBe(true);
  });

  test('250,001 bytes fails', () => {
    const result = run(238_001);
    expect(result.initialBytes).toBe(250_001);
    expect(result.ok).toBe(false);
    expect(formatReport(result)).toContain('OVER BUDGET');
  });

  test('reports every chunk with its gzip size', () => {
    const report = formatReport(run(100_000));
    for (const file of Object.keys(sizes(0))) expect(report).toContain(file);
    expect(report).toMatch(/lazy\s+400\.0 KB {2}assets\/map\.js/);
  });

  test('the CLI exits 1 when a real build is over budget', () => {
    const dist = mkdtempSync(join(tmpdir(), 'check-bundle-'));
    try {
      mkdirSync(join(dist, '.vite'));
      mkdirSync(join(dist, 'assets'));
      writeFileSync(
        join(dist, '.vite', 'manifest.json'),
        JSON.stringify({ 'index.html': { file: 'assets/index.js', isEntry: true } }),
      );
      // Random bytes do not compress, so gzip keeps them above the 250,000-byte budget.
      writeFileSync(join(dist, 'assets', 'index.js'), randomBytes(260_000));
      const script = fileURLToPath(new URL('./check-bundle.mjs', import.meta.url));

      const cli = spawnSync(process.execPath, [script, dist], { encoding: 'utf8' });

      expect(cli.status).toBe(1);
      expect(cli.stdout).toContain('OVER BUDGET');
      expect(cli.stdout).toContain('assets/index.js');
    } finally {
      rmSync(dist, { recursive: true, force: true });
    }
    // Spawns Node: on a loaded machine the start-up alone can pass the default 5 s.
  }, 20_000);

  test('the CLI exits 1 when --lazy names a package in the initial load', () => {
    const dist = mkdtempSync(join(tmpdir(), 'check-bundle-'));
    try {
      mkdirSync(join(dist, '.vite'));
      mkdirSync(join(dist, 'assets'));
      writeFileSync(join(dist, '.vite', 'manifest.json'), JSON.stringify(EAGER));
      for (const file of ['index.js', 'maplibre-gl-1.js'])
        writeFileSync(join(dist, 'assets', file), 'x');
      const script = fileURLToPath(new URL('./check-bundle.mjs', import.meta.url));

      const cli = spawnSync(process.execPath, [script, dist, '--lazy', 'maplibre-gl'], {
        encoding: 'utf8',
      });

      expect(cli.status).toBe(1);
      expect(cli.stdout).toContain(
        'maplibre-gl: in the initial load (assets/maplibre-gl-1.js): FAIL',
      );
    } finally {
      rmSync(dist, { recursive: true, force: true });
    }
    // Spawns Node: on a loaded machine the start-up alone can pass the default 5 s.
  }, 20_000);
});

const MAPLIBRE = 'node_modules/maplibre-gl/dist/maplibre-gl.mjs';
// Imported statically, the library becomes a shared chunk the entry loads up front.
const EAGER = {
  'index.html': { file: 'assets/index.js', isEntry: true, imports: ['_maplibre-gl-1.js'] },
  '_maplibre-gl-1.js': { file: 'assets/maplibre-gl-1.js', name: 'maplibre-gl' },
};

describe('check-bundle --lazy', () => {
  test('passes when the package is a dynamic import and nothing of it loads up front', () => {
    const result = checkLazy(
      {
        'index.html': { file: 'assets/index.js', isEntry: true, dynamicImports: [MAPLIBRE] },
        [MAPLIBRE]: { file: 'assets/maplibre-gl-1.js', name: 'maplibre-gl', isDynamicEntry: true },
        'node_modules/maplibre-gl/dist/maplibre-gl.css': { file: 'assets/maplibre-gl-1.css' },
      },
      'maplibre-gl',
    );
    expect(result.ok).toBe(true);
    expect(formatLazy(result)).toBe('maplibre-gl: lazy only (assets/maplibre-gl-1.js): OK');
  });

  test('fails when a static import puts the package in the initial load', () => {
    const result = checkLazy(EAGER, 'maplibre-gl');
    expect(result.ok).toBe(false);
    expect(result.eager).toEqual(['assets/maplibre-gl-1.js']);
  });

  test('fails when the package has no chunk of its own, e.g. bundled into the entry', () => {
    const result = checkLazy(
      {
        'index.html': { file: 'assets/index.js', isEntry: true },
        'node_modules/maplibre-gl/dist/maplibre-gl-worker.mjs': { file: 'assets/worker.mjs' },
      },
      'maplibre-gl',
    );
    expect(result.ok).toBe(false);
    expect(formatLazy(result)).toBe('maplibre-gl: no dynamically imported maplibre-gl chunk: FAIL');
  });
});
