import { lengthLabel } from './format.ts';
import type { PartyCard } from './types.ts';

/** One card: cover, titles, year, LENGTH, genres and the short description. */
export function CardView({ card }: { card: PartyCard }) {
  const length = lengthLabel(card);
  const facts = [card.year?.toString(), length].filter(Boolean).join(' · ');
  return (
    <div className="pp-card-body">
      <img className="pp-card-image" src={card.image_url} alt="" draggable={false} />
      <div className="pp-card-text">
        <h2 className="pp-card-title">{card.title}</h2>
        {card.polish_title && card.polish_title !== card.title && (
          <p className="pp-muted">{card.polish_title}</p>
        )}
        {facts && <p className="pp-muted">{facts}</p>}
        {card.genres.length > 0 && <p className="pp-genres">{card.genres.join(' · ')}</p>}
        {card.description && <p className="pp-description">{card.description}</p>}
      </div>
    </div>
  );
}
