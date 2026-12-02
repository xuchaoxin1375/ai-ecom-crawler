import * as Dialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import { CodeViewer } from "../../components/ui/CodeViewer";
import type { AgentSourceRequest } from "./AgentActivityRows";

export function AgentSourceDialog({
  source,
  onClose,
}: {
  source: AgentSourceRequest | null;
  onClose: () => void;
}) {
  return (
    <Dialog.Root
      open={Boolean(source)}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-50 bg-ink/55" />
        <Dialog.Content className="animate-dialog-in fixed left-1/2 top-1/2 z-50 flex max-h-[92vh] w-[min(900px,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2 flex-col overflow-hidden rounded-overlay border border-line bg-surface shadow-overlay">
          <div className="flex items-start justify-between gap-3 border-b border-line px-4 py-3">
            <div>
              <Dialog.Title className="text-sm font-semibold text-ink">
                工具源码
              </Dialog.Title>
              <Dialog.Description className="mt-0.5 text-[11px] text-ink-3">
                {source?.title ?? ""} · 只读
              </Dialog.Description>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                className="flex h-7 w-7 shrink-0 items-center justify-center rounded-control text-ink-3 hover:bg-surface-muted hover:text-ink"
                aria-label="关闭工具源码"
              >
                <X size={15} aria-hidden="true" />
              </button>
            </Dialog.Close>
          </div>
          <div className="min-h-0 flex-1 overflow-auto bg-surface-muted/50 p-3">
            <CodeViewer
              code={source?.code ?? ""}
              language={source?.language ?? "text"}
              fileName={source?.language === "json" ? "tool.json" : "tool.txt"}
              ariaLabel="工具源码"
              maxHeight="60vh"
            />
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
