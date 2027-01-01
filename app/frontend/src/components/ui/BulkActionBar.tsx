import {
  useEffect,
  useId,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type ReactNode,
  type RefObject,
} from "react";
import { ArrowLeftRight, RefreshCw, X } from "lucide-react";
import { cn } from "../../lib/cn";
import { useMediaQuery } from "../../lib/useMediaQuery";
import { AnchoredPopover } from "./AnchoredPopover";
import { DisabledReasonTip, useDisabledActionTip } from "./DisabledReasonTip";

export interface BulkAction {
  key: string;
  label: string;
  icon?: ReactNode;
  onClick: () => void;
  disabled?: boolean;
  danger?: boolean;
  /** Explains why the action is disabled without adding visible copy. */
  hint?: string;
  /** Accessible disabled reason bubble; replaces native title. */
  disabledReason?: string;
}

export interface BulkInvertAction {
  count: number;
  onClick: () => void;
  disabled?: boolean;
  disabledReason?: string;
}

interface BulkActionBarProps {
  count: number;
  noun: string;
  hiddenCount?: number;
  /** Text after the hidden count; defaults to "个不在当前筛选". */
  hiddenLabel?: string;
  /** Shows the in-filter/outside-filter breakdown even when outside count is 0. */
  showFilterBreakdown?: boolean;
  actions: BulkAction[];
  invert?: BulkInvertAction;
  onClear: () => void;
  busy?: boolean;
  /** Key of the action currently running; other actions stay disabled without spinners. */
  busyAction?: string;
  /** `docked` stops above the sticky table footer; `floating` preserves legacy behavior. */
  dock?: "floating" | "docked";
  className?: string;
}

const secondaryButtonClass =
  "inline-flex h-8 items-center justify-center gap-1.5 whitespace-nowrap rounded-control border border-line-strong bg-surface px-2.5 text-xs font-medium text-ink transition-colors hover:bg-surface-muted disabled:pointer-events-none disabled:opacity-50 aria-disabled:cursor-not-allowed aria-disabled:border-line aria-disabled:bg-surface-muted aria-disabled:text-ink-3";

function actionButtonClass(action: BulkAction) {
  if (action.danger) {
    return cn(
      secondaryButtonClass,
      "border-transparent bg-transparent text-danger hover:bg-danger-soft hover:text-danger aria-disabled:text-ink-3 aria-disabled:hover:bg-transparent",
    );
  }
  return secondaryButtonClass;
}

