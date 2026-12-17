import { Link } from 'react-router';

import { MORE_ITEMS } from './navigation.ts';

export function PlaceholderPage({ title }: { title: string }) {
  return (
    <section className="page">
      <h1>{title}</h1>
      <p className="muted">This page arrives in a later stage.</p>
    </section>
  );
}

/** The phone's "More" tab: the sidebar pages that have no tab of their own. */
export function MorePage() {
  return (
    <section className="page">
      <h1>More</h1>
      <ul className="more-list">
        {MORE_ITEMS.map((item) => (
          <li key={item.to}>
            <Link to={item.to}>
              <span aria-hidden="true">{item.icon}</span> {item.label}
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}

export function NotFoundPage() {
  return (
    <section className="page">
      <h1>Not found</h1>
      <p>
        <Link to="/library">Back to the library</Link>
      </p>
    </section>
  );
}
