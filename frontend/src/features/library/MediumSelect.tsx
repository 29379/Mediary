import type { Medium } from '../../shared/api/client.ts';
import { ENABLED_MEDIA, mediumLabel } from './media.ts';

/** A select of the enabled media (dashboards, the enrichment run). */
export function MediumSelect({
  value,
  onChange,
  label = 'Medium',
  disabled = false,
}: {
  value: Medium;
  onChange: (medium: Medium) => void;
  label?: string;
  disabled?: boolean;
}) {
  return (
    <select
      aria-label={label}
      value={value}
      disabled={disabled}
      onChange={(event) => {
        onChange(event.target.value as Medium);
      }}
    >
      {ENABLED_MEDIA.map((medium) => (
        <option key={medium} value={medium}>
          {mediumLabel(medium)}
        </option>
      ))}
    </select>
  );
}