function CompactBulkMenu({
  triggerRef,
  summary,
  breakdown,
  noun,
  invert,
  actions,
  onClear,
  busy,
  busyAction,
  onClose,
}: {
  triggerRef: RefObject<HTMLButtonElement | null>;
  summary: string;
  breakdown?: string;
  noun: string;
  invert?: BulkInvertAction;
  actions: BulkAction[];
  onClear: () => void;
  busy: boolean;
  busyAction?: string;
  onClose: (restoreFocus: boolean) => void;
}) {
  const listRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    const buttons = Array.from(
      listRef.current?.querySelectorAll<HTMLButtonElement>('[role="menuitem"]') ?? [],
    );
    const target =
      buttons.find((button) => button.getAttribute("aria-disabled") !== "true") ??
      buttons[0];
    target?.focus({ preventScroll: true });
  }, []);

  function runAndClose(action: () => void) {
    onClose(true);
    action();
  }

  function handleKeyDown(event: ReactKeyboardEvent<HTMLDivElement>) {
    const buttons = Array.from(
      listRef.current?.querySelectorAll<HTMLButtonElement>('[role="menuitem"]') ?? [],
    );
    if (buttons.length === 0) return;
    if (event.key === "Tab") {
      onClose(false);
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

  function item(
    key: string,
    label: string,
    opts: {
      description?: string;
      disabledReason?: string;
      danger?: boolean;
      icon?: ReactNode;
      onClick: () => void;
    },
  ) {
    const disabled = Boolean(opts.disabledReason) || busy;
    const reason = busy
      ? (opts.disabledReason ?? "操作进行中，请稍候")
      : opts.disabledReason;
    return (
      <button
        key={key}
        type="button"
        role="menuitem"
        className={cn(
          "flex min-h-11 w-full items-start gap-2 rounded-control border-0 bg-transparent px-2 py-2 text-left text-sm transition-colors outline-none hover:bg-surface-muted focus-visible:bg-surface-muted focus-visible:shadow-[inset_0_0_0_2px_var(--color-focus)]",
          disabled ? "cursor-not-allowed" : "cursor-pointer",
          opts.danger && !disabled
            ? "text-danger"
            : disabled
              ? "text-ink-3"
              : "text-ink",
        )}
        aria-disabled={disabled || undefined}
        onClick={() => {
          if (disabled) return;
          runAndClose(opts.onClick);
        }}
      >
        {opts.icon ? (
          <span
            className={cn(
              "mt-0.5 flex h-4 w-4 shrink-0 items-center justify-center",
              opts.danger && !disabled ? "text-danger" : "text-ink-3",
            )}
            aria-hidden="true"
          >
            {opts.icon}
          </span>
        ) : null}
        <span className="flex min-w-0 flex-1 flex-col gap-0.5">
          <span className="font-semibold">{label}</span>
          {disabled && reason ? (
            <span className="text-xs leading-4 text-ink-3">{reason}</span>
          ) : opts.description ? (
            <span className="text-xs leading-4 text-ink-3">{opts.description}</span>
          ) : null}
        </span>
      </button>
    );
  }

  return (
    <AnchoredPopover
      anchorRef={triggerRef}
      maxWidth={320}
      className="bulk-menu-panel flex flex-col p-1.5"
      label="批量操作"
      role="menu"
      onDismiss={(reason) => onClose(reason === "escape")}
    >
      <div className="mb-1.5 border-b border-line px-2 pt-1 pb-2 text-xs leading-5 text-ink-2">
        <p className="font-semibold text-ink">{summary}</p>
        {breakdown ? <p className="text-ink-3">{breakdown}</p> : null}
      </div>
      {/* eslint-disable-next-line jsx-a11y/no-static-element-interactions -- Menu container forwards keyboard navigation and focus-out dismissal to its menuitem buttons. */}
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
          onClose(false);
        }}
      >
        {invert
          ? item("invert", `反选当前页（${invert.count}）`, {
              icon: <ArrowLeftRight size={14} />,
              disabledReason:
                invert.disabledReason ??
                (invert.disabled ? "当前页没有可选择的条目" : undefined),
              description: `切换当前页 ${invert.count} ${noun}的勾选状态，其他已选保持不变`,
              onClick: invert.onClick,
            })
          : null}
        {actions.map((action) =>
          item(action.key, action.label, {
            icon:
              busyAction === action.key ? (
                <RefreshCw size={13} className="animate-spin" />
              ) : (
                action.icon
              ),
            disabledReason:
              action.disabledReason ??
              (action.disabled
                ? (action.hint ?? "当前操作不可用")
                : busy
                  ? "操作进行中，请稍候"
                  : undefined),
            danger: action.danger,
            onClick: action.onClick,
          }),
        )}
        {item("clear", "清除选择", {
          icon: <X size={14} />,
          disabledReason: busy ? "操作进行中，请稍候" : undefined,
          onClick: onClear,
        })}
      </div>
    </AnchoredPopover>
  );
}

