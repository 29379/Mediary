import ReactEChartsCore from 'echarts-for-react/lib/core';
import { useMemo } from 'react';

import { echartsTheme, type ChartTokens } from './chartTheme.ts';
import { echarts } from './echarts.ts';

export type ChartEvents = Record<string, (params: unknown) => void>;

export interface EChartProps {
  /** An ECharts option object (build it with a pure function). */
  readonly option: Record<string, unknown>;
  readonly tokens: ChartTokens;
  /** What the chart shows, for screen readers. */
  readonly label: string;
  readonly height?: number;
  readonly onEvents?: ChartEvents;
}

/** A themed ECharts chart. The theme object changes with the tokens, which re-creates the chart. */
export function EChart({ option, tokens, label, height = 280, onEvents }: EChartProps) {
  const theme = useMemo(() => echartsTheme(tokens), [tokens]);
  return (
    <div role="img" aria-label={label} className="echart">
      <ReactEChartsCore
        echarts={echarts}
        option={option}
        theme={theme}
        notMerge
        opts={{ renderer: 'svg' }}
        style={{ height, width: '100%' }}
        onEvents={onEvents}
      />
    </div>
  );
}
