// Fails when the initial load (entry chunk + its static imports + their CSS) exceeds the
// gzip budget (rule.md section 10). Lazy chunks, such as the map library, are reported only.
// `--lazy <package>` also fails unless the package is its own dynamically imported chunk
// and none of its files load up front (`npm run check:bundle:harness`, STORY-11 AC 10).
import { readFileSync } from 'node:fs';
import { dirname, join } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
import { gzipSync } from 'node:zlib';

export const BUDGET_BYTES = 250 * 1000;

/** Files the browser loads before any dynamic import, from a Vite build manifest. */
export function initialFiles(manifest) {
  const files = new Set();
  const seen = new Set();
  const visit = (key) => {
    const chunk = manifest[key];
    if (!chunk || seen.has(key)) return;
    seen.add(key);
    files.add(chunk.file);
    for (const css of chunk.css ?? []) files.add(css);
    for (const imported of chunk.imports ?? []) visit(imported);
  };
  for (const [key, chunk] of Object.entries(manifest)) if (chunk.isEntry) visit(key);
  return files;
}

/** `gzipSize(file)` returns a file's gzip size in bytes; injected so tests are exact. */
export function checkBundle(manifest, gzipSize, budget = BUDGET_BYTES) {
  const initial = initialFiles(manifest);
  const all = new Set(Object.values(manifest).flatMap((c) => [c.file, ...(c.css ?? [])]));
  const chunks = [...all].map((file) => ({
    file,
    gzipBytes: gzipSize(file),
    initial: initial.has(file),
  }));
  const initialBytes = chunks.filter((c) => c.initial).reduce((sum, c) => sum + c.gzipBytes, 0);
  return { chunks, initialBytes, budget, ok: initialBytes <= budget };
}

/** Whether package `name` loads only through a dynamic import: one of its chunks is a
 * dynamic entry, and none of its files is in the initial load. */
export function checkLazy(manifest, name) {
  const initial = initialFiles(manifest);
  const chunks = Object.entries(manifest)
    .filter(([key, chunk]) => key.includes(`node_modules/${name}/`) || chunk.name === name)
    .map(([, chunk]) => chunk);
  const dynamic = chunks.filter((c) => c.isDynamicEntry).map((c) => c.file);
  const eager = chunks.map((c) => c.file).filter((file) => initial.has(file));
  return { name, dynamic, eager, ok: dynamic.length > 0 && eager.length === 0 };
}

export function formatLazy({ name, dynamic, eager }) {
  if (eager.length) return `${name}: in the initial load (${eager.join(', ')}): FAIL`;
  if (!dynamic.length) return `${name}: no dynamically imported ${name} chunk: FAIL`;
  return `${name}: lazy only (${dynamic.join(', ')}): OK`;
}

const kb = (bytes) => `${(bytes / 1000).toFixed(1)} KB`;

export function formatReport({ chunks, initialBytes, budget, ok }) {
  const rows = chunks.map(
    (c) => `${c.initial ? 'initial' : 'lazy   '}  ${kb(c.gzipBytes).padStart(10)}  ${c.file}`,
  );
  const verdict = ok ? 'OK' : 'OVER BUDGET';
  return [
    ...rows,
    `initial total ${kb(initialBytes)} gzip / budget ${kb(budget)}: ${verdict}`,
  ].join('\n');
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  // [dist] [--lazy <package>]; dist defaults to frontend/dist.
  const args = process.argv.slice(2);
  const at = args.indexOf('--lazy');
  const lazy = at >= 0 ? args.splice(at, 2)[1] : undefined;
  const dist = args[0] ?? join(dirname(fileURLToPath(import.meta.url)), '..', 'dist');
  const manifest = JSON.parse(readFileSync(join(dist, '.vite', 'manifest.json'), 'utf8'));
  const result = checkBundle(manifest, (file) => gzipSync(readFileSync(join(dist, file))).length);
  console.log(formatReport(result));
  const lazyResult = lazy === undefined ? { ok: true } : checkLazy(manifest, lazy);
  if (lazy !== undefined) console.log(formatLazy(lazyResult));
  process.exit(result.ok && lazyResult.ok ? 0 : 1);
}
