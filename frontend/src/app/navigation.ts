// Navigation targets (README §11). Pages without a stage yet show a placeholder.
export interface NavItem {
  readonly to: string;
  readonly label: string;
  readonly icon: string;
}

export const SIDEBAR_ITEMS: readonly NavItem[] = [
  { to: '/library', label: 'Library', icon: '▤' },
  { to: '/dashboards', label: 'Dashboards', icon: '◔' },
  { to: '/tier-lists', label: 'Tier lists', icon: '≡' },
  { to: '/wanted', label: 'Wanted', icon: '★' },
  { to: '/covers/to-check', label: 'Covers to check', icon: '⚑' },
  { to: '/side-datasets', label: 'Side datasets', icon: '◫' },
  { to: '/friends', label: 'Friends', icon: '☺' },
  { to: '/pick-party', label: 'Pick party', icon: '⚄' },
  { to: '/import', label: 'Import', icon: '⇩' },
  { to: '/settings', label: 'Settings', icon: '⚙' },
];

export const PHONE_TABS: readonly NavItem[] = [
  { to: '/library', label: 'Library', icon: '▤' },
  { to: '/quick-add', label: 'Quick-add', icon: '＋' },
  { to: '/dashboards', label: 'Dashboards', icon: '◔' },
  { to: '/more', label: 'More', icon: '⋯' },
];

/** Sidebar pages the phone reaches through "More". */
export const MORE_ITEMS: readonly NavItem[] = SIDEBAR_ITEMS.filter(
  (item) => !PHONE_TABS.some((tab) => tab.to === item.to),
);

/** Every section a nav link leads to, on the desktop and the phone (each once). */
export const NAV_SECTIONS: readonly NavItem[] = [...SIDEBAR_ITEMS, ...PHONE_TABS].filter(
  (item, index, all) => all.findIndex((other) => other.to === item.to) === index,
);

/** Placeholder pages: path → title. */
export const PLACEHOLDER_PAGES: readonly { path: string; title: string }[] = [];
