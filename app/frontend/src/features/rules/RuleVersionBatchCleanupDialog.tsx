import * as Dialog from "@radix-ui/react-dialog";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Trash2, X } from "lucide-react";
import { useMemo, useState } from "react";
import {
  batchCleanupRuleVersions,
  getRuleVersionRunsPreview,
  getRuleVersionsBatchCleanupPreview,
  type RuleVersionBatchCleanupResult,
  type RuleVersionBatchCleanupPreview,
} from "../../lib/api";
import { formatBytes, formatNumber } from "../../lib/format";
import { Button } from "../../components/ui/Button";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { InlineNotice } from "../../components/ui/InlineNotice";

interface RuleVersionBatchCleanupDialogProps {
  open: boolean;
  ruleId: string;
  versions: string[];
  onOpenChange: (open: boolean) => void;
  onCompleted: (result: RuleVersionBatchCleanupResult) => void;
}

function requestId(prefix: string): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return `${prefix}-${crypto.randomUUID()}`;
  }
  return `${prefix}-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

/**
 * Batch rule-version deletion: aggregate preflight, optional associated-run
 * purge, one request and one confirmation. The server refuses the whole batch
 * when a version or associated run is still referenced.
 */
export function RuleVersionBatchCleanupDialog({
  open,
  ruleId,
  versions,
  onOpenChange,
  onCompleted,
}: RuleVersionBatchCleanupDialogProps) {
  const [target, setTarget] = useState<string[] | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [disposition, setDisposition] = useState<"trash" | "purge">("trash");
  const [purgeAcknowledged, setPurgeAcknowledged] = useState(false);
  const [purgeRuns, setPurgeRuns] = useState(false);
  const [runsAcknowledged, setRunsAcknowledged] = useState(false);
  const [warningOpen, setWarningOpen] = useState(false);

  const requested = useMemo(() => [...new Set(versions)].sort(), [versions]);
  const effective = target ?? requested;
  const previewQuery = useQuery<RuleVersionBatchCleanupPreview>({
    queryKey: [
      "rule-versions-batch-cleanup-preview",
      ruleId,
      effective.join(","),
      purgeRuns,
    ],
    queryFn: () =>
      getRuleVersionsBatchCleanupPreview(ruleId, effective, {
        purgeAssociatedRuns: purgeRuns,
      }),
    enabled: open && Boolean(ruleId) && effective.length > 0,
    retry: false,
  });
  const preview = previewQuery.data ?? null;
  const runPreviewQuery = useQuery({
    queryKey: ["rule-version-runs-preview", ruleId, effective.join(",")],
    queryFn: () => getRuleVersionRunsPreview(ruleId, effective),
    enabled: open && purgeRuns && Boolean(ruleId) && effective.length > 0,
    retry: false,
  });
  const runPreview = runPreviewQuery.data ?? null;
  const runsBlocked = Boolean(runPreview && !runPreview.can_proceed);
  const blockedCount = preview ? Object.keys(preview.blockers).length : 0;
  const canProceed =
    Boolean(preview) &&
    preview !== null &&
    preview.can_proceed &&
    (!purgeRuns || (Boolean(runPreview) && !runsBlocked)) &&
    (!purgeRuns || !runPreview?.run_count || runsAcknowledged);

  function reset() {
    setTarget(null);
    setBusy(false);
    setError("");
    setNotice("");
    setDisposition("trash");
    setPurgeAcknowledged(false);
    setPurgeRuns(false);
    setRunsAcknowledged(false);
    setWarningOpen(false);
  }

  function handleOpenChange(next: boolean) {
    if (busy) return;
    if (!next) reset();
    onOpenChange(next);
  }

  function keepDeletable() {
    if (!preview) return;
    setTarget(preview.deletable_versions);
    setError("");
  }

  async function confirm() {
    if (!preview || effective.length === 0) return;
    setWarningOpen(false);
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const result = await batchCleanupRuleVersions(ruleId, {
        request_id: requestId("rule-batch-cleanup"),
        versions: effective,
        disposition,
        accept_trash: disposition === "trash" ? true : undefined,
        purge_associated_runs: purgeRuns || undefined,
        accept_run_purge: purgeRuns ? true : undefined,
        reason: "从任务详情批量清理规则版本",
      });
      onCompleted(result);
      setNotice(
        result.status === "DONE"
          ? `已清理 ${result.versions.length} 个规则版本${
              result.run_cleanup?.run_ids.length
                ? `，并删除 ${result.run_cleanup.run_ids.length} 个关联运行`
                : ""
            }。`
          : `已清理文件，但有 ${result.residual_paths.length} 个文件残留，请查看结果。`,
      );
      if (result.status === "DONE") {
        onOpenChange(false);
      }
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy(false);
    }
  }

  function requestCleanup() {
    if (!canProceed) return;
    if (purgeRuns && !runsAcknowledged) {
      setError("请先勾选确认彻底删除关联运行及数据");
      return;
    }
    if (disposition === "purge" && !purgeAcknowledged) {
      setWarningOpen(true);
      return;
    }
    void confirm();
  }

  return (
    <Dialog.Root open={open} onOpenChange={handleOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-50 bg-ink/35" />
        <Dialog.Content
          className="animate-dialog-in fixed left-1/2 top-1/2 z-50 max-h-[92vh] w-[min(620px,calc(100vw-24px))] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-overlay border border-line bg-surface shadow-overlay focus:outline-none"
          tabIndex={-1}
          onOpenAutoFocus={(event) => {
            event.preventDefault();
            document.getElementById("rule-batch-cleanup-cancel")?.focus();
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
                  删除所选规则版本
                </Dialog.Title>
                <Dialog.Description className="mt-1 text-sm leading-6 text-ink-2">
                  一次预检所选版本，任一版本仍被引用时整批不执行。若旧规则不再保留数据，可同时彻底删除使用它们的运行。
                </Dialog.Description>
              </div>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control text-ink-3 hover:bg-surface-muted hover:text-ink"
                aria-label="关闭批量删除规则版本对话框"
                disabled={busy}
              >
                <X size={17} aria-hidden="true" />
              </button>
            </Dialog.Close>
          </header>

          <div className="space-y-4 px-4 pb-6 pt-5 sm:px-6">
            <div className="rounded-control border border-line bg-surface-muted px-3 py-2 text-xs leading-5 text-ink-2">
              <p className="font-medium text-ink">
                {ruleId} · {formatNumber(effective.length)} 个版本
              </p>
              {preview ? (
                <p className="mt-0.5">
                  共 {formatBytes(preview.total_bytes)} · 可清理{" "}
                  {formatNumber(preview.deletable_versions.length)} 个
                  {blockedCount ? ` · ${formatNumber(blockedCount)} 个仍被引用` : ""}
                </p>
              ) : null}
            </div>

            {previewQuery.isPending ? (
              <p className="text-sm text-ink-3" role="status">
                正在检查所选规则版本…
              </p>
            ) : null}
            {previewQuery.isError ? (
              <ErrorNotice
                title="读取批量预检失败"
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
                {preview.blockers && Object.keys(preview.blockers).length ? (
                  <div className="rounded-control border border-danger/25 bg-danger-soft px-3 py-2 text-xs leading-5 text-danger">
                    <p className="flex items-center gap-1.5 font-medium">
                      <AlertTriangle size={13} aria-hidden="true" />
                      以下版本仍被引用
                    </p>
                    <ul className="mt-1 space-y-1">
                      {Object.entries(preview.blockers).map(([version, blockers]) => (
                        <li key={version}>
                          <span className="font-mono">{version}</span>：
                          {blockers.join("；")}
                        </li>
                      ))}
                    </ul>
                    {preview.deletable_versions.length &&
                    preview.deletable_versions.length < effective.length ? (
                      <Button
                        size="sm"
                        variant="secondary"
                        className="mt-2"
                        onClick={keepDeletable}
                        disabled={busy}
                      >
                        只保留可清理的 {formatNumber(preview.deletable_versions.length)}{" "}
                        个
                      </Button>
                    ) : null}
                  </div>
                ) : null}

                {Object.entries(preview.warnings).length ? (
                  <div className="space-y-1">
                    {Object.entries(preview.warnings).map(([version, warnings]) => (
                      <p
                        key={version}
                        className="rounded-control border border-warning/25 bg-warning-soft px-3 py-2 text-xs leading-5 text-warning"
                      >
                        <span className="font-mono">{version}</span>：
                        {warnings.join("；")}
                      </p>
                    ))}
                  </div>
                ) : null}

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
                        name="rule-batch-disposition"
                        value="trash"
                        aria-label="移入回收站"
                        checked={disposition === "trash"}
                        disabled={busy}
                        onChange={() => {
                          setDisposition("trash");
                          setPurgeAcknowledged(false);
                        }}
                      />
                      <span>
                        <span className="font-medium text-ink">移入回收站</span>
                        <span className="mt-0.5 block text-[11px] text-ink-3">
                          规则文件移入回收站，可在系统设置还原。
                        </span>
                      </span>
                    </label>
                    <label className="flex cursor-pointer items-start gap-2 text-xs leading-5 text-ink-2">
                      <input
                        type="radio"
                        className="mt-0.5 h-3.5 w-3.5 accent-accent"
                        name="rule-batch-disposition"
                        value="purge"
                        aria-label="彻底删除"
                        checked={disposition === "purge"}
                        disabled={busy}
                        onChange={() => {
                          setDisposition("purge");
                          setPurgeAcknowledged(false);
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
                  {disposition === "purge" ? (
                    <label className="mt-2 flex cursor-pointer items-start gap-2 border-t border-line pt-2 text-xs leading-5 text-ink-2">
                      <input
                        type="checkbox"
                        className="mt-0.5 h-3.5 w-3.5 accent-danger"
                        checked={purgeAcknowledged}
                        disabled={busy}
                        aria-label="我已了解彻底删除不可恢复"
                        onChange={(event) => setPurgeAcknowledged(event.target.checked)}
                      />
                      <span className="font-medium text-ink">
                        我已了解彻底删除不可恢复
                      </span>
                    </label>
                  ) : null}
                </div>

                <div className="rounded-control border border-line bg-surface-muted px-3 py-2.5">
                  <label className="flex cursor-pointer items-start gap-2 text-xs leading-5 text-ink-2">
                    <input
                      type="checkbox"
                      className="mt-0.5 h-3.5 w-3.5 accent-danger"
                      checked={purgeRuns}
                      disabled={busy}
                      aria-label="同时彻底删除关联运行及数据"
                      onChange={(event) => {
                        setPurgeRuns(event.target.checked);
                        setRunsAcknowledged(false);
                        setError("");
                      }}
                    />
                    <span>
                      <span className="font-medium text-ink">
                        同时彻底删除关联运行及数据
                      </span>
                      <span className="mt-0.5 block text-[11px] leading-5 text-ink-3">
                        永久删除使用这些版本的运行记录、结果、过程数据和关联反馈，立即释放空间；不可恢复。
                      </span>
                    </span>
                  </label>
                  {purgeRuns ? (
                    <div className="mt-2 border-t border-line pt-2">
                      {runPreviewQuery.isPending ? (
                        <p className="text-[11px] text-ink-3" role="status">
                          正在检查关联运行…
                        </p>
                      ) : null}
                      {runPreviewQuery.isError ? (
                        <ErrorNotice
                          title="读取关联运行失败"
                          message={
                            runPreviewQuery.error instanceof Error
                              ? runPreviewQuery.error.message
                              : "无法读取关联运行。"
                          }
                          compact
                          onRetry={() => void runPreviewQuery.refetch()}
                        />
                      ) : null}
                      {runPreview ? (
                        <>
                          <p className="text-[11px] leading-5 text-ink-2">
                            {formatNumber(runPreview.run_count)} 个运行 ·{" "}
                            {formatBytes(runPreview.total_bytes)}
                          </p>
                          <ul className="mt-1 space-y-1 text-[11px] leading-5 text-ink-2">
                            {runPreview.items.slice(0, 6).map((item) => (
                              <li
                                key={item.task_id}
                                className="flex flex-wrap items-center gap-x-2 gap-y-0.5"
                              >
                                <span className="font-mono text-ink">
                                  {item.task_id}
                                </span>
                                <span className="text-ink-3">{item.state}</span>
                                <span className="text-ink-3">
                                  {formatBytes(item.bytes)}
                                </span>
                                {item.feedback_count ? (
                                  <span className="text-ink-3">
                                    反馈 {item.feedback_count}
                                  </span>
                                ) : null}
                                {!item.can_purge ? (
                                  <span className="text-danger">
                                    {item.blockers.join("；") || "当前状态不可彻底删除"}
                                  </span>
                                ) : null}
                              </li>
                            ))}
                          </ul>
                          {runPreview.items.length > 6 ? (
                            <p className="mt-0.5 text-[11px] text-ink-3">
                              另有 {runPreview.items.length - 6} 个运行未展开。
                            </p>
                          ) : null}
                          {runsBlocked ? (
                            <p className="mt-1 text-[11px] leading-5 text-danger">
                              有关联运行未结束或被活跃构建引用，不能同时删除；请先结束或清理这些运行。
                            </p>
                          ) : runPreview.run_count ? (
                            <label className="mt-2 flex cursor-pointer items-start gap-2 text-xs leading-5 text-ink-2">
                              <input
                                type="checkbox"
                                className="mt-0.5 h-3.5 w-3.5 accent-danger"
                                checked={runsAcknowledged}
                                disabled={busy}
                                aria-label="我已了解关联运行和数据不可恢复"
                                onChange={(event) =>
                                  setRunsAcknowledged(event.target.checked)
                                }
                              />
                              <span className="font-medium text-ink">
                                我已了解关联运行和数据不可恢复
                              </span>
                            </label>
                          ) : (
                            <p className="mt-1 text-[11px] text-ink-3">
                              这些版本没有关联运行，不需要额外删除。
                            </p>
                          )}
                        </>
                      ) : null}
                    </div>
                  ) : null}
                </div>

                {error ? (
                  <ErrorNotice title="批量清理失败" message={error} compact />
                ) : null}
                {notice ? (
                  <InlineNotice tone="success" title="已完成">
                    {notice}
                  </InlineNotice>
                ) : null}
              </>
            ) : null}
          </div>

          <footer className="flex justify-end gap-2 border-t border-line bg-surface-muted px-4 py-3 sm:px-6">
            <Button
              id="rule-batch-cleanup-cancel"
              type="button"
              onClick={() => handleOpenChange(false)}
              disabled={busy}
            >
              取消
            </Button>
            <Button
              type="button"
              variant="danger"
              onClick={requestCleanup}
              disabled={busy || !canProceed}
            >
              {busy
                ? "处理中…"
                : disposition === "trash"
                  ? `删除 ${formatNumber(effective.length)} 个版本`
                  : `彻底删除 ${formatNumber(effective.length)} 个版本`}
            </Button>
          </footer>

          <Dialog.Root
            open={warningOpen}
            onOpenChange={(next) => {
              if (!busy) setWarningOpen(next);
            }}
          >
            <Dialog.Portal>
              <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-[60] bg-ink/45" />
              <Dialog.Content
                className="animate-dialog-in fixed left-1/2 top-1/2 z-[60] w-[min(520px,calc(100vw-24px))] -translate-x-1/2 -translate-y-1/2 rounded-overlay border border-line bg-surface shadow-overlay focus:outline-none"
                tabIndex={-1}
                onOpenAutoFocus={(event) => {
                  event.preventDefault();
                  document.getElementById("rule-batch-warning-cancel")?.focus();
                }}
              >
                <header className="flex items-start gap-3 border-b border-line px-4 py-4 sm:px-5">
                  <span
                    className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-danger-soft text-danger"
                    aria-hidden="true"
                  >
                    <AlertTriangle size={17} />
                  </span>
                  <div>
                    <Dialog.Title className="text-[18px] leading-6 font-semibold tracking-[-0.01em] text-ink">
                      彻底删除所选规则版本？
                    </Dialog.Title>
                    <Dialog.Description className="mt-1 text-sm leading-6 text-ink-2">
                      这是不可恢复操作，删除后不会进入回收站，也不能还原。
                    </Dialog.Description>
                  </div>
                </header>

                <div className="space-y-3 px-4 py-5 text-sm leading-6 text-ink-2 sm:px-5">
                  <div className="rounded-control border border-danger/25 bg-danger-soft px-3 py-3 text-xs leading-5 text-danger">
                    <p className="font-medium text-ink">
                      {formatNumber(effective.length)} 个规则版本
                    </p>
                    <p className="mt-1">将删除规则文件和账本记录。</p>
                    {purgeRuns && runPreview?.run_count ? (
                      <p className="mt-1">
                        并永久删除 {formatNumber(runPreview.run_count)} 个关联运行、
                        结果、过程数据和关联反馈。
                      </p>
                    ) : null}
                  </div>
                </div>

                <footer className="flex justify-end gap-2 border-t border-line bg-surface-muted px-4 py-3 sm:px-5">
                  <Button
                    id="rule-batch-warning-cancel"
                    type="button"
                    onClick={() => setWarningOpen(false)}
                    disabled={busy}
                  >
                    返回检查
                  </Button>
                  <Button
                    type="button"
                    variant="danger"
                    onClick={() => void confirm()}
                    disabled={busy}
                  >
                    {busy ? "处理中…" : "彻底删除"}
                  </Button>
                </footer>
              </Dialog.Content>
            </Dialog.Portal>
          </Dialog.Root>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
