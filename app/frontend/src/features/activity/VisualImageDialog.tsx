import * as Dialog from "@radix-ui/react-dialog";
import { X } from "lucide-react";
import type { BuildVisualItem } from "../../lib/api";
import { visualKindLabel } from "./visualEvidence";

export function VisualImageDialog({
  item,
  onClose,
}: {
  item: BuildVisualItem | null;
  onClose: () => void;
}) {
  return (
    <Dialog.Root
      open={Boolean(item)}
      onOpenChange={(open) => {
        if (!open) onClose();
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-50 bg-ink/55" />
        <Dialog.Content className="animate-dialog-in fixed left-1/2 top-1/2 z-50 flex max-h-[92vh] w-[min(1100px,calc(100vw-2rem))] -translate-x-1/2 -translate-y-1/2 flex-col overflow-hidden rounded-overlay border border-line bg-surface shadow-overlay">
          <div className="flex items-start justify-between gap-3 border-b border-line px-4 py-3">
            <div className="min-w-0">
              <Dialog.Title className="text-sm font-semibold text-ink">
                {item ? visualKindLabel(item.kind) : "视觉证据"}
              </Dialog.Title>
              <Dialog.Description className="mt-0.5 truncate text-[11px] text-ink-3">
                {item?.name ?? ""}
              </Dialog.Description>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control text-ink-3 hover:bg-surface-muted hover:text-ink"
                aria-label="关闭视觉证据"
              >
                <X size={16} aria-hidden="true" />
              </button>
            </Dialog.Close>
          </div>
          <div className="min-h-0 flex-1 overflow-auto bg-surface-muted/60 p-3">
            {item ? (
              <img
                src={item.url}
                alt={`${visualKindLabel(item.kind)} ${item.name}`}
                className="mx-auto max-h-[76vh] w-auto max-w-full object-contain"
              />
            ) : null}
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
