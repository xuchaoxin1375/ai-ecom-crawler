import * as Dialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import type { ReactNode } from "react";

interface FullscreenTableDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: string;
  description?: ReactNode;
  /** Optional controls shown beside the close button. */
  actions?: ReactNode;
  /** Optional pagination or infinite-scroll footer kept outside the table scroll area. */
  footer?: ReactNode;
  children: ReactNode;
  closeLabel?: string;
}

/**
 * Full-viewport table surface. The preview tables stay single-instance: the
 * page renders the same table inline or here, so resizing, paging and loaded
 * rows do not fork into two copies.
 */
export function FullscreenTableDialog({
  open,
  onOpenChange,
  title,
  description,
  actions,
  footer,
  children,
  closeLabel = "关闭全屏表格预览",
}: FullscreenTableDialogProps) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-50 bg-ink/55" />
        <Dialog.Content className="animate-dialog-in fixed inset-0 z-50 flex h-[100dvh] flex-col overflow-hidden bg-surface">
          <header className="flex shrink-0 flex-wrap items-start justify-between gap-3 border-b border-line px-4 py-3 sm:px-6">
            <div className="min-w-0">
              <Dialog.Title className="text-[17px] leading-6 font-semibold text-ink">
                {title}
              </Dialog.Title>
              {description ? (
                <Dialog.Description className="mt-0.5 text-xs leading-5 text-ink-3">
                  {description}
                </Dialog.Description>
              ) : null}
            </div>
            <div className="flex shrink-0 flex-wrap items-center gap-2">
              {actions}
              <Dialog.Close asChild>
                <button
                  type="button"
                  className="flex h-8 w-8 items-center justify-center rounded-control text-ink-3 hover:bg-surface-muted hover:text-ink"
                  aria-label={closeLabel}
                >
                  <X size={17} aria-hidden="true" />
                </button>
              </Dialog.Close>
            </div>
          </header>
          <div className="min-h-0 flex-1 overflow-hidden">{children}</div>
          {footer ? <div className="shrink-0 bg-surface">{footer}</div> : null}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
