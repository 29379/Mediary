// The owner's PICK PARTY API (`/api/pick-party`, stage 43).
import { useQuery } from '@tanstack/react-query';

import { apiRequest, type Medium, type Schemas } from '../../shared/api/client.ts';
import { PICK_PARTY_KEY } from '../../shared/api/queryKeys.ts';
import type { PartyActions, PartyState, Tier, Vote } from './play/types.ts';
import type { OwnerPartyState } from './play/types.ts';

export type PartyCandidate = Schemas['PartyCandidateOut'];
export type PartyNewWorkIn = Schemas['PartyNewWorkIn'];
export type PartySetupIn = Schemas['PartySetupIn'];
export type PartyFinish = Schemas['PartyFinishOut'];
export type LiveParty = Schemas['LivePartyOut'];

/** The parties still in server memory: after a reload the owner resumes one (K.37). */
export function useLiveParties(enabled: boolean) {
  return useQuery({
    queryKey: [PICK_PARTY_KEY, 'live'],
    queryFn: ({ signal }) => apiRequest('get', '/api/pick-party', { signal }),
    enabled,
  });
}

export function useCandidates(medium: Medium) {
  return useQuery({
    queryKey: [PICK_PARTY_KEY, 'candidates', medium],
    queryFn: ({ signal }) =>
      apiRequest('get', '/api/pick-party/candidates', { query: { medium }, signal }),
  });
}

export function createParty(medium: Medium, setup: PartySetupIn): Promise<OwnerPartyState> {
  return apiRequest('post', '/api/pick-party', { body: { medium, ...setup } });
}

export function loadParty(partyId: string): Promise<OwnerPartyState> {
  return apiRequest('get', '/api/pick-party/{party_id}', { params: { party_id: partyId } });
}

export function restartParty(partyId: string, setup: PartySetupIn): Promise<OwnerPartyState> {
  return apiRequest('post', '/api/pick-party/{party_id}/restart', {
    params: { party_id: partyId },
    body: setup,
  });
}

export function releaseSeat(partyId: string): Promise<OwnerPartyState> {
  return apiRequest('post', '/api/pick-party/{party_id}/release-seat', {
    params: { party_id: partyId },
  });
}

export function finishParty(partyId: string): Promise<PartyFinish> {
  return apiRequest('post', '/api/pick-party/{party_id}/finish', {
    params: { party_id: partyId },
  });
}

export function endParty(partyId: string): Promise<void> {
  return apiRequest('delete', '/api/pick-party/{party_id}', { params: { party_id: partyId } });
}

export function qrUrl(partyId: string): string {
  return `/api/pick-party/${encodeURIComponent(partyId)}/qr.svg`;
}

/** The owner's side of a round. */
export function ownerActions(partyId: string): PartyActions {
  const params = { party_id: partyId };
  return {
    vote: (itemId: string, vote: Vote | null): Promise<PartyState> =>
      apiRequest('post', '/api/pick-party/{party_id}/vote', {
        params,
        body: { item_id: itemId, vote },
      }),
    placeTiers: (tiers: Partial<Record<string, Tier>>, done: boolean): Promise<PartyState> =>
      apiRequest('post', '/api/pick-party/{party_id}/tiers', {
        params,
        body: { tiers: tiers as Record<string, Tier>, done },
      }),
    pngUrl: `/api/pick-party/${encodeURIComponent(partyId)}/result.png`,
  };
}
