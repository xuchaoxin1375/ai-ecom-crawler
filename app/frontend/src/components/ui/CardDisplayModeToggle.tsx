import { cn } from "../../lib/cn";
import type { CardDisplayMode } from "./cardDisplayMode";

const OPTIONS: ReadonlyArray<{
  value: CardDisplayMode;
  label: string;
  title: string;
}> = [
  {
    value: "compact",
    label: "简洁",
    title: "仅显示摘要字段，其余字段在“更多字段与操作”面板查看",
  },
  {
    value: "detailed",
    label: "详细",
    title: "直接在卡片上显示全部业务字段，不受显示选项的列显隐与列顺序影响",
  },
];

export function CardDisplayModeToggle({
  value,
  onChange,
  label = "卡片显示模式",
  className,
}: {
  value: CardDisplayMode;
  onChange: (mode: CardDisplayMode) => void;
  label?: string;
  className?: string;
}) {
  return (
    <div
      role="group"
      aria-label={label}
      className={cn(
        "inline-flex h-10 shrink-0 items-center gap-0.5 rounded-control border border-line-strong bg-surface p-0.5 lg:h-8",
        className,
      )}
    >
      {OPTIONS.map((option) => {
        const active = value === option.value;
        return (
          <button
            key={option.value}
            type="button"
            className={cn(
              "inline-flex h-full items-center justify-center rounded-[3px] px-2.5 text-xs font-medium whitespace-nowrap transition-colors",
              active
                ? "bg-accent-soft text-accent shadow-raised"
                : "text-ink-3 hover:bg-surface-muted hover:text-ink",
            )}
            aria-pressed={active}
            title={option.title}
            onClick={() => onChange(option.value)}
          >
            {option.label}
          </button>
        );
      })}
    </div>
  );
}
