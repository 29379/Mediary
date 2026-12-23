// The guest's side of a party: relative URLs under /p/{token}/ (the page's own folder), the
// seat cookie travels by itself (same origin).
import type { PartyActions, PartyState, Tier, Vote } from '../features/pick-party/play/types.ts';

export class GuestError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.status = status;
  }
}

async function call(path: string, body?: unknown): Promise<PartyState> {
  const response = await fetch(path, {
    method: body === undefined ? 'GET' : 'POST',
    headers:
      body === undefined
        ? { Accept: 'application/json' }
        : { Accept: 'application/json', 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
    credentials: 'same-origin',
    cache: 'no-store',
  });
  if (!response.ok) {
    throw new GuestError(response.status, (await response.text()) || response.statusText);
  }
  return (await response.json()) as PartyState;
}

export function loadState(): Promise<PartyState> {
  return call('state');
}

export const guestActions: PartyActions = {
  vote: (itemId: string, vote: Vote | null) => call('vote', { item_id: itemId, vote }),
  placeTiers: (tiers: Partial<Record<string, Tier>>, done: boolean) =>
    call('tiers', { tiers, done }),
  pngUrl: 'result.png',
};
