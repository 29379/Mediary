// Synthetic covers shaped by the generated schema types.
import type { CandidateOut, CoverOut } from '../../../shared/api/client.ts';

export function makeCover(overrides: Partial<CoverOut> = {}): CoverOut {
  const id = overrides.id ?? 'c-1';
  return {
    id,
    entry_id: 'e-1',
    source: 'steam',
    url: 'https://cdn.example/header.jpg',
    fetched_at: '2026-12-16T12:00:00',
    width: 1920,
    height: 1080,
    crop_box: [240, 0, 1680, 1080],
    method: 'saliency',
    score: 0.4,
    rejected: false,
    current: true,
    to_check: false,
    files: {
      full: `/api/covers/files/full/${id}.webp`,
      tile: `/api/covers/files/tile/${id}.webp`,
      thumb: `/api/covers/files/thumb/${id}.webp`,
    },
    original: `/api/covers/${id}/original`,
    ...overrides,
  };
}

export function makeCandidate(overrides: Partial<CandidateOut> = {}): CandidateOut {
  return {
    url: 'https://cdn.example/hero.jpg',
    source: 'steam',
    kind: 'hero',
    width: 1920,
    height: 620,
    tried: false,
    rejected: false,
    ...overrides,
  };
}
