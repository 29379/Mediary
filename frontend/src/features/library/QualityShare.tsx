import { useState } from 'react';

import { apiRequest, type PolicyOut } from '../../shared/api/client.ts';
import { LIBRARY_KEY, POLICIES_KEY, useApiTask } from './libraryApi.ts';
import { usesRating } from './policyEditor.ts';

/**
 * The quality / enjoyment slider (round 4, S30 notes): how much quality weighs in the RATING
 * sort of the Finished and Dropped groups (0.5 = equal). It is saved on the SORT POLICY when
 * the slider is let go, and the library re-sorts. Hidden when the policy sorts by no rating.
 */
export function QualityShare({ policy }: { policy: PolicyOut | undefined }) {
  const task = useApiTask([POLICIES_KEY, LIBRARY_KEY]);
  const saved = policy?.config.quality_share ?? 0.5;
  const [moving, setMoving] = useState<number | null>(null);
  if (policy === undefined || !usesRating(policy.config)) {
    return null;
  }
  const value = moving ?? saved;
  const commit = () => {
    if (moving === null || moving === saved) {
      setMoving(null);
      return;
    }
    const share = moving;
    task.mutate(
      () =>
        apiRequest('patch', '/api/sort-policies/{policy_id}', {
          params: { policy_id: policy.id },
          body: { config: { ...policy.config, quality_share: share } },
        }),
      {
        onSettled: () => {
          setMoving(null);
        },
      },
    );
  };
  const percent = Math.round(value * 100);
  return (
    <label className="quality-share" title="How Finished and Dropped are ranked by rating">
      <span>Enjoyment</span>
      <input
        type="range"
        aria-label="Quality share of the rating"
        min={0}
        max={100}
        step={5}
        value={percent}
        disabled={task.isPending}
        onChange={(event) => {
          setMoving(Number(event.target.value) / 100);
        }}
        onPointerUp={commit}
        onKeyUp={commit}
        onBlur={commit}
      />
      <span>Quality</span>
      <span className="muted hint" data-testid="quality-share">
        {percent === 50 ? 'equal' : `${String(percent)} % quality`}
      </span>
    </label>
  );
}
