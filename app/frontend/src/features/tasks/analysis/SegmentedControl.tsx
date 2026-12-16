import { cn } from "../../../lib/cn";

export interface SegmentOption {
  value: string | number;
  label: string;
  disabled?: boolean;
  title?: string;
}

/**
 * 图表工具栏的分段二选/三选控件（role=group + aria-pressed）。
 * 页签式切换使用共享 Tabs；这里承载非页签的互斥参数选项。
 */
export function SegmentedControl({
  label,
  value,
  options,
  onChange,
  ariaLabel,
  disabled = false,
  className,
}: {
  label?: string;
  value: string | number;
  options: readonly SegmentOption[];
  onChange: (value: string | number) => void;
  ariaLabel?: string;
  disabled?: boolean;
  className?: string;
}) {
  return (
    <div className={cn("flex min-w-0 flex-wrap items-center gap-2", className)}>
      {label ? <span className="text-sm font-medium text-ink-3">{label}</span> : null}
      <div
        className="inline-flex h-10 max-w-full flex-wrap items-center rounded-control border border-line bg-surface-muted p-0.5 lg:h-8"
        role="group"
        aria-label={ariaLabel ?? label ?? "选项"}
      >
        {options.map((option) => {
          const active = String(option.value) === String(value);
          const isDisabled = disabled || option.disabled;
          return (
            <button
              key={String(option.value)}
              type="button"
              aria-pressed={active}
              disabled={isDisabled}
              title={option.title}
              onClick={() => onChange(option.value)}
              className={cn(
                "inline-flex h-full items-center justify-center rounded-control px-2.5 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40 disabled:cursor-not-allowed disabled:opacity-50",
                active
                  ? "bg-surface text-accent shadow-raised"
                  : "text-ink-2 hover:text-ink",
              )}
            >
              {option.label}
            </button>
          );
        })}
      </div>
    </div>
  );
}
