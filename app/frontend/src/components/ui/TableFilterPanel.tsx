import {
  type ReactNode,
  type RefObject,
  useEffect,
  useId,
  useRef,
  useState,
} from "react";
import { ListFilter, X } from "lucide-react";
import { cn } from "../../lib/cn";
import { useMediaQuery } from "../../lib/useMediaQuery";
import { AnchoredPopover } from "./AnchoredPopover";
import { BottomSheet } from "./BottomSheet";
import { Button } from "./Button";

export interface TableFilterPanelProps {
  /** Accessible name for both trigger and panel. */
  label?: string;
  title?: string;
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  showTrigger?: boolean;
  anchorRef?: RefObject<HTMLElement | null>;
  triggerClassName?: string;
  /** Number of applied filter conditions; renders a count badge and accessible count. */
  activeCount?: number;
  onBeforeOpen?: () => void;
  /** Commits the draft conditions; the panel closes and restores focus to the trigger. */
  onApply: () => void;
  /** Clears applied and draft conditions; the panel stays open. */
  onClear: () => void;
  applyDisabled?: boolean;
  clearDisabled?: boolean;
  summary?: ReactNode;
  children: ReactNode;
  narrowQuery?: string;
}

/**
 * Shared on-demand table filter panel: desktop anchored popover and narrow
 * native modal bottom sheet share the same footer actions and trigger.
 * Draft state belongs to the host; this component owns open/focus/dismiss.
 */
export function TableFilterPanel({
  label = "筛选",
  title = "筛选",
  open,
  onOpenChange,
  showTrigger = true,
  anchorRef,
  triggerClassName,
  activeCount = 0,
  onBeforeOpen,
  onApply,
  onClear,
  applyDisabled = false,
  clearDisabled = false,
  summary,
  children,
  narrowQuery = "(max-width: 800px)",
}: TableFilterPanelProps) {
  const isNarrow = useMediaQuery(narrowQuery);
  const [internalOpen, setInternalOpen] = useState(false);
  const actualOpen = open ?? internalOpen;
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const contentRef = useRef<HTMLDivElement | null>(null);
  const panelId = useId();
  const resolvedAnchorRef = anchorRef ?? triggerRef;

  function setOpen(next: boolean) {
    if (open === undefined) setInternalOpen(next);
    onOpenChange?.(next);
  }

  function focusTrigger() {
    window.requestAnimationFrame(() => {
      if (triggerRef.current?.isConnected) {
        triggerRef.current.focus({ preventScroll: true });
      }
    });
  }

  function closeAndRestore() {
    setOpen(false);
    focusTrigger();
  }

  function handleApply() {
    if (applyDisabled) return;
    onApply();
    closeAndRestore();
  }

  useEffect(() => {
    if (!actualOpen || isNarrow) return;
    const first = contentRef.current?.querySelector<HTMLElement>(
      "input:not([disabled]), select:not([disabled]), textarea:not([disabled]), button:not([disabled]), [tabindex]:not([tabindex='-1'])",
    );
    first?.focus({ preventScroll: true });
  }, [actualOpen, isNarrow]);

  const trigger = showTrigger ? (
    <button
      ref={triggerRef}
      type="button"
      className={cn(
        "inline-flex h-10 shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-control border border-line-strong bg-surface px-2 text-xs font-medium text-ink transition-colors hover:bg-surface-muted lg:h-8",
        triggerClassName,
      )}
      aria-label={activeCount > 0 ? `${label}（已应用 ${activeCount} 项）` : label}
      aria-haspopup="dialog"
      aria-expanded={actualOpen}
      aria-controls={actualOpen ? panelId : undefined}
      title={label}
      onClick={() => {
        if (actualOpen) {
          setOpen(false);
          return;
        }
        onBeforeOpen?.();
        setOpen(true);
      }}
    >
      <ListFilter size={14} aria-hidden="true" />
      <span>{label}</span>
      {activeCount > 0 ? (
        <span
          className="inline-flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-accent-soft px-1.5 text-[10px] font-bold text-accent"
          aria-hidden="true"
        >
          {activeCount}
        </span>
      ) : null}
    </button>
  ) : null;

  const footer = (
    <>
      {summary ? (
        <div className="mr-auto min-w-0 text-xs text-ink-3">{summary}</div>
      ) : null}
      <Button
        size="sm"
        variant="ghost"
        className="gap-1 px-2"
        disabled={clearDisabled}
        onClick={onClear}
      >
        <X size={13} aria-hidden="true" />
        清除全部
      </Button>
      <Button
        size="sm"
        variant="primary"
        className="gap-1 px-3"
        disabled={applyDisabled}
        onClick={handleApply}
      >
        应用
      </Button>
    </>
  );

  const fields = (
    <div ref={contentRef} className="flex flex-col gap-3">
      {children}
    </div>
  );

  if (isNarrow) {
    return (
      <>
        {trigger}
        {actualOpen ? (
          <BottomSheet
            id={panelId}
            title={title}
            closeLabel={`关闭${title}`}
            className="table-filter-sheet"
            footer={footer}
            onClose={() => setOpen(false)}
          >
            {fields}
          </BottomSheet>
        ) : null}
      </>
    );
  }

  return (
    <>
      {trigger}
      {actualOpen ? (
        <AnchoredPopover
          id={panelId}
          anchorRef={resolvedAnchorRef}
          maxWidth={420}
          className="table-filter-panel flex flex-col p-3.5"
          label={title}
          onDismiss={(reason) => {
            setOpen(false);
            if (reason === "escape") focusTrigger();
          }}
        >
          <div className="mb-2 flex flex-none items-center justify-between gap-2.5">
            <div className="text-sm font-semibold text-ink">{title}</div>
          </div>
          {fields}
          <div className="mt-3 flex flex-none flex-wrap items-center justify-end gap-2 border-t border-line pt-3">
            {footer}
          </div>
        </AnchoredPopover>
      ) : null}
    </>
  );
}
