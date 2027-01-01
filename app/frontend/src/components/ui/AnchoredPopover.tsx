import { type ReactNode, type RefObject, useEffect, useRef } from "react";
import { createPortal } from "react-dom";
import { cn } from "../../lib/cn";
import { useAnchoredPopover } from "./useAnchoredPopover";

type AnchoredTarget = { readonly current: HTMLElement | null };

export type PopoverDismissReason = "escape" | "outside";

/**
 * 共享的非模态锚定气泡外壳：portal 到 body，带箭头与自动翻转；材质使用
 * 项目实色 surface 令牌（与默认毛玻璃基线的差异见 docs/148）。
 */
export function AnchoredPopover({
  id,
  anchorRef,
  fallbackAnchorRef,
  maxWidth,
  className,
  label,
  labelledBy,
  role = "dialog",
  onDismiss,
  blockDismiss,
  children,
}: {
  id?: string;
  anchorRef?: AnchoredTarget;
  fallbackAnchorRef?: AnchoredTarget;
  maxWidth: number;
  className?: string;
  label: string;
  labelledBy?: string;
  role?: "dialog" | "menu" | "tooltip";
  onDismiss?: (reason: PopoverDismissReason) => void;
  /** 内层菜单/说明浮层打开时阻止外部 pointerdown 直接关闭整个面板。 */
  blockDismiss?: () => boolean;
  children: ReactNode;
}) {
  const panelRef = useRef<HTMLDivElement>(null);
  useAnchoredPopover({
    panelRef,
    anchorRef,
    fallbackAnchorRef,
    maxWidth,
  });
  const onDismissRef = useRef(onDismiss);
  const blockDismissRef = useRef(blockDismiss);

  useEffect(() => {
    onDismissRef.current = onDismiss;
  }, [onDismiss]);

  useEffect(() => {
    blockDismissRef.current = blockDismiss;
  }, [blockDismiss]);

  useEffect(() => {
    const handlePointerDown = (event: PointerEvent) => {
      const dismiss = onDismissRef.current;
      const panel = panelRef.current;
      if (!dismiss || !panel) return;
      const target = event.target;
      if (!(target instanceof Node)) return;
      if (panel.contains(target)) return;
      const anchor = anchorRef?.current ?? fallbackAnchorRef?.current ?? null;
      // 触发按钮由自身 click 切换开合，避免同一次点击先关闭再被重开。
      if (anchor?.contains(target)) return;
      if (blockDismissRef.current?.()) return;
      dismiss("outside");
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape" || event.defaultPrevented || event.isComposing) return;
      const panel = panelRef.current;
      if (!panel) return;
      // 焦点在其他已打开的弹窗/抽屉内时，让该层优先处理 Esc。
      const activeDialog = document.activeElement?.closest("dialog[open]");
      if (activeDialog && !activeDialog.contains(panel)) return;
      onDismissRef.current?.("escape");
    };
    document.addEventListener("pointerdown", handlePointerDown, true);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("pointerdown", handlePointerDown, true);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, [anchorRef, fallbackAnchorRef]);

  if (typeof document === "undefined") return null;

  return createPortal(
    <div
      id={id}
      ref={panelRef}
      className={cn("popover-panel", className)}
      role={role}
      aria-label={labelledBy ? undefined : label}
      aria-labelledby={labelledBy}
    >
      <span className="popover-arrow" aria-hidden="true" />
      {children}
    </div>,
    document.body,
  );
}

export type AnchoredAnchorRef = RefObject<HTMLElement | null>;
