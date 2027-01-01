import { type FormEvent, useEffect, useId, useState } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { buildPaginationItems, clampPage } from "./pagination";

export function TablePagination({
  page,
  totalPages,
  onPageChange,
  label = "分页",
  disabled = false,
}: {
  page: number;
  totalPages: number;
  onPageChange: (page: number) => void;
  label?: string;
  disabled?: boolean;
}) {
  const safeTotal = Math.max(1, Math.floor(totalPages) || 1);
  const safePage = clampPage(page, safeTotal);
  const items = buildPaginationItems(safePage, safeTotal);
  const [jumpValue, setJumpValue] = useState(String(safePage));
  const inputId = useId();

  useEffect(() => {
    // eslint-disable-next-line react-hooks/set-state-in-effect
    setJumpValue(String(safePage));
  }, [safePage]);

  function goTo(target: number) {
    if (disabled) return;
    const next = clampPage(target, safeTotal);
    if (next !== safePage) onPageChange(next);
  }

  function handleJump(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (disabled) return;
    const raw = jumpValue.trim();
    if (!/^\d+$/.test(raw)) {
      setJumpValue(String(safePage));
      return;
    }
    const target = clampPage(Number(raw), safeTotal);
    setJumpValue(String(target));
    if (target !== safePage) onPageChange(target);
  }

  const pageButtonClass =
    "inline-flex h-7 min-w-7 items-center justify-center rounded-control border px-1.5 text-xs tabular transition-colors disabled:cursor-not-allowed disabled:opacity-40";

  return (
    <nav className="flex flex-wrap items-center gap-1" aria-label={label}>
      <button
        className={`${pageButtonClass} border-line bg-surface text-ink-2 hover:bg-surface-muted enabled:hover:border-line-strong`}
        type="button"
        aria-label="上一页"
        disabled={disabled || safePage <= 1}
        onClick={() => goTo(safePage - 1)}
      >
        <ChevronLeft size={13} aria-hidden="true" />
      </button>
      {items.map((item) =>
        item.type === "ellipsis" ? (
          <span
            className="inline-flex h-7 min-w-5 items-center justify-center text-xs text-ink-3 select-none"
            key={`ellipsis-${item.side}`}
            aria-hidden="true"
          >
            …
          </span>
        ) : (
          <button
            className={`${pageButtonClass} ${
              item.page === safePage
                ? "border-accent bg-accent font-semibold text-white"
                : "border-line bg-surface text-ink-2 hover:bg-surface-muted"
            }`}
            type="button"
            key={item.page}
            aria-current={item.page === safePage ? "page" : undefined}
            aria-label={`第 ${item.page} 页`}
            disabled={disabled}
            onClick={() => goTo(item.page)}
          >
            {item.page}
          </button>
        ),
      )}
      <button
        className={`${pageButtonClass} border-line bg-surface text-ink-2 hover:bg-surface-muted`}
        type="button"
        aria-label="下一页"
        disabled={disabled || safePage >= safeTotal}
        onClick={() => goTo(safePage + 1)}
      >
        <ChevronRight size={13} aria-hidden="true" />
      </button>
      {safeTotal > 1 ? (
        <form
          className="ml-1 inline-flex items-center gap-1 text-xs whitespace-nowrap"
          onSubmit={handleJump}
        >
          <label className="whitespace-nowrap" htmlFor={inputId}>
            跳至
          </label>
          <input
            id={inputId}
            className="h-7 w-11 rounded-control border border-line bg-surface px-1 text-center text-xs tabular text-ink focus-visible:outline-2 focus-visible:-outline-offset-1 focus-visible:outline-focus disabled:opacity-50"
            type="text"
            inputMode="numeric"
            autoComplete="off"
            aria-label={`跳转到页码（1–${safeTotal}）`}
            value={jumpValue}
            disabled={disabled}
            onChange={(event) => setJumpValue(event.target.value)}
            onBlur={() => {
              if (!/^\d+$/.test(jumpValue.trim())) setJumpValue(String(safePage));
            }}
          />
          <span className="whitespace-nowrap">/ {safeTotal} 页</span>
          <button
            className={`${pageButtonClass} border-line bg-surface px-2 text-ink-2 hover:bg-surface-muted`}
            type="submit"
            disabled={disabled}
          >
            跳转
          </button>
        </form>
      ) : null}
    </nav>
  );
}
