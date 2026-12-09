import { useEffect, useRef, type ReactNode } from "react";

import { cn } from "../../lib/cn";

export interface TabItem<K extends string = string> {
  key: K;
  label: ReactNode;
  count?: number;
}

interface TabsProps<K extends string> {
  items: readonly TabItem<K>[];
  value: K;
  onChange: (value: K) => void;
  ariaLabel: string;
  counts?: Partial<Record<K, number>>;
  className?: string;
  /** sm keeps a 32px desktop height for toolbars; touch height stays 44px. */
  size?: "sm" | "md";
}

/**
 * Segmented tabs for parallel views of the same object or page.
 *
 * The buttons implement the tablist keyboard contract: arrows wrap, Home and
 * End jump to the ends, and only the selected tab is in the tab order.
 */
export function Tabs<K extends string>({
  items,
  value,
  onChange,
  ariaLabel,
  counts,
  className,
  size = "md",
}: TabsProps<K>) {
  const index = items.findIndex((item) => item.key === value);
  const listRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    // Narrow screens scroll the tab strip; keep the selected tab in view
    // instead of leaving the active view's label off-screen.
    const selected = listRef.current?.querySelector<HTMLElement>(
      '[role="tab"][aria-selected="true"]',
    );
    selected?.scrollIntoView?.({ block: "nearest", inline: "nearest" });
  }, [value]);

  function move(next: number) {
    if (!items.length) return;
    const target = items[(next + items.length) % items.length];
    if (target) onChange(target.key);
  }

  return (
    <div
      ref={listRef}
      role="tablist"
      aria-label={ariaLabel}
      className={cn(
        "flex gap-1 overflow-x-auto rounded-panel border border-line bg-surface-muted p-1",
        className,
      )}
    >
      {items.map((item) => {
        const selected = item.key === value;
        const count = item.count ?? counts?.[item.key];
        return (
          <button
            key={item.key}
            type="button"
            role="tab"
            data-tab-key={item.key}
            aria-selected={selected}
            tabIndex={selected ? 0 : -1}
            onClick={() => onChange(item.key)}
            onKeyDown={(event) => {
              if (event.key === "ArrowRight") {
                event.preventDefault();
                move(index + 1);
              } else if (event.key === "ArrowLeft") {
                event.preventDefault();
                move(index - 1);
              } else if (event.key === "Home") {
                event.preventDefault();
                onChange(items[0].key);
              } else if (event.key === "End") {
                event.preventDefault();
                onChange(items[items.length - 1].key);
              } else if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                onChange(item.key);
              }
            }}
            className={cn(
              size === "sm"
                ? "shrink-0 rounded-control px-2.5 py-2.5 text-xs sm:py-1"
                : "shrink-0 rounded-control px-3 py-1.5 text-sm",
              selected
                ? "bg-surface font-semibold text-ink shadow-raised"
                : "text-ink-2 hover:bg-surface hover:text-ink",
            )}
          >
            {item.label}
            {count ? (
              <span className="ml-1.5 text-[11px] text-ink-3">{count}</span>
            ) : null}
          </button>
        );
      })}
    </div>
  );
}
