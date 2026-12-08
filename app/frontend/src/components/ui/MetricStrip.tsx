import type { ReactNode } from "react";

import { cn } from "../../lib/cn";
import type { Tone } from "../../lib/format";

export interface MetricItem {
  label: string;
  value: ReactNode;
  hint?: string;
  /** 0–1 quota or completion ratio; renders a thin bar when provided. */
  progress?: number | null;
  /** Accessible name for the progress bar, e.g. "剩余流量比例". */
  progressLabel?: string;
  /** State tone for the value and, by default, the progress bar. */
  tone?: Tone;
  /** Override the progress bar tone without colouring the value. */
  progressTone?: "accent" | "success" | "warning" | "danger";
}

interface MetricStripProps {
  items: MetricItem[];
  label?: string;
}

const GRID_COLUMNS: Record<number, string> = {
  1: "grid-cols-1",
  2: "grid-cols-2",
  3: "grid-cols-2 lg:grid-cols-3",
  4: "grid-cols-2 lg:grid-cols-4",
  5: "grid-cols-2 lg:grid-cols-5",
};

const VALUE_TONES: Record<Tone, string> = {
  neutral: "text-ink",
  success: "text-success",
  warning: "text-warning",
  danger: "text-danger",
  info: "text-info",
};

const BAR_TONES = {
  accent: "bg-accent",
  success: "bg-success",
  warning: "bg-warning",
  danger: "bg-danger",
} as const;

function barTone(item: MetricItem): keyof typeof BAR_TONES {
  if (item.progressTone) return item.progressTone;
  if (item.tone === "success" || item.tone === "warning" || item.tone === "danger") {
    return item.tone;
  }
  return "accent";
}

function clampRatio(value: number | null | undefined): number | null {
  if (value === null || value === undefined || Number.isNaN(value)) return null;
  return Math.min(1, Math.max(0, value));
}

/**
 * Summary metrics for a page or section. The grid adapts to the item count so
 * short strips do not leave an empty, border-coloured cell; optional progress
 * bars carry quota or completion without introducing a second KPI card style.
 */
export function MetricStrip({ items, label = "概览" }: MetricStripProps) {
  const columns = GRID_COLUMNS[items.length] ?? "grid-cols-2 lg:grid-cols-4";
  const lastItemSpans = items.length > 1 && items.length % 2 === 1;

  return (
    <section
      className={cn(
        "grid gap-px overflow-hidden rounded-panel border border-line bg-line",
        columns,
      )}
      aria-label={label}
    >
      {items.map((item, index) => {
        const progress = clampRatio(item.progress);
        const isLast = index === items.length - 1;
        return (
          <div
            key={item.label}
            className={cn(
              "bg-surface px-4 py-4 sm:px-5",
              isLast && lastItemSpans && "col-span-2 lg:col-span-1",
            )}
          >
            <p className="text-xs font-medium text-ink-3">{item.label}</p>
            <p
              className={cn(
                "mt-1 text-lg leading-7 font-semibold tracking-[-0.01em] tabular sm:text-xl",
                VALUE_TONES[item.tone ?? "neutral"],
              )}
            >
              {item.value}
            </p>
            {progress !== null ? (
              <div
                className="mt-2 h-1.5 overflow-hidden rounded-full bg-surface-sunken"
                role="progressbar"
                aria-label={item.progressLabel ?? `${item.label}进度`}
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={Math.round(progress * 100)}
              >
                <div
                  className={cn("h-full rounded-full", BAR_TONES[barTone(item)])}
                  style={{ width: `${progress * 100}%` }}
                />
              </div>
            ) : null}
            {item.hint ? (
              <p className="mt-1 text-xs leading-5 text-ink-3">{item.hint}</p>
            ) : null}
          </div>
        );
      })}
    </section>
  );
}
