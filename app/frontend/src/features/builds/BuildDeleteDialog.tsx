import * as Dialog from "@radix-ui/react-dialog";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Trash2, X } from "lucide-react";
import { useMemo, useState } from "react";
import {
  batchDeleteBuilds,
  previewBuildDelete,
  type BuildDeletePreview,
  type BuildDeleteResult,
} from "../../lib/api";
import { formatBytes, formatNumber } from "../../lib/format";
import { Button } from "../../components/ui/Button";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { Checkbox } from "../../components/ui/Input";

interface BuildDeleteDialogProps {
  open: boolean;
  buildIds: string[];
  onOpenChange: (open: boolean) => void;
  onCompleted: (result: BuildDeleteResult) => void;
}

function requestId(prefix: string): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return `${prefix}-${crypto.randomUUID()}`;
  }
  return `${prefix}-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function stateLabel(state: string): string {
  const labels: Record<string, string> = {
    QUEUED: "排队中",
    CREATED: "已创建",
    RUNNING: "运行中",
    PAUSING: "暂停中",
    PAUSED: "已暂停",
    VALIDATING: "验证中",
    FINISHED: "已结束",
    CANCELLED: "已取消",
  };
  return labels[state] ?? state;
}

/**
 * Permanent build-record deletion. The dialog freezes the requested ids when
 * opened, previews blockers and workspace size, and only sends one batch
 * request after the operator explicitly accepts the irreversible consequence.
 */
export function BuildDeleteDialog({
  open,
  buildIds,
  onOpenChange,
  onCompleted,
}: BuildDeleteDialogProps) {
  const requested = useMemo(
    () => [...new Set(buildIds.filter(Boolean))].sort(),
    [buildIds],
  );
  const [target, setTarget] = useState<string[] | null>(null);
  const [acknowledged, setAcknowledged] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const effective = target ?? requested;
  const previewQuery = useQuery<BuildDeletePreview>({
    queryKey: ["build-delete-preview", effective.join(",")],
    queryFn: () => previewBuildDelete(effective),
    enabled: open && effective.length > 0,
    retry: false,
  });
  const preview = previewQuery.data ?? null;
  const blockers = preview?.blockers ?? [];
  const missing = preview?.missing ?? [];
  const canShrink =
    preview !== null &&
    preview.deletable_build_ids.length > 0 &&
    (blockers.length > 0 || missing.length > 0);
  const canDelete =
    Boolean(preview?.can_delete) && acknowledged && !busy && !previewQuery.isFetching;

  function handleOpenChange(next: boolean) {
    if (busy) return;
    onOpenChange(next);
  }

  async function confirmDelete() {
    if (!preview?.can_delete || !acknowledged || busy) return;
    setBusy(true);
    setError("");
    try {
      const result = await batchDeleteBuilds(effective, requestId("build-delete"));
      onCompleted(result);
      onOpenChange(false);
    } catch (exception) {
      setError(exception instanceof Error ? exception.message : String(exception));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog.Root open={open} onOpenChange={handleOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-50 bg-ink/35" />
        <Dialog.Content
          className="animate-dialog-in fixed top-1/2 left-1/2 z-50 max-h-[92vh] w-[min(680px,calc(100vw-24px))] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-overlay border border-line bg-surface shadow-overlay focus:outline-none"
          onOpenAutoFocus={(event) => {
            event.preventDefault();
            document.getElementById("build-delete-cancel")?.focus();
          }}
        >
          <header className="flex items-start justify-between gap-4 border-b border-line px-4 py-4 sm:px-6">
            <div className="flex items-start gap-3">
              <span
                className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-danger-soft text-danger"
                aria-hidden="true"
              >
                <AlertTriangle size={17} />
              </span>
              <div>
                <Dialog.Title className="text-[20px] leading-7 font-semibold tracking-[-0.01em] text-ink">
                  删除构建记录
                </Dialog.Title>
                <Dialog.Description className="mt-1 text-sm leading-6 text-ink-2">
                  构建记录、续话记录和构建工作区将被永久删除，不能还原。规则版本、任务、运行和反馈会保留。
                </Dialog.Description>
              </div>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control text-ink-3 hover:bg-surface-muted hover:text-ink"
                aria-label="关闭删除构建对话框"
                disabled={busy}
              >
                <X size={17} aria-hidden="true" />
              </button>
            </Dialog.Close>
          </header>

          <div className="space-y-4 px-4 py-5 sm:px-6">
            {previewQuery.isPending ? (
              <p className="rounded-control border border-line bg-surface-muted px-3 py-3 text-sm text-ink-2">
                正在读取删除预检…
              </p>
            ) : null}

            {previewQuery.error ? (
              <ErrorNotice
                title="读取删除预检失败"
                message={
                  previewQuery.error instanceof Error
                    ? previewQuery.error.message
                    : String(previewQuery.error)
                }
                compact
              />
            ) : null}

            {preview ? (
              <>
                <div className="grid gap-2 rounded-panel border border-line bg-surface-muted px-4 py-3 text-sm sm:grid-cols-2">
                  <p className="text-ink-2">
                    已选{" "}
                    <span className="font-semibold text-ink">
                      {formatNumber(preview.requested)}
                    </span>{" "}
                    条，可删除{" "}
                    <span className="font-semibold text-ink">
                      {formatNumber(preview.deletable_build_ids.length)}
                    </span>{" "}
                    条
                  </p>
                  <p className="text-ink-2 sm:text-right">
                    工作区 {formatBytes(preview.total_bytes)} ·{" "}
                    {formatNumber(preview.total_files)} 个文件
                  </p>
                  {blockers.length > 0 || missing.length > 0 ? (
                    <p className="text-danger sm:col-span-2">
                      有 {formatNumber(blockers.length + missing.length)} 个构建不能删除
                      {missing.length > 0
                        ? `，其中 ${formatNumber(missing.length)} 条记录已不存在`
                        : ""}
                      。
                    </p>
                  ) : null}
                </div>

                {target === null && canShrink ? (
                  <div className="flex flex-wrap items-center justify-between gap-2 rounded-control border border-warning/30 bg-warning-soft px-3 py-2.5 text-xs leading-5 text-ink-2">
                    <span>缩小到可删除的构建后可以继续。</span>
                    <Button
                      type="button"
                      size="sm"
                      onClick={() => {
                        setTarget(preview.deletable_build_ids);
                        setAcknowledged(false);
                        setError("");
                      }}
                    >
                      只删除可删除的 {formatNumber(preview.deletable_build_ids.length)}{" "}
                      条
                    </Button>
                  </div>
                ) : null}

                <div className="max-h-[38vh] space-y-2 overflow-y-auto pr-1">
                  {preview.items.map((item) => {
                    const blocked = !item.can_delete;
                    return (
                      <div
                        key={item.build_id}
                        className={
                          blocked
                            ? "rounded-control border border-danger/25 bg-danger-soft px-3 py-2.5"
                            : "rounded-control border border-line px-3 py-2.5"
                        }
                      >
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div className="min-w-0">
                            <p className="truncate font-mono text-xs text-ink">
                              {item.build_id}
                            </p>
                            <p className="mt-0.5 text-xs text-ink-3">
                              {item.site_key} · {stateLabel(item.state)}
                              {item.outcome ? ` · ${item.outcome}` : ""}
                            </p>
                          </div>
                          <div className="text-right text-xs text-ink-3">
                            <p>
                              {item.workspace_exists
                                ? `${formatBytes(item.bytes)} · ${formatNumber(item.files)} 个文件`
                                : "工作区已缺失"}
                            </p>
                            {item.continuations > 0 ? (
                              <p>续话 {formatNumber(item.continuations)} 条</p>
                            ) : null}
                          </div>
                        </div>
                        {blocked ? (
                          <ul className="mt-1.5 space-y-1 text-xs leading-5 text-danger">
                            {item.blockers.map((blocker) => (
                              <li
                                key={`${item.build_id}-${blocker.code}-${blocker.message}`}
                              >
                                {blocker.message}
                              </li>
                            ))}
                          </ul>
                        ) : null}
                      </div>
                    );
                  })}
                  {missing.map((buildId) => (
                    <div
                      key={`missing-${buildId}`}
                      className="rounded-control border border-danger/25 bg-danger-soft px-3 py-2.5 text-xs leading-5 text-danger"
                    >
                      <span className="font-mono">{buildId}</span> 已不存在
                    </div>
                  ))}
                </div>

                <div className="rounded-control border border-line px-3 py-3">
                  <div className="flex items-start gap-2 text-sm leading-6 text-ink-2">
                    <Checkbox
                      id="build-delete-acknowledged"
                      checked={acknowledged}
                      onChange={(event) => setAcknowledged(event.target.checked)}
                      disabled={busy || !preview.can_delete}
                    />
                    <label htmlFor="build-delete-acknowledged">
                      我已了解构建记录、工作区文件和证据不可恢复。
                    </label>
                  </div>
                  <p className="mt-1 pl-6 text-[11px] leading-5 text-ink-3">
                    这是永久删除，不会进入回收站；删除前请确认规则版本和任务数据不再需要这条构建证据。
                  </p>
                </div>
              </>
            ) : null}

            {error ? <ErrorNotice title="删除失败" message={error} compact /> : null}
          </div>

          <footer className="flex flex-wrap items-center justify-end gap-2 border-t border-line bg-surface-muted px-4 py-3 sm:px-6">
            <Button
              id="build-delete-cancel"
              type="button"
              onClick={() => handleOpenChange(false)}
              disabled={busy}
            >
              取消
            </Button>
            <Button
              type="button"
              variant="danger"
              onClick={() => void confirmDelete()}
              disabled={!canDelete}
            >
              {busy ? (
                "处理中…"
              ) : (
                <>
                  <Trash2 size={14} aria-hidden="true" />
                  永久删除
                  {preview
                    ? ` ${formatNumber(preview.deletable_build_ids.length)} 条`
                    : ""}
                </>
              )}
            </Button>
          </footer>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
