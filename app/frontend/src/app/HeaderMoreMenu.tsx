import * as DropdownMenuPrimitive from "@radix-ui/react-dropdown-menu";
import type { ReactNode } from "react";
import { MoreHorizontal } from "lucide-react";

import { cn } from "../lib/cn";

export interface HeaderMoreItem {
  key: string;
  label: string;
  icon?: ReactNode;
  meta?: string;
  /** 有目标时渲染为链接；没有目标的纯状态项只读展示。 */
  to?: string;
}

interface HeaderMoreMenuProps {
  groups: HeaderMoreItem[][];
  triggerRef?: React.Ref<HTMLButtonElement>;
}

const rowClass =
  "flex min-h-11 items-center gap-2 rounded-control px-2.5 py-1.5 text-sm text-ink lg:min-h-8";

/**
 * 页眉“更多”菜单：承接因宽度不足而从页眉收起的状态项。
 *
 * 菜单与常驻项同源（同一份数据、同一跳转目标），收起只改变位置，不丢信息。
 * 纯状态项（没有跳转目标）用 `DropdownMenu.Label` 承担，不进入键盘选择序列。
 */
export function HeaderMoreMenu({ groups, triggerRef }: HeaderMoreMenuProps) {
  const visible = groups.filter((group) => group.length > 0);
  if (!visible.length) return null;

  return (
    <DropdownMenuPrimitive.Root modal={false}>
      <DropdownMenuPrimitive.Trigger asChild>
        <button
          ref={triggerRef}
          type="button"
          data-header-more=""
          className="flex h-9 w-9 shrink-0 items-center justify-center rounded-control border border-line bg-surface-muted text-ink-2 transition-colors hover:border-line-strong hover:bg-surface hover:text-ink data-[state=open]:bg-surface-muted data-[state=open]:text-ink"
          aria-label="更多页眉状态"
          title="更多页眉状态"
        >
          <MoreHorizontal size={16} aria-hidden="true" />
        </button>
      </DropdownMenuPrimitive.Trigger>
      <DropdownMenuPrimitive.Portal>
        <DropdownMenuPrimitive.Content
          align="end"
          sideOffset={6}
          collisionPadding={12}
          className="z-50 max-h-[var(--radix-dropdown-menu-content-available-height)] w-72 animate-menu-in overflow-y-auto rounded-panel border border-line bg-surface p-1 shadow-overlay"
        >
          {visible.map((group, groupIndex) => (
            <div key={`group-${groupIndex}`}>
              {groupIndex > 0 ? (
                <DropdownMenuPrimitive.Separator className="my-1 h-px bg-line" />
              ) : null}
              {group.map((item) =>
                item.to ? (
                  <DropdownMenuPrimitive.Item key={item.key} asChild>
                    <a
                      href={item.to}
                      className={cn(
                        rowClass,
                        "cursor-default select-none outline-none data-[highlighted]:bg-surface-muted",
                      )}
                    >
                      {item.icon ? (
                        <span
                          className="flex h-4 w-4 shrink-0 items-center justify-center text-ink-3"
                          aria-hidden="true"
                        >
                          {item.icon}
                        </span>
                      ) : null}
                      <span className="min-w-0 flex-1">{item.label}</span>
                      {item.meta ? (
                        <span className="shrink-0 text-[11px] text-ink-3">
                          {item.meta}
                        </span>
                      ) : null}
                    </a>
                  </DropdownMenuPrimitive.Item>
                ) : (
                  <DropdownMenuPrimitive.Label
                    key={item.key}
                    className={cn(rowClass, "text-ink-2")}
                  >
                    {item.icon ? (
                      <span
                        className="flex h-4 w-4 shrink-0 items-center justify-center text-ink-3"
                        aria-hidden="true"
                      >
                        {item.icon}
                      </span>
                    ) : null}
                    <span className="min-w-0 flex-1">{item.label}</span>
                    {item.meta ? (
                      <span className="shrink-0 text-[11px] text-ink-3">
                        {item.meta}
                      </span>
                    ) : null}
                  </DropdownMenuPrimitive.Label>
                ),
              )}
            </div>
          ))}
        </DropdownMenuPrimitive.Content>
      </DropdownMenuPrimitive.Portal>
    </DropdownMenuPrimitive.Root>
  );
}
