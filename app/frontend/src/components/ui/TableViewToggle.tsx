import type { ReactNode } from "react";
import { cn } from "../../lib/cn";

export interface TableViewOption<T extends string> {
  value: T;
  label: string;
  title: string;
  /** Optional leading icon for icon-only or compact toolbar variants. */
  icon?: ReactNode;
}

/** Standard multi-line versus compact primary-line summary. */
export const densityViewOptions: readonly TableViewOption<"default" | "compact">[] = [
  { value: "default", label: "标准", title: "标准视图：保留多行详情" },
  { value: "compact", label: "紧凑", title: "紧凑摘要：每格只显示主行" },
];

interface TableViewToggleProps<T extends string> {
  value: T;
  options: readonly TableViewOption<T>[];
  onChange: (value: T) => void;
  className?: string;
  /** Accessible name of the button group; defaults to the table view label. */
  label?: string;
  /** Hides the visible option labels; each button falls back to its label. */
  showLabels?: boolean;
  /** `sm` fits compact toolbars such as the task tree header. */
  size?: "default" | "sm";
}

/**
 * Always-visible view switch for a table or list. Kept next to Display options
 * so the view can be changed without opening a menu.
 */
export function TableViewToggle<T extends string>({
  value,
  options,
  onChange,
  className,
  label = "表格视图",
  showLabels = true,
  size = "default",
}: TableViewToggleProps<T>) {
  return (
    <div className={cn("inline-flex items-center gap-1.5", className)}>
      {showLabels ? <span className="text-xs text-ink-3">视图</span> : null}
      <div
        role="group"
        aria-label={label}
        className={cn(
          "inline-flex items-center rounded-control border border-line-strong bg-surface p-0.5",
          size === "sm" ? "h-[25px]" : "h-10 lg:h-8",
        )}
      >
        {options.map((option) => {
          const active = value === option.value;
          return (
            <button
              key={option.value}
              type="button"
              aria-pressed={active}
              aria-label={showLabels ? undefined : option.label}
              title={option.title}
              onClick={() => onChange(option.value)}
              className={cn(
                "inline-flex h-full items-center justify-center rounded-[3px] text-xs font-medium transition-colors",
                size === "sm" ? "gap-1 px-1.5" : "gap-1.5 px-2.5",
                active
                  ? "bg-accent-soft text-accent"
                  : "text-ink-3 hover:bg-surface-muted hover:text-ink",
              )}
            >
              {option.icon}
              {showLabels ? option.label : null}
            </button>
          );
        })}
      </div>
    </div>
  );
}
