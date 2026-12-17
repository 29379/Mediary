export function GroupHeader({
  label,
  count,
  collapsed,
  onToggle,
}: {
  label: string;
  count: number;
  collapsed: boolean;
  onToggle: () => void;
}) {
  return (
    <button type="button" className="group-toggle" aria-expanded={!collapsed} onClick={onToggle}>
      <span className="group-caret" aria-hidden="true">
        {collapsed ? '▸' : '▾'}
      </span>
      <span className="group-label">{label}</span>
      <span className="group-count">{count}</span>
    </button>
  );
}
