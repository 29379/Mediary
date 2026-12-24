// The guest page must load no main-app code (stage 44): starting at its entry, every module it
// imports (type-only imports are erased) is in src/guest/ or features/pick-party/play/, and no
// package of the main app (router, query cache, PWA) is used.
import { describe, expect, it } from 'vitest';

const SOURCES = import.meta.glob<string>('/src/**/*.{ts,tsx}', {
  query: '?raw',
  import: 'default',
  eager: true,
});
const ALLOWED_DIRS = ['/src/guest/', '/src/features/pick-party/play/'];
// @dnd-kit/core: the tier drag, shared with Tier lists (beta round, global observation 1).
const ALLOWED_PACKAGES = new Set([
  'react',
  'react-dom/client',
  'react/jsx-runtime',
  '@dnd-kit/core',
]);
const IMPORT = /^\s*import\s+(type\s+)?(?:[^'"]*?\s+from\s+)?['"]([^'"]+)['"]/gm;

function resolve(from: string, spec: string): string {
  const parts = from.split('/').slice(0, -1);
  for (const part of spec.split('/')) {
    if (part === '..') parts.pop();
    else if (part !== '.') parts.push(part);
  }
  return parts.join('/');
}

function guestModules(): { modules: Set<string>; packages: Set<string> } {
  const modules = new Set<string>();
  const packages = new Set<string>();
  const queue = ['/src/guest/main.tsx'];
  while (queue.length > 0) {
    const file = queue.pop() ?? '';
    if (modules.has(file)) continue;
    modules.add(file);
    const text = SOURCES[file];
    if (text === undefined) throw new Error(`missing source ${file}`);
    for (const match of text.matchAll(IMPORT)) {
      const [, typeOnly, spec = ''] = match;
      if (typeOnly) continue;
      if (spec.startsWith('.')) {
        if (!spec.endsWith('.css')) queue.push(resolve(file, spec));
      } else {
        packages.add(spec);
      }
    }
  }
  return { modules, packages };
}

describe('the guest bundle', () => {
  it('imports only the guest folder and the shared round screens', () => {
    const { modules, packages } = guestModules();
    expect(modules.size).toBeGreaterThan(5);
    for (const module of modules) {
      expect(
        ALLOWED_DIRS.some((dir) => module.startsWith(dir)),
        module,
      ).toBe(true);
    }
    for (const name of packages) {
      expect(ALLOWED_PACKAGES.has(name), name).toBe(true);
    }
  });

  it('registers no service worker', () => {
    const { modules } = guestModules();
    for (const module of modules) {
      expect(SOURCES[module]).not.toMatch(/serviceWorker|pwa-register/);
    }
  });
});
