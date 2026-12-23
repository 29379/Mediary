// Polls a party's state every 2 s (no websockets) while `active`; an action's answer replaces
// the state at once through `setState`.
import { useCallback, useEffect, useRef, useState } from 'react';

export const POLL_MS = 2000;

export interface Polled<S> {
  readonly state: S | null;
  readonly error: Error | null;
  readonly setState: (state: S) => void;
}

export function usePartyPolling<S>(
  load: () => Promise<S>,
  active: boolean,
  intervalMs: number = POLL_MS,
): Polled<S> {
  const [state, setStateValue] = useState<S | null>(null);
  const [error, setError] = useState<Error | null>(null);
  const loadRef = useRef(load);
  useEffect(() => {
    loadRef.current = load;
  }, [load]);

  // Bumped by every action answer: a poll that started before it is older and is dropped.
  const epoch = useRef(0);
  const setState = useCallback((next: S) => {
    epoch.current += 1;
    setStateValue(next);
    setError(null);
  }, []);

  useEffect(() => {
    let stopped = false;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const tick = () => {
      const started = epoch.current;
      loadRef.current().then(
        (next) => {
          if (stopped) return;
          if (started === epoch.current) setState(next);
          if (active) timer = setTimeout(tick, intervalMs);
        },
        (failure: unknown) => {
          if (stopped) return;
          setError(failure instanceof Error ? failure : new Error(String(failure)));
          if (active) timer = setTimeout(tick, intervalMs);
        },
      );
    };
    tick();
    return () => {
      stopped = true;
      if (timer !== undefined) clearTimeout(timer);
    };
  }, [active, intervalMs, setState]);

  return { state, error, setState };
}
