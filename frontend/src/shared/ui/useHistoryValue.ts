// A string state kept per history entry (ADR-0022): going back to a page shows it as it was
// left, e.g. the library's search text, while a fresh visit starts from `initial`.
import { useEffect, useState } from 'react';
import { useLocation } from 'react-router';

import { readSessionMap, withEntry, writeSessionMap } from './sessionMap.ts';

export const HISTORY_VALUES_KEY = 'mediary.historyValues';
const LIMIT = 100;

const isString = (value: unknown): value is string => typeof value === 'string';

function slot(locationKey: string, name: string): string {
  return `${locationKey}|${name}`;
}

export function readHistoryValue(locationKey: string, name: string): string | undefined {
  return readSessionMap(HISTORY_VALUES_KEY, isString).get(slot(locationKey, name));
}

export function writeHistoryValue(locationKey: string, name: string, value: string): void {
  const map = readSessionMap(HISTORY_VALUES_KEY, isString);
  if (map.get(slot(locationKey, name)) === value) {
    return;
  }
  writeSessionMap(HISTORY_VALUES_KEY, withEntry(map, slot(locationKey, name), value, LIMIT));
}

export function useHistoryValue(name: string, initial = ''): [string, (value: string) => void] {
  const { key } = useLocation();
  const [value, setValue] = useState(() => readHistoryValue(key, name) ?? initial);
  useEffect(() => {
    // Written under the current history entry, also after the URL changed under the page.
    writeHistoryValue(key, name, value);
  }, [key, name, value]);
  return [value, setValue];
}
