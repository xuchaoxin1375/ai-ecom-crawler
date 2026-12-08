import type { ReactNode } from "react";
import { RefreshCw, X } from "lucide-react";
import { Button } from "./Button";
import { cn } from "../../lib/cn";

export interface BulkAction {
  key: string;
  label: string;
  icon?: ReactNode;
  onClick: () => void;
  disabled?: boolean;
  danger?: boolean;
  /** Explains why the action is disabled without adding visible copy. */
  hint?: string;
}

interface BulkActionBarProps {
  count: number;
  noun: string;
  hiddenCount?: number;
  /** Text after the hidden count; defaults to "个不在当前筛选". */
  hiddenLabel?: string;
  actions: BulkAction[];
  onClear: () => void;
  busy?: boolean;
  /** Key of the action currently running; other actions stay disabled without spinners. */
  busyAction?: string;
}

export function BulkActionBar({
  count,
  noun,
  hiddenCount = 0,
  hiddenLabel = "个不在当前筛选",
  actions,
  onClear,
  busy = false,
  busyAction,
}: BulkActionBarProps) {
  if (count === 0) return null;

  return (
    <div
      className="fixed bottom-4 left-1/2 z-30 w-[min(760px,calc(100vw-32px))] animate-bulk-in -translate-x-1/2 lg:bottom-6 lg:left-[calc(50%+var(--sidebar-slot)/2)] lg:w-[min(760px,calc(100vw-var(--sidebar-slot)-64px))]"
      role="region"
      aria-label="批量操作"
    >
      <div className="relative flex flex-wrap items-center gap-2 rounded-panel border border-line bg-surface px-3 py-2.5 pr-10 shadow-overlay sm:gap-3 sm:px-4 sm:py-3 sm:pr-12">
        <p className="min-w-0 text-sm text-ink" role="status">
          已选 <span className="font-semibold tabular">{count}</span> {noun}
          {hiddenCount > 0 ? (
            <span className="text-ink-3">
              （其中 {hiddenCount} {hiddenLabel}）
            </span>
          ) : null}
        </p>

        <span className="hidden h-5 w-px bg-line sm:block" aria-hidden="true" />

        <div className="flex min-w-0 flex-wrap items-center gap-1.5">
          {actions.map((action) => (
            <Button
              key={action.key}
              size="sm"
              variant={action.danger ? "ghost" : "secondary"}
              className={cn(
                action.danger && "text-danger hover:bg-danger-soft hover:text-danger",
              )}
              onClick={action.onClick}
              disabled={busy || action.disabled}
              title={action.hint}
            >
              {busyAction === action.key ? (
                <RefreshCw size={13} className="animate-spin" aria-hidden="true" />
              ) : (
                action.icon
              )}
              {action.label}
            </Button>
          ))}
        </div>

        <button
          type="button"
          className="absolute top-1/2 right-2 flex h-7 w-7 -translate-y-1/2 shrink-0 items-center justify-center rounded-control text-ink-3 hover:bg-surface-muted hover:text-ink disabled:opacity-40"
          aria-label="清除选择"
          title="清除选择"
          onClick={onClear}
          disabled={busy}
        >
          <X size={15} aria-hidden="true" />
        </button>
      </div>
    </div>
  );
}
