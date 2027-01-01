import { LayoutGrid, Table2 } from "lucide-react";
import { cn } from "../../lib/cn";
import type { ListViewMode } from "./viewMode";

const OPTIONS: ReadonlyArray<{
  value: ListViewMode;
  label: string;
  title: string;
  icon: typeof Table2;
}> = [
  {
    value: "table",
    label: "表格视图",
    title: "以表格列展示，便于横向对比、排序与列头筛选",
    icon: Table2,
  },
  {
    value: "card",
    label: "卡片视图",
    title: "以卡片展示，窄屏阅读与逐条操作更方便；桌面宽屏自动多列",
    icon: LayoutGrid,
  },
];

export function ViewModeToggle({
  value,
  onChange,
  label = "列表视图",
  className,
}: {
  value: ListViewMode;
  onChange: (mode: ListViewMode) => void;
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
        const Icon = option.icon;
        const active = value === option.value;
        return (
          <button
            key={option.value}
            type="button"
            className={cn(
              "inline-flex h-full items-center justify-center gap-1.5 rounded-[3px] px-2.5 text-xs font-medium whitespace-nowrap transition-colors",
              active
                ? "bg-accent-soft text-accent shadow-raised"
                : "text-ink-3 hover:bg-surface-muted hover:text-ink",
            )}
            aria-pressed={active}
            title={option.title}
            onClick={() => onChange(option.value)}
          >
            <Icon size={13} aria-hidden="true" />
            {option.label}
          </button>
        );
      })}
    </div>
  );
}
