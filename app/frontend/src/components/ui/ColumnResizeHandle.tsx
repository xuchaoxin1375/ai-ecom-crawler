import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent,
} from "react";
import { cn } from "../../lib/cn";

const KEYBOARD_STEP = 8;
const SHIFT_STEP = 32;

interface ColumnResizeHandleProps {
  label: string;
  width: number;
  minWidth: number;
  maxWidth: number;
  /** Hide the visible hairline while keeping the resize hit area. */
  showLine?: boolean;
  /** Last data column: the permanent hairline is hidden until hover/focus/drag. */
  isLast?: boolean;
  /** Double-click behavior: fit to content when supplied, otherwise reset to default. */
  onAutoFit?: () => void;
  onPreview: (width: number) => void;
  onCommit: (width: number) => void;
  onReset: () => void;
}

interface DragState {
  startX: number;
  startWidth: number;
  lastWidth: number;
}

/**
 * Focusable separator on a column header's right edge.
 * Pointer drag previews the width; pointer-up or a keyboard change commits it.
 */
export function ColumnResizeHandle({
  label,
  width,
  minWidth,
  maxWidth,
  showLine = true,
  isLast = false,
  onAutoFit,
  onPreview,
  onCommit,
  onReset,
}: ColumnResizeHandleProps) {
  const dragRef = useRef<DragState | null>(null);
  const [active, setActive] = useState(false);
  const onPreviewRef = useRef(onPreview);

  useEffect(() => {
    onPreviewRef.current = onPreview;
  }, [onPreview]);

  const clamp = useCallback(
    (value: number) => Math.round(Math.min(maxWidth, Math.max(minWidth, value))),
    [maxWidth, minWidth],
  );

  const endDrag = useCallback((revert: boolean) => {
    const drag = dragRef.current;
    if (!drag) return;
    dragRef.current = null;
    setActive(false);
    if (revert) onPreviewRef.current(drag.startWidth);
  }, []);

  useEffect(() => {
    if (!active) return;
    const previousCursor = document.body.style.cursor;
    const previousSelect = document.body.style.userSelect;
    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";
    document.body.classList.add("col-resizing");
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.key !== "Escape" || !dragRef.current) return;
      event.preventDefault();
      event.stopPropagation();
      endDrag(true);
    };
    const onBlur = () => endDrag(true);
    const onVisibility = () => {
      if (document.hidden) endDrag(true);
    };
    window.addEventListener("keydown", onKeyDown, true);
    window.addEventListener("blur", onBlur);
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      document.body.style.cursor = previousCursor;
      document.body.style.userSelect = previousSelect;
      document.body.classList.remove("col-resizing");
      window.removeEventListener("keydown", onKeyDown, true);
      window.removeEventListener("blur", onBlur);
      document.removeEventListener("visibilitychange", onVisibility);
    };
  }, [active, endDrag]);

  function handleKeyDown(event: KeyboardEvent<HTMLButtonElement>) {
    if (event.key === "Escape" && dragRef.current) {
      event.preventDefault();
      event.stopPropagation();
      endDrag(true);
      return;
    }
    if (dragRef.current) return;
    const step = event.shiftKey ? SHIFT_STEP : KEYBOARD_STEP;
    if (event.key === "ArrowLeft") {
      onCommit(clamp(width - step));
    } else if (event.key === "ArrowRight") {
      onCommit(clamp(width + step));
    } else if (event.key === "Home") {
      onCommit(minWidth);
    } else if (event.key === "End") {
      onCommit(maxWidth);
    } else if (event.key === "Enter") {
      onReset();
    } else {
      return;
    }
    event.preventDefault();
  }

  function handlePointerDown(event: PointerEvent<HTMLButtonElement>) {
    if (event.button !== 0 || !event.isPrimary) return;
    event.preventDefault();
    event.stopPropagation();
    event.currentTarget.focus();
    event.currentTarget.setPointerCapture(event.pointerId);
    dragRef.current = {
      startX: event.clientX,
      startWidth: width,
      lastWidth: width,
    };
    setActive(true);
  }

  function handlePointerMove(event: PointerEvent<HTMLButtonElement>) {
    const drag = dragRef.current;
    if (!drag) return;
    const next = clamp(drag.startWidth + event.clientX - drag.startX);
    drag.lastWidth = next;
    onPreview(next);
  }

  function handlePointerUp(event: PointerEvent<HTMLButtonElement>) {
    const drag = dragRef.current;
    if (!drag) return;
    dragRef.current = null;
    setActive(false);
    if (event.currentTarget.hasPointerCapture(event.pointerId)) {
      event.currentTarget.releasePointerCapture(event.pointerId);
    }
    if (drag.lastWidth !== drag.startWidth) onCommit(drag.lastWidth);
  }

  const doubleClickCopy = onAutoFit
    ? "拖动调整列宽；双击按当前页内容自适应；Enter 恢复默认"
    : "拖动调整列宽；双击或按 Enter 还原";

  return (
    <button
      type="button"
      // A focusable separator is the ARIA pattern for a column resizer.
      // eslint-disable-next-line jsx-a11y/no-interactive-element-to-noninteractive-role
      role="separator"
      aria-orientation="vertical"
      aria-label={`调整「${label}」列宽`}
      aria-valuenow={Math.round(width)}
      aria-valuemin={minWidth}
      aria-valuemax={maxWidth}
      aria-valuetext={`${Math.round(width)} 像素`}
      tabIndex={0}
      title={doubleClickCopy}
      data-column-resizer={label}
      data-active={active || undefined}
      className="col-resizer group/resizer absolute top-0 right-0 z-[1] flex h-full w-3 cursor-col-resize touch-none justify-end border-0 bg-transparent p-0 outline-none"
      onClick={(event) => event.stopPropagation()}
      onDoubleClick={(event) => {
        event.preventDefault();
        event.stopPropagation();
        if (onAutoFit) onAutoFit();
        else onReset();
      }}
      onKeyDown={handleKeyDown}
      onPointerDown={handlePointerDown}
      onPointerMove={handlePointerMove}
      onPointerUp={handlePointerUp}
      onPointerCancel={() => endDrag(true)}
      onLostPointerCapture={() => endDrag(true)}
    >
      <span
        aria-hidden="true"
        className={cn(
          "absolute top-2 right-[5px] bottom-2 w-0.5 rounded-full bg-line-strong transition-[width,background-color,opacity] duration-150",
          "group-hover/resizer:w-[3px] group-hover/resizer:bg-accent group-hover/resizer:opacity-100",
          "group-focus-visible/resizer:w-[3px] group-focus-visible/resizer:bg-accent group-focus-visible/resizer:opacity-100",
          active && "w-[3px] bg-accent opacity-100",
          !showLine || isLast ? "opacity-0" : "opacity-100",
        )}
      />
    </button>
  );
}
