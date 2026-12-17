import { vi } from 'vitest';

/** Stubs `window.matchMedia` so max-width queries match a viewport of `width` pixels. */
export function stubViewport(width: number): void {
  vi.stubGlobal('matchMedia', (query: string): MediaQueryList => {
    const maxWidth = /max-width:\s*(\d+)px/.exec(query);
    const matches = maxWidth?.[1] !== undefined && width <= Number(maxWidth[1]);
    return {
      matches,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(() => true),
    };
  });
}
