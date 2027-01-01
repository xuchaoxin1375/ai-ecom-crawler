/* eslint-disable jsx-a11y/no-noninteractive-element-interactions -- Native modal dialog handles backdrop clicks and Escape. */
import {
  type ReactNode,
  type RefObject,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
} from "react";
import { X } from "lucide-react";

export type BottomSheetCloseReason = "close" | "escape" | "outside";

function openDialog(dialog: HTMLDialogElement, modal: boolean) {
  if (modal) {
    if (typeof dialog.showModal === "function") {
      if (!dialog.open) dialog.showModal();
      return;
    }
  } else if (typeof dialog.show === "function") {
    if (!dialog.open) dialog.show();
    return;
  }
  if (!dialog.hasAttribute("open")) dialog.setAttribute("open", "");
}

function closeDialog(dialog: HTMLDialogElement) {
  if (typeof dialog.close === "function") {
    if (dialog.open) dialog.close();
  } else if (dialog.hasAttribute("open")) {
    dialog.removeAttribute("open");
  }
}

/**
 * 原生 <dialog> 模态底部弹窗外壳：遮罩、焦点圈定与 Esc 由原生层提供；
 * 关闭（卸载）恢复先前焦点。closing=true 时保留挂载播放退出动画，动画结束或超时后回调 onExited。
 */
export function BottomSheet({
  id,
  title,
  closeLabel = "关闭",
  className,
  initialFocusRef,
  footer,
  onClose,
  onEscapeRequest,
  closing = false,
  onExited,
  children,
}: {
  id?: string;
  title: string;
  closeLabel?: string;
  className?: string;
  initialFocusRef?: RefObject<HTMLElement | null>;
  footer?: ReactNode;
  onClose: (reason: BottomSheetCloseReason) => void;
  onEscapeRequest?: () => boolean;
  closing?: boolean;
  onExited?: () => void;
  children: ReactNode;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  const previousFocusRef = useRef<HTMLElement | null>(null);
  const escapeHandledRef = useRef(false);
  const closingRef = useRef(closing);
  const onCloseRef = useRef(onClose);
  const onEscapeRequestRef = useRef(onEscapeRequest);
  const onExitedRef = useRef(onExited);

  useEffect(() => {
    closingRef.current = closing;
  }, [closing]);

  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);

  useEffect(() => {
    onEscapeRequestRef.current = onEscapeRequest;
  }, [onEscapeRequest]);

  useEffect(() => {
    onExitedRef.current = onExited;
  }, [onExited]);

  function requestEscapeClose() {
    if (closingRef.current || escapeHandledRef.current) return;
    escapeHandledRef.current = true;
    window.setTimeout(() => {
      escapeHandledRef.current = false;
    }, 0);
    if (onEscapeRequestRef.current?.()) return;
    onCloseRef.current("escape");
  }

  useLayoutEffect(() => {
    if (!closing) return;
    const dialog = dialogRef.current;
    if (!dialog) return;
    let finished = false;
    const finish = () => {
      if (finished) return;
      finished = true;
      onExitedRef.current?.();
    };
    const handleAnimationEnd = (event: AnimationEvent) => {
      if (event.target !== dialog) return;
      if (event.animationName === "sheet-down") finish();
    };
    dialog.addEventListener("animationend", handleAnimationEnd);
    // 动画被禁用、被取消或浏览器不触发 animationend 时仍要收尾。
    const timer = window.setTimeout(finish, 240);
    return () => {
      window.clearTimeout(timer);
      dialog.removeEventListener("animationend", handleAnimationEnd);
    };
  }, [closing]);

  useEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    const active = document.activeElement;
    previousFocusRef.current =
      active instanceof HTMLElement && active !== document.body ? active : null;
    openDialog(dialog, true);
    const focusTarget = initialFocusRef?.current ?? dialog;
    focusTarget.focus?.({ preventScroll: true });
    return () => {
      closeDialog(dialog);
      const previous = previousFocusRef.current;
      previousFocusRef.current = null;
      if (previous?.isConnected) previous.focus?.({ preventScroll: true });
    };
  }, [initialFocusRef]);

  return (
    <dialog
      ref={dialogRef}
      id={id}
      className={className ? `bottom-sheet ${className}` : "bottom-sheet"}
      data-state={closing ? "closing" : "open"}
      aria-labelledby={titleId}
      aria-modal="true"
      tabIndex={-1}
      onCancel={(event) => {
        event.preventDefault();
        requestEscapeClose();
      }}
      onKeyDown={(event) => {
        if (event.key !== "Escape") return;
        event.preventDefault();
        requestEscapeClose();
      }}
      onClick={(event) => {
        if (closingRef.current || event.target !== event.currentTarget) return;
        const rect = event.currentTarget.getBoundingClientRect();
        if (
          event.clientX < rect.left ||
          event.clientX > rect.right ||
          event.clientY < rect.top ||
          event.clientY > rect.bottom
        ) {
          onCloseRef.current("outside");
        }
      }}
    >
      <div className="flex flex-none justify-center pt-2 pb-0.5" aria-hidden="true">
        <span className="h-1 w-9 rounded-full bg-line-strong" />
      </div>
      <div className="flex flex-none items-center justify-between gap-2 px-2 pt-0.5 pb-1.5 pl-4">
        <h2 id={titleId} className="text-base leading-6 font-bold text-ink">
          {title}
        </h2>
        <button
          className="flex h-11 w-11 flex-none items-center justify-center rounded-full border-0 bg-surface-muted text-ink-2 transition-colors hover:bg-surface-sunken hover:text-ink"
          type="button"
          aria-label={closeLabel}
          title={closeLabel}
          onClick={() => {
            if (!closingRef.current) onCloseRef.current("close");
          }}
        >
          <X size={17} aria-hidden="true" />
        </button>
      </div>
      <div className="flex min-h-0 flex-1 flex-col overflow-y-auto px-4 pb-3">
        {children}
      </div>
      {footer ? (
        <div className="flex flex-none items-center justify-end gap-2 border-t border-line bg-surface px-4 pt-3 pb-[max(12px,env(safe-area-inset-bottom))]">
          {footer}
        </div>
      ) : null}
    </dialog>
  );
}

export { closeDialog, openDialog };
