import { type ReactNode, type RefObject } from "react";
import { cn } from "../../lib/cn";

/**
 * Shared single-row table toolbar shell: measures its own container width for
 * tiering and keeps leading summary/filters and trailing actions in one row
 * until the host intentionally wraps on narrow widths.
 */
export function TableToolbar({
  label,
  toolbarRef,
  leading,
  actions,
  className,
  actionsClassName,
  children,
}: {
  label: string;
  toolbarRef?: RefObject<HTMLDivElement | null>;
  leading?: ReactNode;
  actions?: ReactNode;
  className?: string;
  actionsClassName?: string;
  children?: ReactNode;
}) {
  return (
    <div
      ref={toolbarRef}
      role="toolbar"
      aria-label={label}
      className={cn(
        "flex items-center justify-between gap-3 overflow-visible",
        className,
      )}
    >
      <div className="flex min-w-0 flex-1 flex-wrap items-center gap-2 text-xs text-ink-3">
        {leading}
      </div>
      <div className={cn("flex flex-wrap items-center gap-2", actionsClassName)}>
        {actions}
      </div>
      {children}
    </div>
  );
}
