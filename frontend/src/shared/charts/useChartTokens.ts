import { useEffect, useState } from 'react';

import { readChartTokens, type ChartTokens } from './chartTheme.ts';

function currentTokens(): ChartTokens {
  const style = getComputedStyle(document.documentElement);
  return readChartTokens((name) => style.getPropertyValue(name));
}

/** The chart tokens, re-read whenever the theme (`data-theme` on `<html>`) changes. */
export function useChartTokens(): ChartTokens {
  const [tokens, setTokens] = useState(currentTokens);
  useEffect(() => {
    const observer = new MutationObserver(() => {
      setTokens(currentTokens());
    });
    observer.observe(document.documentElement, {
      attributes: true,
      attributeFilter: ['data-theme'],
    });
    return () => {
      observer.disconnect();
    };
  }, []);
  return tokens;
}
