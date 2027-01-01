import { type RefObject } from "react";
import { cn } from "../../lib/cn";
import type { ToolbarMoreSheetItem } from "./ToolbarMoreSheet";

/**
 * 单动作回放到行内时使用的按钮模板：与“更多操作”动作项共用标签、图标、计数徽标与
 * 可访问名，不新增私有按钮样式；点击直接执行，不再经过弹窗。
 */
export function ToolbarInlineAction({
  item,
  buttonRef,
  className,
}: {
  item: ToolbarMoreSheetItem;
  buttonRef?: RefObject<HTMLButtonElement | null>;
  className?: string;
}) {
  const disabled = Boolean(item.disabled);
  return (
    <button
      ref={buttonRef}
      className={cn(
        "inline-flex h-10 shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-control border border-line-strong bg-surface px-2 text-xs font-medium text-ink transition-colors hover:bg-surface-muted disabled:cursor-not-allowed disabled:opacity-50 lg:h-8",
        className,
      )}
      type="button"
      aria-label={item.ariaLabel ?? item.label}
      aria-disabled={disabled || undefined}
      title={
        item.disabledReason
          ? item.disabledReason
          : item.description
            ? `${item.label}：${item.description}`
            : item.label
      }
      onClick={() => {
        if (!disabled) item.onSelect();
      }}
    >
      {item.icon}
      <span>{item.label}</span>
      {item.badge !== undefined && item.badge !== 0 ? (
        <span
          className="inline-flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-accent-soft px-1.5 text-[10px] font-bold text-accent"
          aria-hidden="true"
        >
          {item.badge}
        </span>
      ) : null}
    </button>
  );
}
