import { cn } from "../../lib/cn";
import type { DescriptionMode } from "./descriptionMode";

interface DescriptionModeToggleProps {
  value: DescriptionMode;
  onChange: (mode: DescriptionMode) => void;
  label?: string;
  className?: string;
}

export function DescriptionModeToggle({
  value,
  onChange,
  label = "描述显示方式",
  className,
}: DescriptionModeToggleProps) {
  return (
    <div
      className={cn(
        "inline-flex h-10 items-center gap-0.5 rounded-control border border-line-strong bg-surface p-0.5 lg:h-8",
        className,
      )}
      role="group"
      aria-label={label}
    >
      {(
        [
          ["truncate", "单行"],
          ["wrap", "换行"],
        ] as const
      ).map(([mode, text]) => (
        <button
          key={mode}
          type="button"
          aria-pressed={value === mode}
          className={cn(
            "inline-flex h-full items-center justify-center rounded-[3px] px-2.5 text-xs font-medium transition-colors",
            value === mode
              ? "bg-accent-soft text-accent"
              : "text-ink-3 hover:bg-surface-muted hover:text-ink",
          )}
          onClick={() => onChange(mode)}
        >
          {text}
        </button>
      ))}
    </div>
  );
}
