import { createContext, useContext, useEffect, useRef, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { X } from "lucide-react";
import { Button } from "../../../components/ui/Button";
import { cn } from "../../../lib/cn";
import { useMediaQuery } from "./useMediaQuery";

export const SettingsSheetContext = createContext(false);

export function useInSettingsSheet(): boolean {
  return useContext(SettingsSheetContext);
}

/**
 * 图表设置区：
 * - 桌面端内联在面板中，由工具栏的设置按钮展开/收起；
 * - 窄屏改为底部抽屉，避免长设置把图表推走。
 */
export function SettingsPanel({
  id,
  open,
  onClose,
  children,
  title = "图表设置",
  description = "修改即时生效，关闭后保留当前设置",
}: {
  id: string;
  open: boolean;
  onClose: () => void;
  children: ReactNode;
  title?: string;
  description?: string;
}) {
  const mobile = useMediaQuery("(max-width: 767px)");
  const sheetRef = useRef<HTMLDivElement | null>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    if (!open || !mobile) return;
    previousFocusRef.current =
      document.activeElement instanceof HTMLElement ? document.activeElement : null;
    const originalOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const timer = window.setTimeout(() => {
      sheetRef.current
        ?.querySelector<HTMLElement>("button:not([disabled]), input:not([disabled])")
        ?.focus();
    }, 0);
    return () => {
      window.clearTimeout(timer);
      document.body.style.overflow = originalOverflow;
      previousFocusRef.current?.focus();
    };
  }, [open, mobile]);

  useEffect(() => {
    if (!open || !mobile) return;
    const onKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.key === "Escape") {
        // 内层时间范围/桶宽弹层先处理 Esc，避免一次按键同时关掉两层。
        if (
          document.querySelector(
            '[data-range-popover="true"], [data-bucket-popover="true"]',
          )
        ) {
          return;
        }
        event.preventDefault();
        onClose();
        return;
      }
      if (event.key !== "Tab") return;
      const nodes = sheetRef.current?.querySelectorAll<HTMLElement>(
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
    };
    document.addEventListener("keydown", onKeyDown);
    return () => document.removeEventListener("keydown", onKeyDown);
  }, [open, mobile, onClose]);

  if (!mobile) {
    return (
      <div
        id={id}
        aria-hidden={!open}
        inert={!open ? true : undefined}
        className={cn(
          "grid transition-[grid-template-rows,opacity] duration-300 ease",
          open
            ? "grid-rows-[1fr] opacity-100"
            : "pointer-events-none grid-rows-[0fr] opacity-0",
        )}
      >
        <div className="min-h-0 overflow-hidden">
          <div className="border-t border-line bg-surface-muted/60 px-4 py-3 sm:px-6">
            <div className="space-y-3">{children}</div>
          </div>
        </div>
      </div>
    );
  }

  if (!open) return null;

  return createPortal(
    <div className="fixed inset-0 z-50">
      <div
        className="absolute inset-0 bg-ink/25 backdrop-blur-[1px]"
        onClick={onClose}
        aria-hidden="true"
      />
      <div
        ref={sheetRef}
        role="dialog"
        aria-modal="true"
        aria-labelledby={`${id}-title`}
        className="settings-sheet-in absolute inset-x-0 bottom-0 flex max-h-[86dvh] flex-col rounded-t-overlay border-t border-line bg-surface shadow-overlay"
      >
        <div className="flex shrink-0 items-start justify-between gap-3 border-b border-line px-4 pb-3 pt-2.5">
          <div className="min-w-0">
            <div
              className="mx-auto mb-2 h-1 w-10 rounded-full bg-line-strong"
              aria-hidden="true"
            />
            <h2 id={`${id}-title`} className="text-base font-semibold text-ink">
              {title}
            </h2>
            <p className="mt-0.5 text-xs leading-5 text-ink-3">{description}</p>
          </div>
          <div className="flex h-10 w-10 shrink-0 items-center justify-center">
            <Button
              variant="ghost"
              size="sm"
              aria-label="关闭设置面板"
              className="h-10 w-10 p-0"
              onClick={onClose}
            >
              <X size={16} aria-hidden="true" />
            </Button>
          </div>
        </div>
        <div className="min-h-0 flex-1 overflow-y-auto px-4 pb-[max(1.5rem,env(safe-area-inset-bottom))] pt-3">
          <SettingsSheetContext.Provider value={true}>
            <div className="space-y-3">{children}</div>
          </SettingsSheetContext.Provider>
        </div>
      </div>
    </div>,
    document.body,
  );
}
