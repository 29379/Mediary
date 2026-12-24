import type { OwnerPartyState, PartyCard, PartyState } from '../play/types.ts';

export function card(id: string, title: string): PartyCard {
  return {
    id,
    title,
    polish_title: null,
    year: 2020,
    length: 12,
    length_unit: 'hours',
    genres: ['Puzzle'],
    description: `About ${title}.`,
    image_url: `/cards/${id}`,
  };
}

export const CARDS: PartyCard[] = [
  card('aaaaaaaaaaaa', 'Alpha'),
  card('bbbbbbbbbbbb', 'Beta'),
  card('cccccccccccc', 'Gamma'),
];

const progress = { swiped: 0, total: 3, tiers_placed: 0, tiers_total: 0, tiers_done: false };

export const SWIPE_STATE: PartyState = {
  phase: 'swipe',
  round: 1,
  medium: 'game',
  cards: CARDS,
  survivors: [],
  my_votes: {},
  my_tiers: {},
  me: progress,
  other: { ...progress, swiped: 2 },
  guest_joined: true,
  result: null,
};

export const TIERS_STATE: PartyState = {
  ...SWIPE_STATE,
  phase: 'tiers',
  survivors: ['aaaaaaaaaaaa', 'bbbbbbbbbbbb'],
  my_votes: { aaaaaaaaaaaa: 'yes', bbbbbbbbbbbb: 'yes', cccccccccccc: 'no' },
  me: { ...progress, swiped: 3, tiers_total: 2 },
  other: { ...progress, swiped: 3, tiers_total: 2, tiers_placed: 1 },
};

export const RESULT_STATE: PartyState = {
  ...TIERS_STATE,
  phase: 'result',
  result: [
    { tier: 'S', items: ['bbbbbbbbbbbb'] },
    { tier: 'A', items: [] },
    { tier: 'B', items: ['aaaaaaaaaaaa'] },
    { tier: 'C', items: [] },
    { tier: 'D', items: [] },
  ],
};

export function ownerState(state: PartyState, partyId = 'p-1'): OwnerPartyState {
  return {
    ...state,
    party_id: partyId,
    guest_url: 'https://pc.tail.ts.net:8443/p/TOKENTOKENTOKENTOKEN12/',
    entry_ids: ['e-1'],
    new_works: [],
    seconds_left: 600,
  };
}
