import * as Dialog from "@radix-ui/react-dialog";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Trash2, X } from "lucide-react";
import { useState } from "react";
import {
  getRuleVersionCleanup,
  purgeRuleVersion,
  type RuleCleanupResult,
  type RuleVersionCleanupPreview,
} from "../../lib/api";
import { formatBytes, formatNumber } from "../../lib/format";
import { Button } from "../../components/ui/Button";
import { Checkbox } from "../../components/ui/Input";
import { ErrorNotice } from "../../components/ui/ErrorNotice";

interface RuleVersionCleanupDialogProps {
  open: boolean;
  ruleId: string;
  ruleVersion: string;
  onOpenChange: (open: boolean) => void;
  onCompleted: (result: RuleCleanupResult) => void;
}

function requestId(prefix: string): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return `${prefix}-${crypto.randomUUID()}`;
  }
  return `${prefix}-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function referenceRows(preview: RuleVersionCleanupPreview): Array<[string, number]> {
  return [
    ["运行", preview.references.tasks],
    ["进行中构建", preview.references.builds_active],
    [
      "已结束构建",
      Math.max(0, preview.references.builds - preview.references.builds_active),
    ],
    ["反馈", preview.references.feedback],
    ["站点指针", preview.references.site_rules],
    ["分组站点", preview.references.batch_sites],
    ["任务", preview.references.workbench_defs],
    ["审计", preview.references.activations],
    ["子版本", preview.references.child_versions],
  ];
}

export function RuleVersionCleanupDialog({
  open,
  ruleId,
  ruleVersion,
  onOpenChange,
  onCompleted,
}: RuleVersionCleanupDialogProps) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [disposition, setDisposition] = useState<"trash" | "purge">("trash");
  const [accepted, setAccepted] = useState(false);
  const previewQuery = useQuery<RuleVersionCleanupPreview>({
    queryKey: ["rule-cleanup-preview", ruleId, ruleVersion],
    queryFn: ({ signal }) => getRuleVersionCleanup(ruleId, ruleVersion, signal),
    enabled: open && Boolean(ruleId && ruleVersion),
    retry: false,
  });
  const preview = previewQuery.data ?? null;
  const canProceed =
    Boolean(preview) &&
    (disposition === "trash"
      ? Boolean(preview?.can_trash ?? preview?.can_purge)
      : Boolean(preview?.can_purge)) &&
    (disposition === "purge" || accepted);

  function handleOpenChange(next: boolean) {
    if (!next) {
      setDisposition("trash");
      setAccepted(false);
      setError("");
    }
    onOpenChange(next);
  }

  async function confirm() {
    if (!preview || !canProceed) return;
    setBusy(true);
    setError("");
    try {
      const result = await purgeRuleVersion(ruleId, ruleVersion, {
        request_id: requestId("rule-cleanup"),
        reason:
          disposition === "trash"
            ? "从规则版本列表移入回收站"
            : "从规则版本列表彻底删除",
        disposition,
        accept_trash: disposition === "trash" ? accepted : undefined,
      });
      onCompleted(result);
      onOpenChange(false);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog.Root open={open} onOpenChange={(next) => !busy && handleOpenChange(next)}>
      <Dialog.Portal>
        <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-50 bg-ink/35" />
        <Dialog.Content
          className="animate-dialog-in fixed left-1/2 top-1/2 z-50 max-h-[92vh] w-[min(560px,calc(100vw-24px))] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-overlay border border-line bg-surface shadow-overlay focus:outline-none"
          tabIndex={-1}
          onOpenAutoFocus={(event) => {
            event.preventDefault();
            document.getElementById("rule-cleanup-cancel")?.focus();
          }}
        >
          <header className="flex items-start justify-between gap-4 border-b border-line px-4 py-4 sm:px-6">
            <div className="flex items-start gap-3">
              <span
                className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-danger-soft text-danger"
                aria-hidden="true"
              >
                <Trash2 size={17} />
              </span>
              <div>
                <Dialog.Title className="text-[20px] leading-7 font-semibold tracking-[-0.01em] text-ink">
                  删除规则版本
                </Dialog.Title>
                <Dialog.Description className="mt-1 text-sm leading-6 text-ink-2">
                  只允许删除未被任务、任务定义、反馈、站点指针或活跃构建引用的旧版本；当前生效版本需先替换或停用。
                </Dialog.Description>
              </div>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control text-ink-3 hover:bg-surface-muted hover:text-ink"
                aria-label="关闭规则清理对话框"
                disabled={busy}
              >
                <X size={17} aria-hidden="true" />
              </button>
            </Dialog.Close>
          </header>

          <div className="space-y-4 px-4 pb-24 pt-5 sm:px-6">
            <div className="rounded-control border border-line bg-surface-muted px-3 py-2 text-xs leading-5 text-ink-2">
              <p className="font-medium text-ink">
                {ruleId}@{ruleVersion}
              </p>
              {preview ? (
                <p className="mt-0.5">
                  状态 {preview.status} · 文件{" "}
                  {preview.file_exists ? `${formatBytes(preview.bytes)}` : "已缺失"}
                </p>
              ) : null}
            </div>

            {previewQuery.isPending ? (
              <p className="text-sm text-ink-3" role="status">
                正在检查规则版本引用…
              </p>
            ) : null}
            {previewQuery.isError ? (
              <ErrorNotice
                title="读取清理预检失败"
                message={
                  previewQuery.error instanceof Error
                    ? previewQuery.error.message
                    : "无法读取规则版本引用。"
                }
                compact
                onRetry={() => void previewQuery.refetch()}
              />
            ) : null}

            {preview ? (
              <>
                <div className="grid grid-cols-3 gap-2 text-xs">
                  {referenceRows(preview).map(([label, value]) => (
                    <div
                      key={label}
                      className="rounded-control border border-line px-3 py-2"
                    >
                      <p className="text-ink-3">{label}</p>
                      <p className="mt-0.5 font-medium text-ink">
                        {formatNumber(value)}
                      </p>
                    </div>
                  ))}
                </div>

                {preview.blockers.length ? (
                  <div className="rounded-control border border-danger/25 bg-danger-soft px-3 py-2 text-xs leading-5 text-danger">
                    <p className="flex items-center gap-1.5 font-medium">
                      <AlertTriangle size={13} aria-hidden="true" />
                      仍被引用，不能清理
                    </p>
                    <ul className="mt-1 list-disc space-y-0.5 pl-4">
                      {preview.blockers.map((blocker) => (
                        <li key={blocker}>{blocker}</li>
                      ))}
                    </ul>
                  </div>
                ) : null}
                {preview.warnings.map((warning) => (
                  <p
                    key={warning}
                    className="rounded-control border border-warning/25 bg-warning-soft px-3 py-2 text-xs leading-5 text-warning"
                  >
                    {warning}
                  </p>
                ))}

                <div className="rounded-control border border-line bg-surface-muted px-3 py-2.5">
                  <p className="mb-2 text-[11px] font-medium text-ink">处理方式</p>
                  <div
                    role="radiogroup"
                    aria-label="规则版本处理方式"
                    className="grid gap-2"
                  >
                    <label className="flex cursor-pointer items-start gap-2 text-xs leading-5 text-ink-2">
                      <input
                        type="radio"
                        className="mt-0.5 h-3.5 w-3.5 accent-accent"
                        name="rule-cleanup-disposition"
                        value="trash"
                        aria-label="移入回收站"
                        checked={disposition === "trash"}
                        disabled={busy || !preview.can_trash}
                        onChange={() => {
                          setDisposition("trash");
                          setAccepted(false);
                        }}
                      />
                      <span>
                        <span className="font-medium text-ink">移入回收站</span>
                        <span className="mt-0.5 block text-[11px] text-ink-3">
                          文件移动 {formatBytes(preview.bytes)}，可在系统设置还原。
                        </span>
                      </span>
                    </label>
                    <label className="flex cursor-pointer items-start gap-2 text-xs leading-5 text-ink-2">
                      <input
                        type="radio"
                        className="mt-0.5 h-3.5 w-3.5 accent-accent"
                        name="rule-cleanup-disposition"
                        value="purge"
                        aria-label="彻底删除"
                        checked={disposition === "purge"}
                        disabled={busy || !preview.can_purge}
                        onChange={() => {
                          setDisposition("purge");
                          setAccepted(false);
                        }}
                      />
                      <span>
                        <span className="font-medium text-ink">彻底删除</span>
                        <span className="mt-0.5 block text-[11px] text-ink-3">
                          立即删除规则文件和账本记录，不可还原。
                        </span>
                      </span>
                    </label>
                  </div>
                  {disposition === "trash" ? (
                    <label
                      htmlFor="rule-cleanup-accept-trash"
                      className="mt-2 flex items-start gap-2 text-xs text-ink-2"
                    >
                      <Checkbox
                        id="rule-cleanup-accept-trash"
                        className="mt-0.5"
                        aria-label="我已知晓这个规则版本会移入回收站"
                        checked={accepted}
                        disabled={busy}
                        onChange={(event) => setAccepted(event.target.checked)}
                      />
                      <span>我已知晓这个规则版本会移入回收站</span>
                    </label>
                  ) : null}
                </div>
                {error ? (
                  <ErrorNotice title="清理失败" message={error} compact />
                ) : null}
              </>
            ) : null}
          </div>

          <footer className="flex justify-end gap-2 border-t border-line bg-surface-muted px-4 py-3 sm:px-6">
            <Button
              id="rule-cleanup-cancel"
              type="button"
              onClick={() => handleOpenChange(false)}
              disabled={busy}
            >
              取消
            </Button>
            <Button
              type="button"
              variant="danger"
              onClick={() => void confirm()}
              disabled={busy || !canProceed}
            >
              {busy ? "处理中…" : disposition === "trash" ? "移入回收站" : "彻底删除"}
            </Button>
          </footer>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
