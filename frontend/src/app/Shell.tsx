import { NavLink, Outlet } from 'react-router';

import { useTheme } from '../shared/theme/theme.ts';
import { useReturnPoint } from '../shared/ui/returnPoint.ts';
import { useIsPhone } from '../shared/ui/useMediaQuery.ts';
import { NAV_SECTIONS, PHONE_TABS, SIDEBAR_ITEMS, type NavItem } from './navigation.ts';
import { useScrollMemory } from './scrollMemory.ts';
import { useSectionMemory } from './sectionMemory.ts';
import './Shell.css';

function NavLinks({
  items,
  className,
  target,
}: {
  items: readonly NavItem[];
  className: string;
  target: (item: NavItem) => string;
}) {
  return items.map((item) => (
    <NavLink key={item.to} to={target(item)} className={className}>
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
  const target = useSectionMemory(NAV_SECTIONS);
  useScrollMemory();
  useReturnPoint();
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
            <NavLinks items={SIDEBAR_ITEMS} className="sidebar-link" target={target} />
          </nav>
        </aside>
      )}
      <main className="content">
        <Outlet />
      </main>
      {isPhone && (
        <nav aria-label="Main" className="bottom-tabs">
          <NavLinks items={PHONE_TABS} className="bottom-tab" target={target} />
        </nav>
      )}
    </div>
  );
}
