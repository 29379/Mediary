import { NavLink, Outlet } from 'react-router';

import { useTheme } from '../shared/theme/theme.ts';
import { useIsPhone } from '../shared/ui/useMediaQuery.ts';
import { PHONE_TABS, SIDEBAR_ITEMS, type NavItem } from './navigation.ts';
import './Shell.css';

function NavLinks({ items, className }: { items: readonly NavItem[]; className: string }) {
  return items.map((item) => (
    <NavLink key={item.to} to={item.to} className={className}>
      <span className="nav-icon" aria-hidden="true">
        {item.icon}
      </span>
      <span>{item.label}</span>
    </NavLink>
  ));
}

export function ThemeToggle() {
  const { theme, toggle } = useTheme();
  const next = theme === 'dark' ? 'light' : 'dark';
  return (
    <button
      type="button"
      className="theme-toggle"
      onClick={toggle}
      aria-label={`Switch to ${next} theme`}
    >
      {theme === 'dark' ? '☀' : '☾'}
    </button>
  );
}

/** The app frame: a left sidebar on desktop, bottom tabs on the phone. */
export function Shell() {
  const isPhone = useIsPhone();
  return (
    <div className={isPhone ? 'shell shell-phone' : 'shell'}>
      {isPhone ? (
        <header className="phone-header">
          <span className="brand">Mediary</span>
          <ThemeToggle />
        </header>
      ) : (
        <aside className="sidebar">
          <div className="sidebar-top">
            <span className="brand">Mediary</span>
            <ThemeToggle />
          </div>
          <nav aria-label="Main" className="sidebar-nav">
            <NavLinks items={SIDEBAR_ITEMS} className="sidebar-link" />
          </nav>
        </aside>
      )}
      <main className="content">
        <Outlet />
      </main>
      {isPhone && (
        <nav aria-label="Main" className="bottom-tabs">
          <NavLinks items={PHONE_TABS} className="bottom-tab" />
        </nav>
      )}
    </div>
  );
}
