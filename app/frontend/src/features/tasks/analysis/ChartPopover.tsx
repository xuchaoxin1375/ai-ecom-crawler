import {
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
  type ReactNode,
  type RefObject,
} from "react";
import { createPortal } from "react-dom";
import { cn } from "../../../lib/cn";
import { useMediaQuery } from "./useMediaQuery";

function clamp(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

interface PopoverPosition {
  left: number;
  top: number;
  width: number;
  maxHeight: number;
}

/**
 * Shared anchored popover surface for time-range and bucket-width controls.
 * Desktop popovers anchor below/above the trigger; narrow standalone opens a
 * bottom sheet. When nested inside the settings sheet it stays a non-modal
 * layer so two dark backdrops never stack.
 */
export function ChartPopover({
  open,
  onClose,
  triggerRef,
  titleId,
  kind,
  nestedInSheet,
  width = 400,
  initialFocusSelector,
  children,
}: {
  open: boolean;
  onClose: (returnFocus?: boolean) => void;
  triggerRef: RefObject<HTMLButtonElement | null>;
  titleId: string;
  kind: "range" | "bucket";
  nestedInSheet: boolean;
  width?: number;
  initialFocusSelector?: string;
  children: ReactNode;
}) {
  const mobile = useMediaQuery("(max-width: 767px)");
  const sheetMode = mobile && !nestedInSheet;
  const popoverRef = useRef<HTMLDivElement | null>(null);
  const [position, setPosition] = useState<PopoverPosition>({
    left: 16,
    top: 16,
    width: 400,
    maxHeight: 480,
  });

  const onCloseRef = useRef(onClose);
  useEffect(() => {
    onCloseRef.current = onClose;
  });

  useLayoutEffect(() => {
    if (!open || sheetMode) return;
    const popover = popoverRef.current;
    if (!popover) return;

    const reposition = () => {
      const rect = triggerRef.current?.getBoundingClientRect();
      if (!rect) return;
      const nextWidth = Math.min(nestedInSheet ? 360 : width, window.innerWidth - 24);
      const left = clamp(
        rect.left,
        12,
        Math.max(12, window.innerWidth - nextWidth - 12),
      );
      const gap = 8;
      const margin = 12;
      const cap = mobile
        ? Math.min(window.innerHeight * 0.62, 520)
        : window.innerHeight - 24;
      const bottomSpace = Math.max(0, window.innerHeight - rect.bottom - gap - margin);
      const topSpace = Math.max(0, rect.top - gap - margin);
      const naturalHeight = Array.from(popover.children).reduce((total, child) => {
        const element = child as HTMLElement;
        return total + Math.max(element.scrollHeight, element.offsetHeight);
      }, 0);
      const needed = Math.min(naturalHeight || 460, cap);
      let top: number;
      let maxHeight: number;
      if (bottomSpace >= needed) {
        top = rect.bottom + gap;
        maxHeight = Math.min(cap, bottomSpace);
      } else if (topSpace >= needed) {
        top = rect.top - needed - gap;
        maxHeight = Math.min(cap, topSpace);
      } else if (bottomSpace >= topSpace) {
        top = rect.bottom + gap;
        maxHeight = Math.max(160, Math.min(cap, bottomSpace));
      } else {
        maxHeight = Math.max(160, Math.min(cap, topSpace));
        top = Math.max(margin, rect.top - maxHeight - gap);
      }
      setPosition((previous) => {
        if (
          Math.abs(previous.left - left) < 0.5 &&
          Math.abs(previous.top - top) < 0.5 &&
          Math.abs(previous.width - nextWidth) < 0.5 &&
          Math.abs(previous.maxHeight - maxHeight) < 0.5
        ) {
          return previous;
        }
        return { left, top, width: nextWidth, maxHeight };
      });
    };

    reposition();
    const observer =
      typeof ResizeObserver === "undefined" ? null : new ResizeObserver(reposition);
    observer?.observe(popover);
    window.addEventListener("resize", reposition);
    document.addEventListener("scroll", reposition, true);
    return () => {
      observer?.disconnect();
      window.removeEventListener("resize", reposition);
      document.removeEventListener("scroll", reposition, true);
    };
  }, [open, sheetMode, nestedInSheet, mobile, triggerRef, width]);

  useEffect(() => {
    if (!open || !sheetMode) return;
    const original = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = original;
    };
  }, [open, sheetMode]);

  useEffect(() => {
    if (!open) return;
    const frame = window.requestAnimationFrame(() => {
      const popover = popoverRef.current;
      if (!popover) return;
      const target =
        (initialFocusSelector
          ? popover.querySelector<HTMLElement>(initialFocusSelector)
          : null) ??
        popover.querySelector<HTMLElement>(
          "button:not([disabled]), input:not([disabled]), select:not([disabled]), [href]",
        );
      target?.focus({ preventScroll: true });
    });
    return () => window.cancelAnimationFrame(frame);
  }, [open, initialFocusSelector]);

  useEffect(() => {
    if (!open) return;
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        onCloseRef.current(true);
        return;
      }
      if (event.key === "Tab") {
        const nodes = popoverRef.current?.querySelectorAll<HTMLElement>(
          "button:not([disabled]), input:not([disabled]), select:not([disabled]), [href]",
        );
        if (!nodes || nodes.length === 0) return;
        const first = nodes[0];
        const last = nodes[nodes.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first.focus();
        }
      }
    };
    document.addEventListener("keydown", onKeyDown, true);
    return () => document.removeEventListener("keydown", onKeyDown, true);
  }, [open]);

  if (!open) return null;

  return createPortal(
    <div className="fixed inset-0 z-[60]">
      <div
        className={cn(
          "absolute inset-0",
          sheetMode ? "bg-ink/25 backdrop-blur-[1px]" : "bg-transparent",
        )}
        onMouseDown={() => onClose(false)}
        aria-hidden="true"
      />
      <div
        ref={popoverRef}
        id={titleId}
        {...(kind === "range"
          ? { "data-range-popover": "true" as const }
          : { "data-bucket-popover": "true" as const })}
        role="dialog"
        aria-modal={sheetMode}
        aria-labelledby={`${titleId}-heading`}
        className={cn(
          "range-popover-enter flex flex-col overflow-hidden border border-line bg-surface shadow-overlay",
          sheetMode
            ? "absolute inset-x-3 bottom-3 max-h-[86dvh] rounded-overlay"
            : "fixed rounded-overlay",
        )}
        style={
          sheetMode
            ? undefined
            : {
                left: position.left,
                top: position.top,
                width: position.width,
                maxHeight: position.maxHeight,
              }
        }
      >
        {children}
      </div>
    </div>,
    document.body,
  );
}