export function BulkActionBar({
  count,
  noun,
  hiddenCount = 0,
  hiddenLabel = "个不在当前筛选",
  showFilterBreakdown = false,
  actions,
  invert,
  onClear,
  busy = false,
  busyAction,
  dock = "floating",
  className,
}: BulkActionBarProps) {
  const isNarrow = useMediaQuery("(max-width: 800px)");
  const [menuOpen, setMenuOpen] = useState(false);
  const menuButtonRef = useRef<HTMLButtonElement | null>(null);
  const tip = useDisabledActionTip();
  const breakdownId = useId();
  const inFilter = Math.max(0, count - hiddenCount);
  const showBreakdown = showFilterBreakdown || hiddenCount > 0;
  const breakdown = showBreakdown
    ? `当前筛选内 ${inFilter} ${noun} · 筛选外 ${hiddenCount} ${noun}`
    : "";

  useEffect(() => {
    if (count === 0) {
      // Reset the narrow menu when the selection empties so it does not reopen later.
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setMenuOpen(false);
    }
  }, [count]);

  if (count === 0) return null;

  const summary = `已选 ${count} ${noun}`;

  function openTip(key: string, reason: string, element: HTMLElement) {
    tip.show({ key, reason, anchor: element });
  }

  const outerClass = cn(
    isNarrow
      ? "fixed right-3 bottom-[calc(12px+var(--sticky-footer-height,0px))] left-3 z-40"
      : dock === "docked"
        ? "sticky bottom-[calc(var(--sticky-footer-height,0px)+12px)] z-[7] mx-auto mb-2 w-fit max-w-[calc(100%-16px)] px-2"
        : "fixed bottom-4 left-1/2 z-30 w-[min(760px,calc(100vw-32px))] -translate-x-1/2 animate-bulk-in lg:bottom-6 lg:left-[calc(50%+var(--sidebar-slot)/2)] lg:w-[min(760px,calc(100vw-var(--sidebar-slot)-64px))]",
    className,
  );

  if (isNarrow) {
    return (
      <div className={outerClass} role="region" aria-label="批量操作">
        <div
          className="flex items-center gap-2 rounded-panel border border-line bg-surface px-3 py-2.5 shadow-overlay"
          role="toolbar"
          aria-label="批量操作"
          aria-busy={busy || undefined}
        >
          <div className="min-w-0 flex-1 text-sm text-ink" role="status">
            <p className="font-semibold">
              已选 <span className="tabular">{count}</span> {noun}
            </p>
            <p className="text-[11px] leading-4 text-ink-3">
              当前筛选内 {inFilter} · 筛选外 {hiddenCount}
            </p>
          </div>
          <button
            ref={menuButtonRef}
            type="button"
            className="inline-flex h-11 min-w-11 shrink-0 items-center justify-center rounded-control border border-line-strong bg-surface px-3 text-sm font-medium text-ink transition-colors hover:bg-surface-muted"
            aria-haspopup="menu"
            aria-expanded={menuOpen}
            aria-label="操作"
            onClick={() => setMenuOpen((open) => !open)}
          >
            操作
          </button>
          {menuOpen ? (
            <CompactBulkMenu
              triggerRef={menuButtonRef}
              summary={summary}
              breakdown={breakdown}
              noun={noun}
              invert={invert}
              actions={actions}
              onClear={onClear}
              busy={busy}
              busyAction={busyAction}
              onClose={(restoreFocus) => {
                setMenuOpen(false);
                if (restoreFocus) {
                  window.requestAnimationFrame(() => {
                    menuButtonRef.current?.focus({ preventScroll: true });
                  });
                }
              }}
            />
          ) : null}
        </div>
      </div>
    );
  }

  const innerClass =
    dock === "docked"
      ? "relative flex flex-wrap items-center gap-2 rounded-panel border border-line bg-surface px-3 py-2.5 shadow-overlay sm:gap-2.5 sm:px-4"
      : "relative flex flex-wrap items-center gap-2 rounded-panel border border-line bg-surface px-3 py-2.5 pr-10 shadow-overlay sm:gap-3 sm:px-4 sm:py-3 sm:pr-12";

  return (
    <div className={outerClass} role="region" aria-label="批量操作">
      <div
        className={innerClass}
        role="toolbar"
        aria-label="批量操作"
        aria-busy={busy || undefined}
      >
        <p className="min-w-0 text-sm text-ink" role="status">
          {summary}
          {showBreakdown ? (
            <span className="text-ink-3">
              （当前筛选内 <span className="tabular">{inFilter}</span> · 筛选外{" "}
              <span className="tabular">{hiddenCount}</span>）
            </span>
          ) : hiddenCount > 0 ? (
            <span className="text-ink-3">
              （其中 {hiddenCount} {hiddenLabel}）
            </span>
          ) : null}
        </p>

        <span className="hidden h-5 w-px bg-line sm:block" aria-hidden="true" />

        <div className="flex min-w-0 flex-wrap items-center gap-1.5">
          {invert
            ? (() => {
                const disabled = busy || invert.disabled || invert.count === 0;
                const reason =
                  invert.disabledReason ??
                  (invert.count === 0
                    ? "当前页没有可选择的条目"
                    : busy
                      ? "操作进行中，请稍候"
                      : invert.disabled
                        ? "当前操作不可用"
                        : undefined);
                const key = "invert-page";
                const activeTip = tip.state?.key === key ? tip.state : null;
                return (
                  <button
                    type="button"
                    className={secondaryButtonClass}
                    aria-disabled={disabled || undefined}
                    aria-describedby={activeTip ? breakdownId : undefined}
                    disabled={disabled && !reason ? true : undefined}
                    onClick={(event) => {
                      if (disabled) {
                        if (reason) openTip(key, reason, event.currentTarget);
                        return;
                      }
                      invert.onClick();
                    }}
                    onMouseEnter={(event) => {
                      if (disabled && reason) openTip(key, reason, event.currentTarget);
                    }}
                    onMouseLeave={() => {
                      if (tip.state?.key === key) tip.close();
                    }}
                    onFocus={(event) => {
                      if (disabled && reason) openTip(key, reason, event.currentTarget);
                    }}
                    onBlur={() => {
                      if (tip.state?.key === key) tip.close();
                    }}
                  >
                    <ArrowLeftRight size={13} aria-hidden="true" />
                    反选当前页（{invert.count}）
                  </button>
                );
              })()
            : null}

          {actions.map((action) => {
            const busyThis = busyAction === action.key;
            const disabled = busy || action.disabled;
            const nativeDisabled = disabled && !action.disabledReason;
            const activeTip = tip.state?.key === action.key ? tip.state : null;
            return (
              <button
                key={action.key}
                type="button"
                className={actionButtonClass(action)}
                disabled={nativeDisabled || undefined}
                aria-disabled={disabled && action.disabledReason ? true : undefined}
                aria-describedby={
                  activeTip && action.disabledReason ? breakdownId : undefined
                }
                title={action.disabledReason ? undefined : action.hint}
                onClick={(event) => {
                  if (disabled) {
                    if (action.disabledReason) {
                      openTip(action.key, action.disabledReason, event.currentTarget);
                    }
                    return;
                  }
                  action.onClick();
                }}
                onMouseEnter={(event) => {
                  if (disabled && action.disabledReason) {
                    openTip(action.key, action.disabledReason, event.currentTarget);
                  }
                }}
                onMouseLeave={() => {
                  if (tip.state?.key === action.key) tip.close();
                }}
                onFocus={(event) => {
                  if (disabled && action.disabledReason) {
                    openTip(action.key, action.disabledReason, event.currentTarget);
                  }
                }}
                onBlur={() => {
                  if (tip.state?.key === action.key) tip.close();
                }}
              >
                {busyThis ? (
                  <RefreshCw size={13} className="animate-spin" aria-hidden="true" />
                ) : (
                  action.icon
                )}
                {action.label}
              </button>
            );
          })}
        </div>

        <button
          type="button"
          className={cn(
            "flex h-7 w-7 shrink-0 items-center justify-center rounded-control text-ink-3 transition-colors hover:bg-surface-muted hover:text-ink disabled:opacity-40",
            dock === "floating" && "absolute top-1/2 right-2 -translate-y-1/2",
            dock === "docked" && "ml-auto",
          )}
          aria-label="清除选择"
          title="清除选择"
          onClick={onClear}
          disabled={busy}
        >
          <X size={15} aria-hidden="true" />
        </button>
        {tip.state ? (
          <DisabledReasonTip
            id={breakdownId}
            anchorRef={{ current: tip.state.anchor }}
            reason={tip.state.reason}
            onDismiss={tip.close}
          />
        ) : null}
      </div>
    </div>
  );
}
