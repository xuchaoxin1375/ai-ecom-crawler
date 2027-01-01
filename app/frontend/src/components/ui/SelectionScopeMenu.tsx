import {
  type KeyboardEvent,
  type ReactNode,
  type RefObject,
  useEffect,
  useId,
  useRef,
  useState,
} from "react";
import { ListChecks } from "lucide-react";
import { cn } from "../../lib/cn";
import { AnchoredPopover, type PopoverDismissReason } from "./AnchoredPopover";

export interface SelectionScopeSummary {
  selected: number;
  inFilter: number;
  outsideFilter: number;
}

export interface SelectionScopeItem {
  key: string;
  label: string;
  description?: string;
  icon?: ReactNode;
  disabled?: boolean;
  disabledReason?: string;
  onSelect: () => void;
}

export interface SelectionScopeMenuProps {
  items: readonly SelectionScopeItem[];
  summary?: SelectionScopeSummary | null;
  note?: string;
  label?: string;
  open?: boolean;
  onOpenChange?: (open: boolean) => void;
  showTrigger?: boolean;
  anchorRef?: RefObject<HTMLElement | null>;
  triggerClassName?: string;
  onBeforeOpen?: () => void;
}

function SelectionScopePanel({
  id,
  label,
  items,
  summary,
  note,
  anchorRef,
  onClose,
}: {
  id?: string;
  label: string;
  items: readonly SelectionScopeItem[];
  summary?: SelectionScopeSummary | null;
  note?: string;
  anchorRef: RefObject<HTMLElement | null>;
  onClose: (reason: "escape" | "action" | "outside" | "blur") => void;
}) {
  const listRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const container = listRef.current;
    if (!container) return;
    const buttons = Array.from(
      container.querySelectorAll<HTMLButtonElement>('[role="menuitem"]'),
    );
    const target =
      buttons.find((button) => button.getAttribute("aria-disabled") !== "true") ??
      buttons[0];
    target?.focus({ preventScroll: true });
  }, []);

  function handleKeyDown(event: KeyboardEvent<HTMLDivElement>) {
    const container = listRef.current;
    if (!container) return;
    const buttons = Array.from(
      container.querySelectorAll<HTMLButtonElement>('[role="menuitem"]'),
    );
    if (buttons.length === 0) return;
    if (event.key === "Tab") {
      onClose("blur");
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
  }

  function handleDismiss(reason: PopoverDismissReason) {
    onClose(reason === "escape" ? "escape" : "outside");
  }

  return (
    <AnchoredPopover
      id={id}
      anchorRef={anchorRef}
      maxWidth={320}
      className="selection-scope-panel flex flex-col p-1.5"
      label={label}
      role="menu"
      onDismiss={handleDismiss}
    >
      {summary ? (
        <div className="mb-1.5 border-b border-line px-2 pt-1 pb-2 text-xs text-ink-2">
          已选 <b className="font-semibold text-ink tabular">{summary.selected}</b>
          {" · "}当前筛选内{" "}
          <b className="font-semibold text-ink tabular">{summary.inFilter}</b>
          {" · "}筛选外{" "}
          <b className="font-semibold text-ink tabular">{summary.outsideFilter}</b>
        </div>
      ) : null}
      {/* eslint-disable-next-line jsx-a11y/no-static-element-interactions -- Menu container handles arrow-key roving focus for its menuitem buttons. */}
      <div
        ref={listRef}
        className="flex flex-col"
        onKeyDown={handleKeyDown}
        onBlur={(event) => {
          if (
            event.relatedTarget instanceof Node &&
            event.currentTarget.contains(event.relatedTarget)
          ) {
            return;
          }
          onClose("blur");
        }}
      >
        {items.map((item) => {
          const disabled = Boolean(item.disabled);
          return (
            <button
              key={item.key}
              type="button"
              role="menuitem"
              className={cn(
                "flex min-h-11 w-full items-start gap-2 rounded-control border-0 bg-transparent px-2 py-2 text-left text-sm transition-colors outline-none hover:bg-surface-muted focus-visible:bg-surface-muted focus-visible:shadow-[inset_0_0_0_2px_var(--color-focus)]",
                disabled ? "cursor-not-allowed" : "cursor-pointer",
              )}
              aria-disabled={disabled || undefined}
              onClick={() => {
                if (disabled) return;
                onClose("action");
                item.onSelect();
              }}
            >
              {item.icon ? (
                <span
                  className={cn(
                    "mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center",
                    disabled ? "text-line-strong" : "text-ink-3",
                  )}
                  aria-hidden="true"
                >
                  {item.icon}
                </span>
              ) : null}
              <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                <span
                  className={cn(
                    "text-sm font-semibold",
                    disabled ? "text-ink-3" : "text-ink",
                  )}
                >
                  {item.label}
                </span>
                {disabled && item.disabledReason ? (
                  <span className="text-xs leading-4 text-ink-3">
                    {item.disabledReason}
                  </span>
                ) : item.description ? (
                  <span className="text-xs leading-4 text-ink-3">
                    {item.description}
                  </span>
                ) : null}
              </span>
            </button>
          );
        })}
      </div>
      {note ? (
        <p className="mt-1.5 border-t border-line px-2 pt-2 text-[11px] leading-4 text-ink-3">
          {note}
        </p>
      ) : null}
    </AnchoredPopover>
  );
}

/**
 * 常驻工具栏“选择范围”菜单：受控/非受控共用同一锚定 role=menu 面板。
 * 未选中也可打开；动作立即执行；禁用项保留 aria-disabled 与可见原因。
 */
export function SelectionScopeMenu({
  items,
  summary,
  note,
  label = "选择范围",
  open,
  onOpenChange,
  showTrigger = true,
  anchorRef,
  triggerClassName,
  onBeforeOpen,
}: SelectionScopeMenuProps) {
  const [internalOpen, setInternalOpen] = useState(false);
  const actualOpen = open ?? internalOpen;
  const triggerRef = useRef<HTMLButtonElement | null>(null);
  const resolvedAnchorRef = anchorRef ?? triggerRef;
  const panelId = useId();

  function setOpen(next: boolean) {
    if (open === undefined) setInternalOpen(next);
    onOpenChange?.(next);
  }

  function restoreFocus() {
    window.requestAnimationFrame(() => {
      resolvedAnchorRef.current?.focus({ preventScroll: true });
    });
  }

  function closeWithReason(reason: "escape" | "action" | "outside" | "blur") {
    setOpen(false);
    if (reason === "escape" || reason === "action") restoreFocus();
  }

  return (
    <>
      {showTrigger ? (
        <button
          ref={triggerRef}
          type="button"
          className={cn(
            "inline-flex h-8 shrink-0 items-center justify-center gap-1.5 whitespace-nowrap rounded-control border border-line-strong bg-surface px-2 text-xs font-medium text-ink transition-colors hover:bg-surface-muted",
            triggerClassName,
          )}
          aria-label={label}
          aria-haspopup="menu"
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
          <ListChecks size={14} aria-hidden="true" />
          <span>{label}</span>
          {summary && summary.selected > 0 ? (
            <span
              className="inline-flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-accent-soft px-1.5 text-[10px] font-bold text-accent"
              aria-hidden="true"
            >
              {summary.selected}
            </span>
          ) : null}
        </button>
      ) : null}
      {actualOpen ? (
        <SelectionScopePanel
          id={panelId}
          label={label}
          items={items}
          summary={summary}
          note={note}
          anchorRef={resolvedAnchorRef}
          onClose={closeWithReason}
        />
      ) : null}
    </>
  );
}
