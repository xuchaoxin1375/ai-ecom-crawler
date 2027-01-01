/* eslint-disable jsx-a11y/no-static-element-interactions, jsx-a11y/no-noninteractive-tabindex -- Primary identifier opens the quick-action menu on focus/hover and delegates click to the row. */
import {
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
  type RefObject,
  useCallback,
  useEffect,
  useId,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { createPortal } from "react-dom";
import { cn } from "../../lib/cn";
import {
  flattenRowActionGroups,
  hasEnabledRowActions,
  RowActionMenuItems,
  useRowActionMenuKeyboard,
  type RowActionGroups,
  type RowActionItem,
} from "./rowActions";

const HOVER_OPEN_DELAY_MS = 150;
const HOVER_CLOSE_DELAY_MS = 180;

function findPushDrawerBoundary(viewportWidth: number): number {
  const drawer = document.querySelector<HTMLElement>('[data-popover-drawer="push"]');
  if (!drawer) return viewportWidth;
  const rect = drawer.getBoundingClientRect();
  if (rect.width <= 0 || rect.height <= 0) return viewportWidth;
  return Math.min(viewportWidth, viewportWidth - rect.width);
}

function hasOpenDialog(): boolean {
  return Boolean(
    document.querySelector(
      'dialog[open], [role="dialog"], [role="alertdialog"], [role="menu"], .popover-panel',
    ),
  );
}

function scheduleFrame(callback: FrameRequestCallback): number {
  if (typeof window.requestAnimationFrame === "function") {
    return window.requestAnimationFrame(callback);
  }
  return window.setTimeout(() => callback(Date.now()), 0);
}

function cancelFrame(id: number) {
  if (typeof window.cancelAnimationFrame === "function") {
    window.cancelAnimationFrame(id);
  } else {
    window.clearTimeout(id);
  }
}

export interface RowQuickActionsProps {
  /** 侧边提示行内容，例如主标识与状态。 */
  header: string;
  groups: RowActionGroups;
  children: ReactNode;
  triggerClassName?: string;
  ariaLabel?: string;
  /** 主标识自身的主操作（单击/Enter/Space）；事件仍可冒泡到行点击。 */
  onActivate?: () => void;
  onOpenChange?: (open: boolean) => void;
}

/**
 * 行主标识侧边快捷操作气泡：悬停延迟打开/宽限关闭、键盘聚焦打开、
 * 右侧→左侧→上下回退并夹取视口，portal 到 body 不被表格裁剪。
 */
export function RowQuickActions({
  header,
  groups,
  children,
  triggerClassName,
  ariaLabel,
  onActivate,
  onOpenChange,
}: RowQuickActionsProps) {
  const flatItems = useMemo(() => flattenRowActionGroups(groups), [groups]);
  const canOpen = hasEnabledRowActions(groups);
  const [open, setOpen] = useState(false);
  const triggerRef = useRef<HTMLSpanElement | null>(null);
  const panelRef = useRef<HTMLDivElement | null>(null);
  const listRef = useRef<HTMLDivElement | null>(null);
  const panelId = useId();
  const openTimerRef = useRef<number | null>(null);
  const closeTimerRef = useRef<number | null>(null);
  const hoverTriggerRef = useRef(false);
  const hoverPanelRef = useRef(false);
  const suppressFocusOpenRef = useRef(false);
  const pointerFocusRef = useRef(false);
  const focusFirstRef = useRef(false);
  const openRef = useRef(open);
  const onOpenChangeRef = useRef(onOpenChange);
  const canOpenRef = useRef(canOpen);

  useEffect(() => {
    onOpenChangeRef.current = onOpenChange;
  }, [onOpenChange]);

  useEffect(() => {
    canOpenRef.current = canOpen;
  }, [canOpen]);

  const clearTimers = useCallback(() => {
    if (openTimerRef.current !== null) {
      window.clearTimeout(openTimerRef.current);
      openTimerRef.current = null;
    }
    if (closeTimerRef.current !== null) {
      window.clearTimeout(closeTimerRef.current);
      closeTimerRef.current = null;
    }
  }, []);

  const setBubbleOpen = useCallback((next: boolean) => {
    if (openRef.current === next) return;
    openRef.current = next;
    setOpen(next);
    onOpenChangeRef.current?.(next);
  }, []);

  const focusTrigger = useCallback(() => {
    const trigger = triggerRef.current;
    if (!trigger) return;
    if (document.activeElement !== trigger) {
      suppressFocusOpenRef.current = true;
      trigger.focus({ preventScroll: true });
    }
  }, []);

  const closeBubble = useCallback(
    (restoreFocus: boolean) => {
      clearTimers();
      setBubbleOpen(false);
      if (restoreFocus) {
        scheduleFrame(() => {
          focusTrigger();
        });
      }
    },
    [clearTimers, focusTrigger, setBubbleOpen],
  );

  const openBubble = useCallback(
    (focusFirst = false) => {
      if (!canOpenRef.current) return;
      if (hasOpenDialog()) return;
      clearTimers();
      focusFirstRef.current = focusFirst;
      setBubbleOpen(true);
    },
    [clearTimers, setBubbleOpen],
  );

  const scheduleOpen = useCallback(() => {
    if (openRef.current || !canOpenRef.current) return;
    if (
      typeof window.matchMedia === "function" &&
      window.matchMedia("(hover: none)").matches
    ) {
      return;
    }
    if (openTimerRef.current !== null) window.clearTimeout(openTimerRef.current);
    openTimerRef.current = window.setTimeout(() => {
      openTimerRef.current = null;
      if (hoverTriggerRef.current) openBubble(false);
    }, HOVER_OPEN_DELAY_MS);
  }, [openBubble]);

  const scheduleClose = useCallback(() => {
    if (!openRef.current) return;
    if (closeTimerRef.current !== null) window.clearTimeout(closeTimerRef.current);
    closeTimerRef.current = window.setTimeout(() => {
      closeTimerRef.current = null;
      if (hoverTriggerRef.current || hoverPanelRef.current) return;
      const active = document.activeElement;
      if (
        active instanceof Node &&
        (triggerRef.current?.contains(active) || panelRef.current?.contains(active))
      ) {
        return;
      }
      closeBubble(false);
    }, HOVER_CLOSE_DELAY_MS);
  }, [closeBubble]);

  useEffect(
    () => () => {
      clearTimers();
    },
    [clearTimers],
  );

  useEffect(() => {
    if (!open) return;
    function handlePointerDown(event: PointerEvent) {
      const target = event.target;
      if (!(target instanceof Node)) return;
      if (panelRef.current?.contains(target)) return;
      if (triggerRef.current?.contains(target)) {
        if (event.button === 0) return;
        closeBubble(false);
        return;
      }
      closeBubble(false);
    }
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key !== "Escape" || event.defaultPrevented || event.isComposing) {
        return;
      }
      const active = document.activeElement;
      if (active instanceof Node && panelRef.current?.contains(active)) {
        return;
      }
      event.preventDefault();
      event.stopPropagation();
      const wasInTrigger = Boolean(
        active instanceof Node && triggerRef.current?.contains(active),
      );
      closeBubble(wasInTrigger);
    }
    document.addEventListener("pointerdown", handlePointerDown, true);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("pointerdown", handlePointerDown, true);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [closeBubble, open]);

  useLayoutEffect(() => {
    if (!open) return;
    const panel = panelRef.current;
    if (!panel) return;
    let frame = 0;
    const reposition = () => {
      frame = 0;
      const trigger = triggerRef.current;
      if (!trigger || !trigger.isConnected) {
        closeBubble(false);
        return;
      }
      const rect = trigger.getBoundingClientRect();
      const viewportWidth = document.documentElement.clientWidth || window.innerWidth;
      const viewportHeight = window.innerHeight;
      const margin = 12;
      const gap = 12;
      const maxWidth = Math.min(260, Math.max(160, viewportWidth - margin * 2));
      panel.style.width = `${maxWidth}px`;
      panel.style.maxHeight = `${Math.max(120, viewportHeight - margin * 2)}px`;
      const panelRect = panel.getBoundingClientRect();
      const panelWidth = panelRect.width || maxWidth;
      const panelHeight = panelRect.height || Math.min(panel.scrollHeight || 220, 320);
      const rightBoundary = findPushDrawerBoundary(viewportWidth);

      const rightLeft = rect.right + gap;
      const leftLeft = rect.left - gap - panelWidth;
      const canRight = rightLeft + panelWidth <= rightBoundary - margin;
      const canLeft = leftLeft >= margin;
      let placement = "right";
      let left = rightLeft;
      let top = rect.top + rect.height / 2 - panelHeight / 2;

      if (!canRight && canLeft) {
        placement = "left";
        left = leftLeft;
      } else if (!canRight && !canLeft) {
        const belowTop = rect.bottom + gap;
        const aboveTop = rect.top - gap - panelHeight;
        if (belowTop + panelHeight <= viewportHeight - margin) {
          placement = "below";
          top = belowTop;
        } else if (aboveTop >= margin) {
          placement = "above";
          top = aboveTop;
        } else {
          placement = "below";
          top = belowTop;
        }
        left = rect.left + rect.width / 2 - panelWidth / 2;
      }

      const maxLeft = Math.max(margin, rightBoundary - margin - panelWidth);
      left = Math.min(Math.max(margin, left), maxLeft);
      const maxTop = Math.max(margin, viewportHeight - margin - panelHeight);
      top = Math.min(Math.max(margin, top), maxTop);
      panel.dataset.placement = placement;
      panel.style.left = `${Math.round(left)}px`;
      panel.style.top = `${Math.round(top)}px`;
    };
    const schedule = () => {
      if (frame) return;
      frame = scheduleFrame(reposition);
    };
    reposition();
    window.addEventListener("resize", schedule);
    window.addEventListener("scroll", schedule, true);
    const observer =
      typeof ResizeObserver === "undefined" ? null : new ResizeObserver(schedule);
    if (triggerRef.current) observer?.observe(triggerRef.current);
    observer?.observe(panel);
    return () => {
      if (frame) cancelFrame(frame);
      window.removeEventListener("resize", schedule);
      window.removeEventListener("scroll", schedule, true);
      observer?.disconnect();
    };
  }, [closeBubble, open]);

  const focusFirstAction = useCallback(() => {
    const container = listRef.current;
    if (!container) {
      focusFirstRef.current = true;
      return;
    }
    focusFirstRef.current = false;
    const first = container.querySelector<HTMLButtonElement>(
      'button[role="menuitem"]:not(:disabled):not([aria-disabled="true"])',
    );
    (first ?? panelRef.current)?.focus({ preventScroll: true });
  }, []);

  useEffect(() => {
    if (!open || !focusFirstRef.current) return;
    focusFirstAction();
  }, [focusFirstAction, open]);

  const handleMenuKeyboard = useRowActionMenuKeyboard({
    containerRef: listRef,
    onClose: closeBubble,
  });

  function handleItemSelect(item: RowActionItem) {
    if (item.disabled) return;
    closeBubble(true);
    item.onSelect();
  }

  function handleTriggerKeyDown(event: ReactKeyboardEvent<HTMLSpanElement>) {
    if (event.key === "Escape" && openRef.current) {
      event.preventDefault();
      event.stopPropagation();
      closeBubble(true);
      return;
    }
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      if (!canOpen) return;
      event.preventDefault();
      if (openRef.current) focusFirstAction();
      else openBubble(true);
      return;
    }
    if (event.key === "Enter" || event.key === " ") {
      if (event.target !== event.currentTarget) return;
      if (onActivate) {
        event.preventDefault();
        if (openRef.current) closeBubble(false);
        onActivate();
      }
    }
  }

  function handleTriggerClick() {
    if (openRef.current) closeBubble(false);
  }

  function handlePanelKeyDown(event: ReactKeyboardEvent<HTMLDivElement>) {
    handleMenuKeyboard(event);
  }

  return (
    <>
      <span
        ref={triggerRef}
        tabIndex={0}
        className={cn(
          "inline-flex min-w-0 max-w-full items-center rounded-[3px] outline-none focus-visible:shadow-[inset_0_0_0_2px_var(--color-focus)]",
          triggerClassName,
        )}
        aria-label={ariaLabel}
        aria-controls={open ? panelId : undefined}
        onPointerDown={() => {
          pointerFocusRef.current = true;
        }}
        onMouseEnter={() => {
          hoverTriggerRef.current = true;
          scheduleOpen();
        }}
        onMouseLeave={() => {
          hoverTriggerRef.current = false;
          if (openTimerRef.current !== null) {
            window.clearTimeout(openTimerRef.current);
            openTimerRef.current = null;
          }
          scheduleClose();
        }}
        onFocus={() => {
          if (pointerFocusRef.current) {
            pointerFocusRef.current = false;
            return;
          }
          if (suppressFocusOpenRef.current) {
            suppressFocusOpenRef.current = false;
            return;
          }
          openBubble(false);
        }}
        onBlur={(event) => {
          pointerFocusRef.current = false;
          if (
            event.relatedTarget instanceof Node &&
            panelRef.current?.contains(event.relatedTarget)
          ) {
            return;
          }
          if (openRef.current) closeBubble(false);
        }}
        onClick={handleTriggerClick}
        onKeyDown={handleTriggerKeyDown}
      >
        {children}
      </span>
      {open && typeof document !== "undefined"
        ? createPortal(
            <div
              ref={panelRef}
              id={panelId}
              role="menu"
              aria-label={ariaLabel ? `${ariaLabel} 快捷操作` : `${header} 快捷操作`}
              tabIndex={-1}
              className="row-quick-actions fixed z-[90] flex w-[260px] max-w-[calc(100vw-24px)] animate-menu-in flex-col overflow-y-auto rounded-panel border border-line bg-surface p-1.5 shadow-overlay outline-none"
              onMouseEnter={() => {
                hoverPanelRef.current = true;
                if (closeTimerRef.current !== null) {
                  window.clearTimeout(closeTimerRef.current);
                  closeTimerRef.current = null;
                }
              }}
              onMouseLeave={() => {
                hoverPanelRef.current = false;
                scheduleClose();
              }}
              onKeyDown={handlePanelKeyDown}
              onBlur={(event) => {
                if (
                  event.relatedTarget instanceof Node &&
                  event.currentTarget.contains(event.relatedTarget)
                ) {
                  return;
                }
                if (closeTimerRef.current !== null) {
                  window.clearTimeout(closeTimerRef.current);
                  closeTimerRef.current = null;
                }
                if (openRef.current) closeBubble(false);
              }}
            >
              <div className="px-2 pt-1 pb-2 text-[11px] leading-4 text-ink-3">
                {header}
              </div>
              <hr className="mx-1 my-1 h-px border-0 bg-line" />
              <div ref={listRef} className="flex flex-col">
                <RowActionMenuItems
                  groups={[flatItems]}
                  showGroupSeparators={false}
                  onSelect={handleItemSelect}
                />
              </div>
            </div>,
            document.body,
          )
        : null}
    </>
  );
}

export type RowQuickActionsAnchorRef = RefObject<HTMLElement | null>;
