import * as Dialog from "@radix-ui/react-dialog";
import { AlertTriangle, X } from "lucide-react";
import { Button } from "../../components/ui/Button";
import { ErrorNotice } from "../../components/ui/ErrorNotice";

interface ManualConflictDialogProps {
  open: boolean;
  currentRevision: number;
  busy: boolean;
  error: string;
  onCancel: () => void;
  onReload: () => void;
  onSaveAsNew: () => void;
}

export function ManualConflictDialog({
  open,
  currentRevision,
  busy,
  error,
  onCancel,
  onReload,
  onSaveAsNew,
}: ManualConflictDialogProps) {
  return (
    <Dialog.Root
      open={open}
      onOpenChange={(next) => {
        if (!next && !busy) onCancel();
      }}
    >
      <Dialog.Portal>
        <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-50 bg-ink/35" />
        <Dialog.Content
          className="animate-dialog-in fixed left-1/2 top-1/2 z-50 max-h-[92dvh] w-[min(560px,calc(100vw-24px))] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-overlay border border-line bg-surface shadow-overlay focus:outline-none"
          aria-describedby="manual-conflict-description"
        >
          <header className="flex items-start justify-between gap-4 border-b border-line px-4 py-4 sm:px-6">
            <div className="flex items-start gap-3">
              <span
                className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-warning-soft text-warning"
                aria-hidden="true"
              >
                <AlertTriangle size={17} />
              </span>
              <div>
                <Dialog.Title className="text-[20px] leading-7 font-semibold tracking-[-0.01em] text-ink">
                  草稿已在其他窗口更新
                </Dialog.Title>
                <Dialog.Description
                  id="manual-conflict-description"
                  className="mt-1 text-sm leading-6 text-ink-2"
                >
                  服务端当前修订为 r{currentRevision}
                  ，你的编辑基于较旧修订。当前编辑尚未保存，不会自动覆盖服务器版本。
                </Dialog.Description>
              </div>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control text-ink-3 hover:bg-surface-muted hover:text-ink"
                aria-label="关闭修订冲突对话框"
                disabled={busy}
              >
                <X size={17} aria-hidden="true" />
              </button>
            </Dialog.Close>
          </header>
          <div className="space-y-3 px-4 py-4 sm:px-6">
            <ul className="space-y-1.5 rounded-control border border-line bg-surface-muted px-3 py-2 text-xs leading-5 text-ink-2">
              <li>「重新载入最新修订」：放弃当前未保存编辑，读取服务器最新内容。</li>
              <li>
                「另存为新草稿」：保留当前编辑，以新草稿保存（先创建新草稿再写入当前内容）。
              </li>
              <li>「取消」：关闭弹窗，留在当前页面，当前编辑保留。</li>
            </ul>
            {error ? (
              <ErrorNotice title="处理冲突失败" message={error} compact />
            ) : null}
          </div>
          <footer className="flex flex-wrap items-center justify-end gap-2 border-t border-line px-4 py-4 sm:px-6">
            <Button variant="ghost" disabled={busy} onClick={onCancel}>
              取消
            </Button>
            <Button variant="secondary" disabled={busy} onClick={onSaveAsNew}>
              {busy ? "处理中…" : "另存为新草稿"}
            </Button>
            <Button variant="primary" disabled={busy} onClick={onReload}>
              重新载入最新修订
            </Button>
          </footer>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
