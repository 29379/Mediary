import { TIER_COLOURS, type PartyCard, type PartyState } from './types.ts';

/** The JOINT TIER LIST in the tier-list look, with "Save PNG". */
export function ResultView({ state, pngUrl }: { state: PartyState; pngUrl: string }) {
  const cards = new Map(state.cards.map((card) => [card.id, card]));
  const rows = (state.result ?? []).filter((row) => row.items.length > 0);
  return (
    <section className="pp-result" aria-label="Joint tier list">
      <h2>Joint tier list</h2>
      <div className="pp-board">
        {rows.map((row) => (
          <div key={row.tier} className="pp-row">
            <span className="pp-row-label" style={{ background: TIER_COLOURS[row.tier] }}>
              {row.tier}
            </span>
            <ul className="pp-row-tiles" aria-label={`Tier ${row.tier}`}>
              {row.items
                .map((id) => cards.get(id))
                .filter((card): card is PartyCard => card !== undefined)
                .map((card) => (
                  <li key={card.id} className="pp-tile">
                    <img src={card.image_url} alt="" />
                    <span className="pp-tile-title">{card.title}</span>
                  </li>
                ))}
            </ul>
          </div>
        ))}
      </div>
      <a className="pp-button" href={pngUrl} download="pick-party.png">
        Save PNG
      </a>
    </section>
  );
}
