import { type RefObject, useEffect, useRef, useState } from "react";
import { AnchoredPopover } from "./AnchoredPopover";

export interface DisabledReasonTipProps {
  anchorRef: RefObject<HTMLElement | null>;
  reason: string;
  id?: string;
  onDismiss?: () => void;
}

/** 共享禁用原因气泡：唯一 role=tooltip，锚定可聚焦的 aria-disabled 控件。 */
export function DisabledReasonTip({
  anchorRef,
  reason,
  id,
  onDismiss,
}: DisabledReasonTipProps) {
  return (
    <AnchoredPopover
      id={id}
      anchorRef={anchorRef}
      maxWidth={280}
      className="pointer-events-none p-2.5 text-xs leading-5 text-ink-2"
      label={reason}
      role="tooltip"
      onDismiss={onDismiss}
    >
      {reason}
    </AnchoredPopover>
  );
}

export interface DisabledActionTipState {
  key: string;
  reason: string;
  anchor: HTMLElement;
}

/**
 * 批量条/工具条里共享的禁用原因提示状态：只保留一个打开的提示，点外/Esc/失焦关闭。
 */
export function useDisabledActionTip() {
  const stateRef = useRef<DisabledActionTipState | null>(null);
  const [state, setState] = useState<DisabledActionTipState | null>(null);

  function show(next: DisabledActionTipState) {
    stateRef.current = next;
    setState(next);
  }

  function close() {
    if (!stateRef.current) return;
    stateRef.current = null;
    setState(null);
  }

  useEffect(() => {
    const handlePointerDown = (event: PointerEvent) => {
      const current = stateRef.current;
      if (!current) return;
      if (event.target instanceof Node && current.anchor.contains(event.target)) {
        return;
      }
      close();
    };
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key !== "Escape") return;
      close();
    };
    document.addEventListener("pointerdown", handlePointerDown, true);
    document.addEventListener("keydown", handleKeyDown);
    return () => {
      document.removeEventListener("pointerdown", handlePointerDown, true);
      document.removeEventListener("keydown", handleKeyDown);
    };
  }, []);

  return { state, show, close };
}
