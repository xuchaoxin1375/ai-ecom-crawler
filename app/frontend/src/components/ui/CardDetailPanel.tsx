/* eslint-disable jsx-a11y/no-noninteractive-element-interactions -- Native dialog handles backdrop clicks and Escape. */
import {
  type ReactNode,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
} from "react";
import { X } from "lucide-react";
import { cn } from "../../lib/cn";
import { useMediaQuery } from "../../lib/useMediaQuery";
import { closeDialog, openDialog } from "./BottomSheet";
import { Button } from "./Button";

const PUSH_QUERY = "(min-width: 801px)";

/**
 * 卡片条目详情面板：宽屏为推开式右侧抽屉（原生 dialog.show()，无遮罩、不抢主内容焦点），
 * 窄屏为模态底部弹窗（showModal）。退出动画期间保持挂载与宿主让位类名，结束后再回调关闭或打开完整详情。
 */
export function CardDetailPanel({
  title,
  children,
  onClose,
  onOpenDetail,
  detailLabel = "查看详情",
  closeLabel = "关闭详情面板",
  pushQuery = PUSH_QUERY,
  pushBodyClass = "card-detail-pushed",
}: {
  title: string;
  children: ReactNode;
  onClose: () => void;
  onOpenDetail?: () => void;
  detailLabel?: string;
  closeLabel?: string;
  pushQuery?: string;
  pushBodyClass?: string;
}) {
  const dialogRef = useRef<HTMLDialogElement>(null);
  const previousFocusRef = useRef<HTMLElement | null>(null);
  const titleId = useId();
  const isPush = useMediaQuery(pushQuery);
  const [closing, setClosing] = useState(false);
  const closingRef = useRef(false);
  const pendingActionRef = useRef<"close" | "open" | null>(null);
  const onCloseRef = useRef(onClose);
  const onOpenDetailRef = useRef(onOpenDetail);

  useEffect(() => {
    onCloseRef.current = onClose;
    onOpenDetailRef.current = onOpenDetail;
  }, [onClose, onOpenDetail]);

  function requestClose(action: "close" | "open" = "close") {
    if (closingRef.current) return;
    closingRef.current = true;
    pendingActionRef.current = action;
    setClosing(true);
  }

  useLayoutEffect(() => {
    if (!closing) return;
    const dialog = dialogRef.current;
    if (!dialog) return;
    let finished = false;
    const finish = () => {
      if (finished) return;
      finished = true;
      const action = pendingActionRef.current;
      pendingActionRef.current = null;
      if (action === "open" && onOpenDetailRef.current) onOpenDetailRef.current();
      else onCloseRef.current();
    };
    const handleAnimationEnd = (event: AnimationEvent) => {
      if (event.target !== dialog) return;
      if (
        event.animationName === "sheet-down" ||
        event.animationName === "card-detail-push-out"
      ) {
        finish();
      }
    };
    dialog.addEventListener("animationend", handleAnimationEnd);
    const timer = window.setTimeout(finish, 240);
    return () => {
      window.clearTimeout(timer);
      dialog.removeEventListener("animationend", handleAnimationEnd);
    };
  }, [closing]);

  useLayoutEffect(() => {
    if (!isPush) return;
    document.body.classList.add(pushBodyClass);
    return () => document.body.classList.remove(pushBodyClass);
  }, [isPush, pushBodyClass]);

  useLayoutEffect(() => {
    const dialog = dialogRef.current;
    if (!dialog) return;
    previousFocusRef.current =
      document.activeElement instanceof HTMLElement &&
      document.activeElement !== document.body
        ? document.activeElement
        : null;
    openDialog(dialog, !isPush);
    dialog.focus?.({ preventScroll: true });
    return () => {
      closeDialog(dialog);
      const previous = previousFocusRef.current;
      previousFocusRef.current = null;
      if (previous?.isConnected) previous.focus?.({ preventScroll: true });
    };
  }, [isPush]);

  // Focus the close button when the panel opens so keyboard users land on a control.
  useEffect(() => {
    const closeButton =
      dialogRef.current?.querySelector<HTMLButtonElement>("button[aria-label]");
    if (closeButton) closeButton.focus({ preventScroll: true });
  }, []);

  const push = isPush;

  return (
    <dialog
      ref={dialogRef}
      className={cn("bottom-sheet card-detail-panel", push && "card-detail-push")}
      data-presentation={push ? "push" : "sheet"}
      data-popover-drawer={push ? "push" : undefined}
      data-state={closing ? "closing" : "open"}
      aria-labelledby={titleId}
      aria-modal={push ? undefined : "true"}
      tabIndex={-1}
      onCancel={(event) => {
        event.preventDefault();
        requestClose();
      }}
      onKeyDown={(event) => {
        if (event.key !== "Escape") return;
        event.preventDefault();
        requestClose();
      }}
      onClick={(event) => {
        if (push || closingRef.current || event.target !== event.currentTarget) return;
        const rect = event.currentTarget.getBoundingClientRect();
        if (
          event.clientX < rect.left ||
          event.clientX > rect.right ||
          event.clientY < rect.top ||
          event.clientY > rect.bottom
        ) {
          requestClose();
        }
      }}
    >
      {push ? null : (
        <div className="flex flex-none justify-center pt-2 pb-0.5" aria-hidden="true">
          <span className="h-1 w-9 rounded-full bg-line-strong" />
        </div>
      )}
      <div className="flex flex-none items-center justify-between gap-2 px-2 pt-2 pb-1.5 pl-4">
        <h2
          id={titleId}
          className="text-balance break-words text-[15px] leading-5 font-semibold text-ink"
        >
          {title}
        </h2>
        <button
          type="button"
          className="flex h-11 w-11 flex-none items-center justify-center rounded-full border-0 bg-surface-muted text-ink-2 transition-colors hover:bg-surface-sunken hover:text-ink"
          aria-label={closeLabel}
          title={closeLabel}
          onClick={() => requestClose()}
        >
          <X size={17} aria-hidden="true" />
        </button>
      </div>
      <div className="flex min-h-0 flex-1 flex-col overflow-y-auto px-4 pb-3">
        {children}
      </div>
      {onOpenDetail ? (
        <div className="flex flex-none flex-wrap items-center justify-end gap-2 border-t border-line bg-surface px-4 pt-3 pb-[max(12px,env(safe-area-inset-bottom))]">
          <Button
            size="sm"
            variant="primary"
            className="h-9 px-3"
            onClick={() => requestClose("open")}
          >
            {detailLabel}
          </Button>
        </div>
      ) : null}
    </dialog>
  );
}
