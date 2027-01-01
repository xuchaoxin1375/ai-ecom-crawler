import {
  Children,
  type ReactNode,
  type RefObject,
  useEffect,
  useId,
  useRef,
  useState,
} from "react";
import { ChevronRight, MoreHorizontal } from "lucide-react";
import { cn } from "../../lib/cn";
import { useMediaQuery } from "../../lib/useMediaQuery";
import { AnchoredPopover } from "./AnchoredPopover";
import { BottomSheet } from "./BottomSheet";

export interface ToolbarMoreSheetItem {
  id: string;
  label: string;
  icon?: ReactNode;
  description?: string;
  badge?: string | number;
  ariaLabel?: string;
  onSelect: () => void;
  disabled?: boolean;
  disabledReason?: string;
}

/**
 * 工具栏“更多操作”承载：桌面锚定气泡、窄屏原生 dialog 底部弹窗。
 * 动作点击先关闭浮层并回焦“更多”，退出动画结束后再执行目标动作。
 */
export function ToolbarMoreSheet({
  open,
  onOpenChange,
  items,
  triggerRef,
  triggerLabel = "更多",
  label = "更多操作",
  title = "更多操作",
  summary,
  triggerBadge,
  onBeforeOpen,
  className,
  triggerClassName,
  showTrigger = true,
  children,
}: {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  items: readonly ToolbarMoreSheetItem[];
  triggerRef?: RefObject<HTMLButtonElement | null>;
  triggerLabel?: string;
  label?: string;
  title?: string;
  summary?: string;
  triggerBadge?: string | number;
  onBeforeOpen?: () => void;
  className?: string;
  triggerClassName?: string;
  showTrigger?: boolean;
  children?: ReactNode;
}) {
  const panelId = useId();
  const isNarrow = useMediaQuery("(max-width: 800px)");
  const localTriggerRef = useRef<HTMLButtonElement | null>(null);
  const effectiveTriggerRef = triggerRef ?? localTriggerRef;
  const [mounted, setMounted] = useState(false);
  const openRef = useRef(open);
  const pendingItemRef = useRef<(() => void) | null>(null);
  const onOpenChangeRef = useRef(onOpenChange);

  useEffect(() => {
    openRef.current = open;
  }, [open]);

  useEffect(() => {
    onOpenChangeRef.current = onOpenChange;
  }, [onOpenChange]);
  const previousNarrowRef = useRef(isNarrow);
  const contentRef = useRef<HTMLDivElement>(null);
  const hasChildren = Children.toArray(children).length > 0;
  const renderSheet = isNarrow && (open || mounted);
  const closing = renderSheet && !open;

  useEffect(() => {
    if (open) {
      // Mount the closing-aware bottom sheet before its first open frame.
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setMounted(true);
    }
  }, [open]);

  useEffect(() => {
    if (previousNarrowRef.current === isNarrow) return;
    previousNarrowRef.current = isNarrow;
    if (openRef.current) onOpenChangeRef.current(false);
  }, [isNarrow]);

  useEffect(() => {
    if (isNarrow || !open) return;
    contentRef.current?.focus({ preventScroll: true });
  }, [isNarrow, open]);

  useEffect(() => {
    if (isNarrow || open || !pendingItemRef.current) return;
    const action = pendingItemRef.current;
    pendingItemRef.current = null;
    action();
  }, [isNarrow, open]);

  useEffect(() => {
    if (!isNarrow || open || mounted || !pendingItemRef.current) return;
    const action = pendingItemRef.current;
    pendingItemRef.current = null;
    action();
  }, [isNarrow, mounted, open]);

  if (!showTrigger && !renderSheet && !(open && !isNarrow)) return null;
  if (showTrigger && items.length === 0 && !hasChildren && !renderSheet && !open) {
    return null;
  }

  function handleToggle() {
    if (open) {
      onOpenChange(false);
      window.requestAnimationFrame(() => {
        effectiveTriggerRef.current?.focus({ preventScroll: true });
      });
      return;
    }
    onBeforeOpen?.();
    onOpenChange(true);
  }

  function handleSheetExited() {
    if (openRef.current) return;
    setMounted(false);
  }

  function selectItem(item: ToolbarMoreSheetItem) {
    if (item.disabled || closing) return;
    pendingItemRef.current = item.onSelect;
    onOpenChange(false);
    if (!isNarrow) {
      window.requestAnimationFrame(() => {
        effectiveTriggerRef.current?.focus({ preventScroll: true });
      });
    }
  }

  function closeByEscape() {
    onOpenChange(false);
    if (!isNarrow) {
      window.requestAnimationFrame(() => {
        effectiveTriggerRef.current?.focus({ preventScroll: true });
      });
    }
  }

  const content = (
    <div
      ref={contentRef}
      tabIndex={-1}
      className="min-h-0 flex-1 overflow-y-auto overscroll-contain outline-none"
    >
      {summary ? <p className="mb-3 text-xs text-ink-3">{summary}</p> : null}
      {hasChildren ? <div className="mb-3 flex flex-col gap-2">{children}</div> : null}
      {items.length > 0 ? (
        <div className="flex flex-col">
          {items.map((item) => {
            const disabled = Boolean(item.disabled);
            return (
              <button
                key={item.id}
                type="button"
                className={cn(
                  "flex min-h-12 w-full items-center gap-3 rounded-control border-0 border-b border-line bg-transparent px-1 py-2.5 text-left text-ink transition-colors last:border-b-0 hover:bg-surface-muted lg:min-h-9",
                  disabled && "cursor-not-allowed",
                )}
                aria-label={item.ariaLabel ?? item.label}
                aria-disabled={disabled || undefined}
                aria-describedby={
                  disabled && item.disabledReason
                    ? `${panelId}-${item.id}-reason`
                    : undefined
                }
                onClick={() => {
                  if (disabled) return;
                  selectItem(item);
                }}
              >
                {item.icon ? (
                  <span
                    className={cn(
                      "inline-flex h-9 w-9 flex-none items-center justify-center rounded-control bg-surface-muted text-ink-2",
                      disabled && "text-ink-3",
                    )}
                    aria-hidden="true"
                  >
                    {item.icon}
                  </span>
                ) : null}
                <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                  <span
                    className={cn(
                      "flex items-center gap-1.5 text-sm font-semibold",
                      disabled ? "text-ink-3" : "text-ink",
                    )}
                  >
                    {item.label}
                    {item.badge !== undefined && item.badge !== 0 ? (
                      <span
                        className="inline-flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-accent-soft px-1.5 text-[10px] font-bold text-accent"
                        aria-hidden="true"
                      >
                        {item.badge}
                      </span>
                    ) : null}
                  </span>
                  {disabled && item.disabledReason ? (
                    <span
                      id={`${panelId}-${item.id}-reason`}
                      className="text-xs leading-5 text-ink-3"
                    >
                      {item.disabledReason}
                    </span>
                  ) : item.description ? (
                    <span className="text-xs leading-5 text-ink-3">
                      {item.description}
                    </span>
                  ) : null}
                </span>
                <ChevronRight
                  size={16}
                  className="flex-none text-ink-3"
                  aria-hidden="true"
                />
              </button>
            );
          })}
        </div>
      ) : null}
    </div>
  );

  const trigger = showTrigger ? (
    <button
      ref={effectiveTriggerRef}
      type="button"
      className={cn(
        "inline-flex h-8 shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-control border border-line-strong bg-surface px-2 text-xs font-medium text-ink transition-colors hover:bg-surface-muted",
        triggerClassName,
      )}
      aria-label={label}
      aria-haspopup="dialog"
      aria-expanded={open}
      aria-controls={open ? panelId : undefined}
      title={label}
      onClick={handleToggle}
    >
      <MoreHorizontal size={15} aria-hidden="true" /> {triggerLabel}
      {triggerBadge !== undefined && triggerBadge !== 0 ? (
        <span
          className="inline-flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-accent-soft px-1.5 text-[10px] font-bold text-accent"
          aria-hidden="true"
        >
          {triggerBadge}
        </span>
      ) : null}
    </button>
  ) : null;

  const desktopPanel =
    !isNarrow && open ? (
      <AnchoredPopover
        id={panelId}
        anchorRef={effectiveTriggerRef}
        maxWidth={360}
        className="toolbar-more-panel flex flex-col p-3.5"
        label={title}
        onDismiss={(reason) => {
          if (reason === "escape") closeByEscape();
          else onOpenChange(false);
        }}
      >
        {content}
      </AnchoredPopover>
    ) : null;

  const sheet = renderSheet ? (
    <BottomSheet
      id={panelId}
      title={title}
      closeLabel={`关闭${title}`}
      className="toolbar-sheet"
      closing={closing}
      onClose={() => {
        if (!closing) onOpenChange(false);
      }}
      onExited={handleSheetExited}
    >
      {content}
    </BottomSheet>
  ) : null;

  if (!showTrigger) {
    return (
      <>
        {desktopPanel}
        {sheet}
      </>
    );
  }

  return (
    <div className={cn("relative flex-none", className)}>
      {trigger}
      {desktopPanel}
      {sheet}
    </div>
  );
}
