import {
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
  type KeyboardEvent as ReactKeyboardEvent,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
} from "react";
import { GripVertical } from "lucide-react";

import { cn } from "../../lib/cn";

const HANDLE_WIDTH = 9;
const STORAGE_VERSION = 1;

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

function readWidth(
  storageKey: string,
  fallback: number,
  min: number,
  max: number,
): number {
  try {
    const raw = localStorage.getItem(
      `ecom.split.${storageKey}.width.v${STORAGE_VERSION}`,
    );
    const parsed = raw ? Number(raw) : Number.NaN;
    return Number.isFinite(parsed) ? clamp(parsed, min, max) : fallback;
  } catch {
    return fallback;
  }
}

function writeWidth(storageKey: string, width: number): void {
  try {
    localStorage.setItem(
      `ecom.split.${storageKey}.width.v${STORAGE_VERSION}`,
      String(Math.round(width)),
    );
  } catch {
    // Width preference is optional; the current width still works.
  }
}

interface SplitPaneProps {
  /** Stable localStorage key; include the page/object name. */
  storageKey: string;
  aside: ReactNode;
  children: ReactNode;
  asideLabel?: string;
  defaultWidth?: number;
  minWidth?: number;
  maxWidth?: number;
  /** Keep the main surface wide enough for the table/card breakpoint. */
  minMainWidth?: number;
  className?: string;
}

/**
 * Accessible desktop split pane with a draggable, keyboard-operable separator.
 * The aside stacks above the main surface below the `xl` breakpoint.
 *
 * Width is persisted per storageKey. The maximum is also capped by the
 * container width so the main surface keeps its minimum readable width.
 */
export function SplitPane({
  storageKey,
  aside,
  children,
  asideLabel = "调整侧栏宽度",
  defaultWidth = 280,
  minWidth = 160,
  maxWidth = 360,
  minMainWidth = 740,
  className,
}: SplitPaneProps) {
  const [width, setWidth] = useState(() =>
    readWidth(storageKey, defaultWidth, minWidth, maxWidth),
  );
  const [dragging, setDragging] = useState(false);
  const [available, setAvailable] = useState(0);
  const containerRef = useRef<HTMLDivElement>(null);
  const dragRef = useRef({ startX: 0, startWidth: 0 });

  const availableMax =
    available > 0 ? available - minMainWidth - HANDLE_WIDTH : maxWidth;
  const effectiveMax = Math.max(minWidth, Math.min(maxWidth, availableMax));
  const visibleWidth = clamp(width, minWidth, effectiveMax);

  useLayoutEffect(() => {
    const element = containerRef.current;
    if (!element) return;
    const update = () => setAvailable(element.clientWidth);
    update();
    if (typeof ResizeObserver === "undefined") {
      window.addEventListener("resize", update);
      return () => window.removeEventListener("resize", update);
    }
    const observer = new ResizeObserver(update);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  function persist(next: number) {
    const clamped = clamp(next, minWidth, effectiveMax);
    setWidth(clamped);
    writeWidth(storageKey, clamped);
  }

  function onPointerDown(event: ReactPointerEvent<HTMLButtonElement>) {
    if (event.button !== 0) return;
    event.preventDefault();
    event.currentTarget.focus();
    event.currentTarget.setPointerCapture?.(event.pointerId);
    dragRef.current = { startX: event.clientX, startWidth: visibleWidth };
    setDragging(true);
  }

  function onPointerMove(event: ReactPointerEvent<HTMLButtonElement>) {
    if (!dragging) return;
    const next = clamp(
      dragRef.current.startWidth + event.clientX - dragRef.current.startX,
      minWidth,
      effectiveMax,
    );
    setWidth(next);
  }

  function onPointerUp(event: ReactPointerEvent<HTMLButtonElement>) {
    if (!dragging) return;
    setDragging(false);
    event.currentTarget.releasePointerCapture?.(event.pointerId);
    const next = clamp(
      dragRef.current.startWidth + event.clientX - dragRef.current.startX,
      minWidth,
      effectiveMax,
    );
    writeWidth(storageKey, next);
  }

  function onKeyDown(event: ReactKeyboardEvent<HTMLButtonElement>) {
    const step = event.shiftKey ? 32 : 8;
    if (event.key === "ArrowLeft") {
      event.preventDefault();
      persist(visibleWidth - step);
    } else if (event.key === "ArrowRight") {
      event.preventDefault();
      persist(visibleWidth + step);
    } else if (event.key === "Home") {
      event.preventDefault();
      persist(minWidth);
    } else if (event.key === "End") {
      event.preventDefault();
      persist(effectiveMax);
    } else if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      persist(defaultWidth);
    }
  }

  return (
    <div
      ref={containerRef}
      style={{ "--split-aside-width": `${visibleWidth}px` } as CSSProperties}
      className={cn(
        "grid grid-cols-1 gap-2 xl:grid-cols-[var(--split-aside-width)_9px_minmax(0,1fr)] xl:gap-0",
        dragging && "select-none",
        className,
      )}
    >
      <div className="min-w-0">{aside}</div>
      <button
        type="button"
        // eslint-disable-next-line jsx-a11y/no-interactive-element-to-noninteractive-role -- A resizable separator is the standard place for this role.
        role="separator"
        aria-label={asideLabel}
        aria-orientation="vertical"
        aria-valuemin={minWidth}
        aria-valuemax={Math.round(effectiveMax)}
        aria-valuenow={Math.round(visibleWidth)}
        aria-valuetext={`${Math.round(visibleWidth)} 像素`}
        title="拖动调整宽度；双击或按 Enter 还原"
        className="group relative hidden cursor-col-resize touch-none select-none items-start justify-center border-x border-transparent bg-transparent p-0 outline-none hover:bg-accent-soft/30 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-[-1px] focus-visible:outline-accent xl:flex"
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerCancel={onPointerUp}
        onDoubleClick={() => persist(defaultWidth)}
        onKeyDown={onKeyDown}
      >
        <span
          className={cn(
            "absolute inset-y-0 left-1/2 w-px -translate-x-1/2 bg-line-strong transition-colors group-hover:bg-accent group-focus-visible:bg-accent",
            dragging && "bg-accent",
          )}
          aria-hidden="true"
        />
        <span className="relative z-10 mt-2 flex h-8 w-5 items-center justify-center rounded-control border border-line bg-surface text-ink-3 shadow-sm transition-colors group-hover:border-accent group-hover:text-accent group-focus-visible:border-accent group-focus-visible:text-accent">
          <GripVertical size={12} aria-hidden="true" />
        </span>
      </button>
      <div className="min-w-0">{children}</div>
    </div>
  );
}
