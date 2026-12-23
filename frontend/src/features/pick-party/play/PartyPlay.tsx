import type { ReactNode } from 'react';

import { ResultView } from './ResultView.tsx';
import { SwipeScreen } from './SwipeScreen.tsx';
import { TierScreen } from './TierScreen.tsx';
import type { PartyActions, PartyState } from './types.ts';

/** The round on screen for one side: SWIPE, TIERS, the result, or "no match". */
export function PartyPlay({
  state,
  actions,
  onState,
  noMatch,
  afterResult,
}: {
  state: PartyState;
  actions: PartyActions;
  onState: (state: PartyState) => void;
  noMatch: ReactNode;
  afterResult?: ReactNode;
}) {
  switch (state.phase) {
    case 'swipe':
      return <SwipeScreen key={state.round} state={state} actions={actions} onState={onState} />;
    case 'tiers':
      return <TierScreen state={state} actions={actions} onState={onState} />;
    case 'result':
      return (
        <>
          <ResultView state={state} pngUrl={actions.pngUrl} />
          {afterResult}
        </>
      );
    case 'no_match':
      return (
        <section className="pp-no-match">
          <h2>No match</h2>
          <p className="pp-muted">Nothing got a yes from both of you.</p>
          {noMatch}
        </section>
      );
  }
}
