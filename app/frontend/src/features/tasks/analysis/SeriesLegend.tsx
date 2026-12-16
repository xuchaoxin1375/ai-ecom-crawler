import { useId } from "react";
import { Button } from "../../../components/ui/Button";
import { Checkbox } from "../../../components/ui/Input";
import { cn } from "../../../lib/cn";

export interface LegendItem {
  id: string;
  label: string;
  color: string;
  active: boolean;
  value?: string;
  disabled?: boolean;
  title?: string;
}

export function SeriesLegend({
  items,
  onToggle,
  onAll,
  onInvert,
  ariaLabel = "系列开关",
}: {
  items: readonly LegendItem[];
  onToggle: (id: string) => void;
  onAll: (active: boolean) => void;
  onInvert: () => void;
  ariaLabel?: string;
}) {
  const available = items.filter((item) => !item.disabled);
  const allActive = available.length > 0 && available.every((item) => item.active);
  const someActive = available.some((item) => item.active);
  const idPrefix = useId();
  const allId = `${idPrefix}-all`;

  return (
    <div
      className="flex min-w-0 flex-wrap items-center gap-1.5"
      role="group"
      aria-label={ariaLabel}
    >
      <div className="mr-1 inline-flex items-center gap-2 text-sm text-ink-2">
        <span className="hidden font-medium sm:inline">曲线开关：</span>
        <label
          htmlFor={allId}
          className="inline-flex h-10 cursor-pointer items-center gap-1.5 lg:h-8"
        >
          <Checkbox
            id={allId}
            checked={allActive}
            indeterminate={someActive && !allActive}
            onChange={(event) => onAll(event.target.checked)}
          />
          全选
        </label>
        <Button
          type="button"
          variant="secondary"
          size="sm"
          className="px-2.5 text-sm"
          onClick={onInvert}
        >
          反选
        </Button>
      </div>

      {items.map((item) => (
        <button
          key={item.id}
          type="button"
          aria-pressed={item.active}
          aria-disabled={item.disabled || undefined}
          disabled={item.disabled}
          title={item.title ?? `${item.label}，点击${item.active ? "隐藏" : "显示"}`}
          onClick={() => onToggle(item.id)}
          className={cn(
            "inline-flex h-10 items-center gap-1.5 rounded-full border px-2.5 text-sm font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40 disabled:cursor-not-allowed lg:h-8",
            item.disabled
              ? "border-line bg-surface-muted text-ink-3 opacity-60"
              : item.active
                ? "border-line bg-surface text-ink shadow-raised hover:border-accent/30"
                : "border-transparent bg-surface-muted text-ink-2 hover:bg-surface-sunken",
          )}
        >
          <span
            aria-hidden="true"
            className={cn(
              "h-0.5 w-4 shrink-0 rounded-full",
              !item.active && "opacity-40",
            )}
            style={{ backgroundColor: item.color }}
          />
          <span className="whitespace-nowrap">{item.label}</span>
          {item.value ? (
            <span className="whitespace-nowrap text-xs font-normal tabular text-ink-3">
              {item.value}
            </span>
          ) : null}
        </button>
      ))}
    </div>
  );
}
