import { type KeyboardEvent, type ReactNode, type RefObject } from "react";
import { cn } from "../../lib/cn";
import type { DataTableColumn } from "./DataTable";

export const ROW_ACTIONS_COLUMN_WIDTH = 76;

/** Shared fixed-width sticky operations column with a visible “操作” header. */
export function rowActionsColumn<T>({
  cell,
  header = "操作",
  width = ROW_ACTIONS_COLUMN_WIDTH,
}: {
  cell: (row: T) => ReactNode;
  header?: string;
  width?: number;
}): DataTableColumn<T> {
  return {
    key: "actions",
    label: header,
    header,
    width,
    minWidth: width,
    maxWidth: width,
    resizable: false,
    sticky: "right",
    hideable: false,
    align: "right",
    headerClassName: "px-2",
    cellClassName: "px-2",
    skeleton: false,
    cell,
  };
}

export interface RowActionItem {
  key: string;
  label: string;
  icon?: ReactNode;
  onSelect: () => void;
  disabled?: boolean;
  danger?: boolean;
  hint?: string;
  disabledReason?: string;
}

export type RowActionGroups = RowActionItem[][];

export function flattenRowActionGroups(
  groups: readonly RowActionItem[][],
): RowActionItem[] {
  const seen = new Set<string>();
  const result: RowActionItem[] = [];
  for (const group of groups) {
    for (const item of group) {
      if (seen.has(item.key)) continue;
      seen.add(item.key);
      result.push(item);
    }
  }
  return result;
}

export function hasEnabledRowActions(groups: readonly RowActionItem[][]): boolean {
  return flattenRowActionGroups(groups).some(
    (item) => !item.disabled && item.label.trim() !== "",
  );
}

/** 右键原生菜单应保留的交互目标：输入框、链接与可编辑区不劫持。 */
export function shouldYieldNativeContextMenu(event: {
  target: EventTarget | null;
  currentTarget?: EventTarget | null;
}): boolean {
  const target = event.target;
  if (
    target instanceof Element &&
    target !== event.currentTarget &&
    target.closest("input, textarea, select, a[href], [contenteditable='true']")
  ) {
    return true;
  }
  const selection =
    typeof window !== "undefined" ? window.getSelection?.()?.toString().trim() : "";
  return Boolean(selection);
}

function enabledMenuItemButtons(container: HTMLElement): HTMLButtonElement[] {
  return Array.from(
    container.querySelectorAll<HTMLButtonElement>(
      'button[role="menuitem"]:not(:disabled):not([aria-disabled="true"])',
    ),
  );
}

/**
 * 气泡与右键菜单共用的键盘层：方向键/Home/End 只在可用项之间循环，
 * Esc/Tab 关闭并交还焦点；禁用原因项不进入循环。
 */
export function useRowActionMenuKeyboard({
  containerRef,
  onClose,
}: {
  containerRef: RefObject<HTMLElement | null>;
  onClose: (restoreFocus: boolean) => void;
}) {
  return function handleKeyDown(event: KeyboardEvent<HTMLElement>) {
    const container = containerRef.current;
    if (!container) return;
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      onClose(true);
      return;
    }
    if (event.key === "Tab") {
      event.preventDefault();
      onClose(true);
      return;
    }
    if (
      event.key !== "ArrowDown" &&
      event.key !== "ArrowUp" &&
      event.key !== "Home" &&
      event.key !== "End"
    ) {
      return;
    }
    const buttons = enabledMenuItemButtons(container);
    if (buttons.length === 0) return;
    event.preventDefault();
    const currentIndex = buttons.indexOf(document.activeElement as HTMLButtonElement);
    let nextIndex = 0;
    if (event.key === "ArrowDown") {
      nextIndex = currentIndex < 0 ? 0 : (currentIndex + 1) % buttons.length;
    } else if (event.key === "ArrowUp") {
      nextIndex = currentIndex <= 0 ? buttons.length - 1 : currentIndex - 1;
    } else if (event.key === "Home") {
      nextIndex = 0;
    } else {
      nextIndex = buttons.length - 1;
    }
    buttons[nextIndex]?.focus({ preventScroll: true });
  };
}

export function RowActionMenuItems({
  groups,
  busy = false,
  showGroupSeparators = true,
  onSelect,
}: {
  groups: readonly RowActionItem[][];
  busy?: boolean;
  showGroupSeparators?: boolean;
  onSelect: (item: RowActionItem) => void;
}) {
  const visibleGroups = groups.filter((group) => group.length > 0);
  return (
    <div className="flex flex-col">
      {visibleGroups.map((group, groupIndex) => (
        <div key={`group-${groupIndex}`} className="flex flex-col">
          {showGroupSeparators && groupIndex > 0 ? (
            <hr className="mx-1 my-1.5 h-px border-0 bg-line" />
          ) : null}
          {group.map((item) => {
            const disabled = busy || Boolean(item.disabled);
            const reason = item.disabledReason ?? item.hint;
            return (
              <button
                key={item.key}
                type="button"
                role="menuitem"
                disabled={disabled}
                aria-disabled={disabled || undefined}
                title={disabled && reason ? reason : undefined}
                className={cn(
                  "flex min-h-9 w-full cursor-pointer items-center gap-2 rounded-control border-0 bg-transparent px-2.5 py-1.5 text-left text-sm outline-none transition-colors hover:bg-surface-muted focus-visible:bg-surface-muted focus-visible:shadow-[inset_0_0_0_2px_var(--color-focus)] disabled:cursor-not-allowed disabled:bg-transparent",
                  disabled
                    ? "text-ink-3"
                    : item.danger
                      ? "text-danger focus-visible:bg-danger-soft hover:bg-danger-soft"
                      : "text-ink",
                )}
                onClick={() => {
                  if (disabled) return;
                  onSelect(item);
                }}
              >
                <span
                  className={cn(
                    "flex h-4 w-4 flex-none items-center justify-center",
                    disabled
                      ? "text-line-strong"
                      : item.danger
                        ? "text-danger"
                        : "text-ink-3",
                  )}
                  aria-hidden="true"
                >
                  {item.icon}
                </span>
                <span className="min-w-0 flex-1 truncate">{item.label}</span>
                {reason ? (
                  <span className="ml-2 max-w-[42%] flex-none truncate text-[11px] font-normal text-ink-3">
                    {reason}
                  </span>
                ) : null}
              </button>
            );
          })}
        </div>
      ))}
    </div>
  );
}
