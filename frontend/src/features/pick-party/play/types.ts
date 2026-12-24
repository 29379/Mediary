// PICK PARTY shapes shared by the owner page and the guest page. Type-only imports: nothing of
// the main app ends up in the guest bundle.
import type { components } from '../../../shared/api/schema.ts';

type Schemas = components['schemas'];

export type OwnerPartyState = Schemas['OwnerPartyStateOut'];
/** What either side sees (the owner's state has more fields). */
export type PartyState = Omit<
  OwnerPartyState,
  'party_id' | 'guest_url' | 'entry_ids' | 'new_works' | 'seconds_left'
>;
export type PartyCard = Schemas['PartyCardOut'];
export type PartyProgress = Schemas['PartyProgressOut'];
export type ResultRow = Schemas['PartyResultRowOut'];
export type Phase = Schemas['Phase'];
export type Tier = Schemas['Tier'];
export type Vote = Schemas['Vote'];

export const TIERS: readonly Tier[] = ['S', 'A', 'B', 'C', 'D'];

/** The tier colours of the JOINT TIER LIST (as pick_party.toml [result] for the PNG). */
export const TIER_COLOURS: Readonly<Record<Tier, string>> = {
  S: '#ff7f7f',
  A: '#ffbf7f',
  B: '#ffdf7f',
  C: '#ffff7f',
  D: '#bfff7f',
};

/** The actions a side can take; the owner and the guest each implement them over their API. */
export interface PartyActions {
  vote(itemId: string, vote: Vote | null): Promise<PartyState>;
  placeTiers(tiers: Partial<Record<string, Tier>>, done: boolean): Promise<PartyState>;
  /** Where "Save PNG" downloads the result from. */
  readonly pngUrl: string;
}
