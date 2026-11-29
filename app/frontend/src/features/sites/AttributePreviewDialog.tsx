import * as Dialog from "@radix-ui/react-dialog";
import { ExternalLink, X } from "lucide-react";
import type { RefObject } from "react";
import { Button } from "../../components/ui/Button";
import { PagePreviewLink } from "../preview/PagePreviewProvider";
import { AttributePreview } from "./AttributePreview";

interface AttributePreviewDialogProps {
  open: boolean;
  attributes: string;
  productName?: string;
  sourceUrl?: string;
  taskId?: string | null;
  returnFocusTo?: RefObject<HTMLElement | null>;
  onOpenChange: (open: boolean) => void;
}

export function AttributePreviewDialog({
  open,
  attributes,
  productName,
  sourceUrl,
  taskId,
  returnFocusTo,
  onOpenChange,
}: AttributePreviewDialogProps) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-50 bg-ink/55" />
        <Dialog.Content
          className="animate-dialog-in fixed left-1/2 top-1/2 z-50 flex max-h-[92vh] w-[min(960px,calc(100vw-24px))] -translate-x-1/2 -translate-y-1/2 flex-col overflow-hidden rounded-overlay border border-line bg-surface shadow-overlay"
          onCloseAutoFocus={(event) => {
            if (!returnFocusTo?.current) return;
            event.preventDefault();
            returnFocusTo.current.focus();
          }}
        >
          <header className="flex items-start justify-between gap-4 border-b border-line px-4 py-3.5 sm:px-6">
            <div className="min-w-0">
              <Dialog.Title className="truncate text-[19px] leading-7 font-semibold tracking-[-0.01em] text-ink">
                属性详情
              </Dialog.Title>
              <Dialog.Description className="mt-0.5 truncate text-xs text-ink-3">
                {productName || "商品属性"}
              </Dialog.Description>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control text-ink-3 hover:bg-surface-muted hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40"
                aria-label="关闭属性详情"
              >
                <X size={17} aria-hidden="true" />
              </button>
            </Dialog.Close>
          </header>

          <div className="min-h-0 flex-1 overflow-y-auto px-4 py-4 sm:px-6">
            <AttributePreview attributes={attributes} />
          </div>

          {sourceUrl ? (
            <footer className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-4 py-2.5 sm:px-6">
              <p
                className="min-w-0 truncate font-mono text-[10.5px] text-ink-3"
                title={sourceUrl}
              >
                {sourceUrl}
              </p>
              <Button asChild size="sm" variant="ghost">
                <PagePreviewLink
                  href={sourceUrl}
                  taskId={taskId}
                  onBeforeOpen={() => onOpenChange(false)}
                >
                  <ExternalLink size={13} aria-hidden="true" />
                  打开来源页
                </PagePreviewLink>
              </Button>
            </footer>
          ) : null}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
