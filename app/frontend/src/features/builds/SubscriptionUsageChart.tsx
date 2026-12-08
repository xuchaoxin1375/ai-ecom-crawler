import { useId, useMemo } from "react";
import type { SubscriptionHistorySample } from "../../lib/api";
import { formatClock } from "../../lib/format";

const WIDTH = 720;
const HEIGHT = 260;
const PADDING = { left: 44, right: 16, top: 16, bottom: 30 };

const SERIES = [
  {
    key: "five_hour",
    label: "5 小时",
    color: "var(--color-accent)",
    dash: undefined,
  },
  {
    key: "weekly",
    label: "本周",
    color: "var(--color-ink-2)",
    dash: "6 4",
  },
  {
    key: "monthly",
    label: "本月",
    color: "var(--color-ink-3)",
    dash: "2 4",
  },
] as const;

interface Row {
  at: number;
  values: Record<string, number | null>;
}

function parseRows(samples: SubscriptionHistorySample[]): Row[] {
  const rows: Row[] = [];
  for (const sample of samples) {
    const at = new Date(sample.captured_at).getTime();
    if (Number.isNaN(at)) continue;
    const values: Record<string, number | null> = {};
    for (const item of sample.windows) {
      values[item.key] = item.used_percent;
    }
    rows.push({ at, values });
  }
  return rows.sort((left, right) => left.at - right.at);
}

export function SubscriptionUsageChart({
  samples,
}: {
  samples: SubscriptionHistorySample[];
}) {
  const titleId = useId();
  const descriptionId = useId();
  const rows = useMemo(() => parseRows(samples), [samples]);

  if (rows.length < 2) {
    return (
      <p className="text-sm text-ink-3">
        {rows.length === 0
          ? "还没有历史数据，刷新两次后会显示趋势。"
          : "至少需要两次同步才能画趋势。"}
      </p>
    );
  }

  const plotWidth = WIDTH - PADDING.left - PADDING.right;
  const plotHeight = HEIGHT - PADDING.top - PADDING.bottom;
  const start = rows[0].at;
  const end = rows[rows.length - 1].at;
  const span = Math.max(1, end - start);
  const xFor = (time: number) => PADDING.left + ((time - start) / span) * plotWidth;
  const yFor = (percent: number) => PADDING.top + ((100 - percent) / 100) * plotHeight;

  const summaries: string[] = [];
  const paths = SERIES.map((series) => {
    const points = rows
      .map((row) => ({ x: xFor(row.at), value: row.values[series.key] }))
      .filter((point): point is { x: number; value: number } => point.value != null)
      .map((point) => ({ x: point.x, y: yFor(point.value), value: point.value }));
    if (points.length > 0) {
      summaries.push(
        `${series.label} ${Math.round(points[0].value)}% → ${Math.round(
          points[points.length - 1].value,
        )}%`,
      );
    }
    return { series, points };
  });

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap gap-4 text-xs text-ink-3">
        {SERIES.map((series) => (
          <span key={series.key} className="inline-flex items-center gap-1.5">
            <span
              className="h-0.5 w-4 rounded-full"
              style={{ backgroundColor: series.color }}
              aria-hidden="true"
            />
            {series.label}
          </span>
        ))}
      </div>
      <svg
        className="block h-auto w-full"
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-labelledby={`${titleId} ${descriptionId}`}
      >
        <title id={titleId}>最近 24 小时订阅用量趋势</title>
        <desc id={descriptionId}>
          {summaries.length
            ? `百分比变化：${summaries.join("；")}。`
            : "没有可用的百分比数据。"}
        </desc>

        {[0, 25, 50, 75, 100].map((value) => {
          const y = yFor(value);
          return (
            <g key={value}>
              <line
                x1={PADDING.left}
                y1={y}
                x2={WIDTH - PADDING.right}
                y2={y}
                stroke="var(--color-line)"
                strokeWidth={1}
              />
              <text
                x={PADDING.left - 8}
                y={y}
                textAnchor="end"
                dominantBaseline="middle"
                fill="var(--color-ink-3)"
                fontSize={10}
                fontFamily="var(--font-mono)"
              >
                {value}
              </text>
            </g>
          );
        })}
        <line
          x1={PADDING.left}
          y1={HEIGHT - PADDING.bottom}
          x2={WIDTH - PADDING.right}
          y2={HEIGHT - PADDING.bottom}
          stroke="var(--color-line-strong)"
          strokeWidth={1}
        />

        {[0, 0.5, 1].map((ratio) => {
          const time = start + span * ratio;
          const anchor = ratio === 0 ? "start" : ratio === 1 ? "end" : "middle";
          return (
            <text
              key={ratio}
              x={PADDING.left + plotWidth * ratio}
              y={HEIGHT - 8}
              textAnchor={anchor}
              fill="var(--color-ink-3)"
              fontSize={10}
              fontFamily="var(--font-mono)"
            >
              {formatClock(new Date(time))}
            </text>
          );
        })}

        {paths.map(({ series, points }) => (
          <g key={series.key}>
            {points.length > 1 ? (
              <polyline
                points={points.map((point) => `${point.x},${point.y}`).join(" ")}
                fill="none"
                stroke={series.color}
                strokeWidth={series.key === "five_hour" ? 2.5 : 2}
                strokeDasharray={series.dash}
                strokeLinecap="round"
                strokeLinejoin="round"
              />
            ) : null}
            {points.length > 0 ? (
              <circle
                cx={points[points.length - 1].x}
                cy={points[points.length - 1].y}
                r={3.2}
                fill={series.color}
              />
            ) : null}
          </g>
        ))}
      </svg>
    </div>
  );
}
