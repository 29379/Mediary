// A ❤️ list that a write left over its cap is offered for trimming right after the save
// (ADR-0025, ADR-0027): the library's inline edits, Sessions to tidy, a session or entry
// delete and a merge. The provider sits above the routes, so the dialog stays open after the
// entry page navigates away from a deleted entry.
import { useMutation, useQueryClient } from '@tanstack/react-query';
import { useCallback, useState, type ReactNode } from 'react';

import { apiRequest, type Medium } from '../../shared/api/client.ts';
import { refreshLibraryData } from '../../shared/api/queryKeys.ts';
import { trimPrompts, type HofPrompt } from './entryApi.ts';
import { TrimDialog } from './HofDialogs.tsx';
import { OverCapTrimsContext, type OfferTrims } from './overCapTrims.ts';

interface QueuedTrim {
  readonly medium: Medium;
  readonly prompt: HofPrompt;
}

export function OverCapTrimsProvider({ children }: { children: ReactNode }) {
  const client = useQueryClient();
  const [queue, setQueue] = useState<readonly QueuedTrim[]>([]);
  const current = queue[0] ?? null;
  const next = () => {
    setQueue((old) => old.slice(1));
  };

  const offer = useCallback<OfferTrims>((medium, periods) => {
    if (!periods?.length) return;
    // The session isn't needed for a remove-only trim; the PERIOD names the list.
    const prompts = trimPrompts('', periods).map((prompt) => ({ medium, prompt }));
    setQueue((old) => [...old, ...prompts]);
  }, []);

  const trim = useMutation({
    mutationFn: ({ medium, periodId, ids }: { medium: Medium; periodId: string; ids: string[] }) =>
      apiRequest('post', '/api/hall-of-fame/period-favourites/{period_id}/trim', {
        params: { period_id: periodId },
        body: { medium, session_ids: ids },
      }),
    onSuccess: next,
    onSettled: () => refreshLibraryData(client),
  });

  const target = current?.prompt.target;
  return (
    <OverCapTrimsContext value={offer}>
      {children}
      {current && target?.kind === 'period' && (
        <TrimDialog
          key={target.periodId}
          prompt={current.prompt}
          medium={current.medium}
          pending={trim.isPending}
          onTrim={(removeIds) => {
            trim.mutate({ medium: current.medium, periodId: target.periodId, ids: [...removeIds] });
          }}
          onCancel={next}
        />
      )}
    </OverCapTrimsContext>
  );
}
