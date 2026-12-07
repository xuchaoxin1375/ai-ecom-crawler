import * as Dialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { RuleSourceViewer } from "./RuleSourceViewer";

interface RuleSourceDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  nodeId?: string | null;
  ruleId?: string | null;
  ruleVersion?: string | null;
  title: string;
  viewerTitle?: string;
}

/**
 * Read-only rule source in a modal. Keeps the YAML viewer out of the page
 * body so task detail and rule history stay compact.
 *
 * The shell height is fixed rather than content-driven: the viewer loads the
 * CodeMirror and YAML chunks on first open, and a content-sized dialog used to
 * grow from a one-line loading state to the full editor while the open
 * animation was still running. A fixed shell plus `fill` on the viewer keeps
 * every loading stage inside the same box.
 */
export function RuleSourceDialog({
  open,
  onOpenChange,
  nodeId,
  ruleId,
  ruleVersion,
  title,
  viewerTitle,
}: RuleSourceDialogProps) {
  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-50 bg-ink/35" />
        <Dialog.Content className="animate-dialog-in fixed left-1/2 top-1/2 z-50 flex h-[min(92dvh,880px)] w-[min(1080px,calc(100vw-24px))] -translate-x-1/2 -translate-y-1/2 flex-col overflow-hidden rounded-overlay border border-line bg-surface shadow-overlay focus:outline-none">
          <header className="flex shrink-0 items-start justify-between gap-4 border-b border-line px-4 py-3 sm:px-5">
            <div className="min-w-0">
              <Dialog.Title className="text-[18px] leading-6 font-semibold text-ink">
                {title}
              </Dialog.Title>
              <Dialog.Description className="mt-0.5 truncate text-xs text-ink-3">
                {ruleId && ruleVersion
                  ? `${ruleId}@${ruleVersion} · 只读`
                  : "只读规则源码"}
              </Dialog.Description>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control text-ink-3 hover:bg-surface-muted hover:text-ink"
                aria-label="关闭规则源码"
              >
                <X size={17} aria-hidden="true" />
              </button>
            </Dialog.Close>
          </header>
          <div className="flex min-h-0 flex-1 flex-col px-4 py-4 sm:px-5">
            <RuleSourceViewer
              nodeId={nodeId}
              ruleId={ruleId}
              ruleVersion={ruleVersion}
              title={viewerTitle ?? title}
              showHeading={false}
              fill
            />
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
