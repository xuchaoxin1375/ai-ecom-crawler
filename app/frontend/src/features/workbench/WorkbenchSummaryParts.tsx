import type { ReactNode } from "react";
import { cn } from "../../lib/cn";

export function SummaryGroup({
  icon,
  title,
  children,
  className,
}: {
  icon: ReactNode;
  title: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section
      className={cn(
        "min-w-0 overflow-hidden rounded-panel border border-line bg-surface",
        className,
      )}
    >
      <h3 className="flex items-center gap-1.5 border-b border-line bg-surface-muted px-3 py-1.5 text-[11px] font-semibold text-ink-2">
        <span className="text-accent" aria-hidden="true">
          {icon}
        </span>
        {title}
      </h3>
      {children}
    </section>
  );
}

export function SummaryFact({
  label,
  value,
  icon,
  title,
  className,
}: {
  label: string;
  value: ReactNode;
  icon?: ReactNode;
  title?: string;
  className?: string;
}) {
  return (
    <div className={cn("min-w-0", className)}>
      <dt className="flex items-center gap-1 text-[10.5px] text-ink-3">
        {icon ? (
          <span className="shrink-0" aria-hidden="true">
            {icon}
          </span>
        ) : null}
        <span className="truncate">{label}</span>
      </dt>
      <dd
        className="mt-0.5 truncate text-[11.5px] text-ink-2"
        title={title ?? (typeof value === "string" ? value : undefined)}
      >
        {value}
      </dd>
    </div>
  );
}

export function SummaryMetric({
  label,
  value,
  unit,
  tone = "neutral",
  icon,
}: {
  label: string;
  value: string;
  unit?: string;
  tone?: "success" | "warning" | "danger" | "info" | "neutral";
  icon?: ReactNode;
}) {
  const toneClass = {
    success: "border-success/20 bg-success-soft text-success",
    warning: "border-warning/25 bg-warning-soft text-warning",
    danger: "border-danger/20 bg-danger-soft text-danger",
    info: "border-info/20 bg-info-soft text-info",
    neutral: "border-line bg-surface-muted text-ink-2",
  }[tone];
  return (
    <div className={cn("min-w-0 rounded-control border px-2.5 py-1.5", toneClass)}>
      <div className="flex items-center gap-1 text-[10px] font-medium opacity-80">
        {icon ? (
          <span className="shrink-0" aria-hidden="true">
            {icon}
          </span>
        ) : null}
        <span className="truncate">{label}</span>
      </div>
      <div className="mt-0.5 flex items-baseline gap-1">
        <span className="text-base leading-5 font-semibold tabular">{value}</span>
        {unit ? (
          <span className="truncate text-[10px] font-normal opacity-75">{unit}</span>
        ) : null}
      </div>
    </div>
  );
}
