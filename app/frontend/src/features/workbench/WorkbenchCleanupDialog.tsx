import * as Dialog from "@radix-ui/react-dialog";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Trash2, X } from "lucide-react";
import { useState } from "react";
import {
  cleanupTask,
  cleanupWorkbenchNode,
  getTaskCleanup,
  getWorkbenchNodeCleanup,
  type WorkbenchCleanupActionRequest,
  type WorkbenchCleanupLevel,
  type WorkbenchDefinitionCleanupPreview,
  type WorkbenchGroupCleanupPreview,
  type WorkbenchRunCleanupPreview,
} from "../../lib/api";
import { formatBytes, formatNumber, taskStatusLabel } from "../../lib/format";
import { Button } from "../../components/ui/Button";
import { Checkbox, Input } from "../../components/ui/Input";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { cn } from "../../lib/cn";

export type WorkbenchCleanupTarget =
  | { kind: "node"; nodeId: string; name: string }
  | { kind: "group"; nodeId: string; name: string }
  | { kind: "run"; taskId: string; name: string };

export interface WorkbenchCleanupOutcome {
  level: WorkbenchCleanupLevel;
  deleted: boolean;
  bytes: number;
  files: number;
  nodeIds?: string[];
  taskIds?: string[];
}

interface WorkbenchCleanupDialogProps {
  open: boolean;
  target: WorkbenchCleanupTarget | null;
  onOpenChange: (open: boolean) => void;
  onCompleted: (message: string, outcome: WorkbenchCleanupOutcome) => void;
}

const LEVEL_META: Record<
  WorkbenchCleanupLevel,
  { title: string; hint: string; cta: string }
> = {
  details: {
    title: "清理过程数据",
    hint: "保留任务、采集结果和运行摘要；删除日志、工作项、请求记录和临时文件。",
    cta: "清理过程数据",
  },
  results: {
    title: "清理采集结果",
    hint: "保留任务、运行记录和运行摘要；删除商品 CSV、明细、导出文件和过程数据。",
    cta: "清理采集结果",
  },
  remove_task: {
    title: "删除任务，保留运行记录",
    hint: "任务从目录树删除；历史运行、采集结果和验收反馈保留。",
    cta: "删除任务",
  },
  delete_task: {
    title: "删除任务及全部数据",
    hint: "删除任务、全部运行、采集结果和过程数据；不可恢复。",
    cta: "删除任务和全部数据",
  },
  delete_run: {
    title: "删除运行记录",
    hint: "删除这次运行、采集结果和过程数据；不可恢复。",
    cta: "删除运行记录",
  },
};

const REQUIREMENT_LABELS: Record<string, string> = {
  accept_no_continue: "我知晓清理后不能续采",
  accept_delivery_impact: "我接受分组导出缺少该站点结果",
  accept_feedback_impact: "我接受验收反馈中的样本可能无法预览",
  detach_batch: "同时解除分组关联",
  purge_feedback: "同时删除关联验收反馈",
  accept_unrecoverable: "我已知晓不可恢复",
};

function targetKey(target: WorkbenchCleanupTarget | null): string {
  if (!target) return "";
  if (target.kind === "run") return `run:${target.taskId}`;
  return `${target.kind}:${target.nodeId}`;
}

function makeRequestId(target: WorkbenchCleanupTarget): string {
  const random =
    typeof crypto !== "undefined" && "randomUUID" in crypto
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(36).slice(2)}`;
  return `cleanup-${target.kind}-${random}`;
}

function batchLinkText(
  preview: WorkbenchDefinitionCleanupPreview | WorkbenchRunCleanupPreview,
): string {
  const links = preview.batch_links ?? [];
  if (!links.length) return "";
  const unique = new Set(
    links.map(
      (link) =>
        `${link.batch_name ?? link.batch_id} / ${link.site_key} / ${
          link.field === "delivery_task_id" ? "交付结果" : "当前运行"
        }`,
    ),
  );
  return [...unique].join("、");
}

function isDefinitionPreview(
  preview: WorkbenchDefinitionCleanupPreview | WorkbenchRunCleanupPreview | null,
): preview is WorkbenchDefinitionCleanupPreview | WorkbenchGroupCleanupPreview {
  return Boolean(preview && "runs" in preview);
}

function isGroupPreview(
  preview: WorkbenchDefinitionCleanupPreview | null,
): preview is WorkbenchGroupCleanupPreview {
  return Boolean(preview && "node_ids" in preview && "task_count" in preview);
}

function levelTitle(level: WorkbenchCleanupLevel): string {
  return LEVEL_META[level].title;
}

export function WorkbenchCleanupDialog({
  open,
  target,
  onOpenChange,
  onCompleted,
}: WorkbenchCleanupDialogProps) {
  const [level, setLevel] = useState<WorkbenchCleanupLevel | null>(null);
  const [confirmed, setConfirmed] = useState<Record<string, boolean>>({});
  const [confirmName, setConfirmName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [requestId] = useState(() => (target ? makeRequestId(target) : ""));

  function chooseLevel(next: WorkbenchCleanupLevel) {
    setLevel(next);
    setConfirmed({});
    setConfirmName("");
  }

  const previewQuery = useQuery<
    | WorkbenchDefinitionCleanupPreview
    | WorkbenchGroupCleanupPreview
    | WorkbenchRunCleanupPreview
  >({
    queryKey: ["cleanup-preview", target?.kind ?? "", targetKey(target)],
    queryFn: ({ signal }) => {
      if (!target) throw new Error("cleanup target is missing");
      return target.kind === "run"
        ? getTaskCleanup(target.taskId, signal)
        : getWorkbenchNodeCleanup(target.nodeId, signal);
    },
    enabled: open && Boolean(target),
    retry: false,
  });
  const preview = previewQuery.data ?? null;
  const taskPreview = isDefinitionPreview(preview) ? preview : null;
  const groupPreview =
    target?.kind === "group" && isGroupPreview(taskPreview) ? taskPreview : null;

  const levels = preview?.levels ?? [];
  const effectiveLevel =
    level && levels.some((item) => item.level === level && item.available)
      ? level
      : (levels.find((item) => item.available)?.level ?? null);
  const selected = levels.find((item) => item.level === effectiveLevel) ?? null;
  const blockers = selected?.blockers ?? preview?.blockers ?? [];
  const requires = selected?.requires ?? [];
  const confirmTarget =
    taskPreview?.name ??
    (target?.kind === "run" ? target.taskId : (target?.name ?? ""));
  const confirmNameMatches =
    !requires.includes("confirm_name") ||
    (confirmName.trim() !== "" && confirmName.trim() === String(confirmTarget).trim());
  const requirementsMet = requires.every((requirement) => {
    if (requirement === "confirm_name") return confirmNameMatches;
    return Boolean(confirmed[requirement]);
  });
  const canConfirm =
    Boolean(selected?.available) && !busy && blockers.length === 0 && requirementsMet;

  async function confirm() {
    if (!target || !preview || !selected) return;
    setBusy(true);
    setError("");
    const body: WorkbenchCleanupActionRequest = {
      level: selected.level,
      request_id: requestId || makeRequestId(target),
    };
    for (const requirement of selected.requires) {
      if (requirement === "confirm_name") {
        body.confirm_name = confirmName.trim();
      } else if (requirement === "purge_feedback") {
        body.purge_feedback = true;
      } else if (requirement === "detach_batch") {
        body.detach_batch = true;
      } else {
        (body as unknown as Record<string, unknown>)[requirement] = true;
      }
    }
    try {
      const result =
        target.kind === "run"
          ? await cleanupTask(target.taskId, body)
          : await cleanupWorkbenchNode(target.nodeId, body);
      const deleted =
        selected.level === "delete_run" ||
        selected.level === "remove_task" ||
        selected.level === "delete_task";
      const name =
        taskPreview?.name ?? (target.kind === "run" ? target.taskId : target.name);
      const groupTaskCount = groupPreview?.task_count ?? taskPreview?.runs.length ?? 0;
      const message =
        selected.level === "details"
          ? target.kind === "group"
            ? `已清理目录「${name}」下 ${groupTaskCount} 个任务的过程数据，释放 ${formatBytes(result.bytes)}；采集结果和运行摘要保留。`
            : `已清理「${name}」的过程数据，释放 ${formatBytes(result.bytes)}；采集结果和运行摘要保留。`
          : selected.level === "results"
            ? target.kind === "group"
              ? `已清理目录「${name}」下 ${groupTaskCount} 个任务的采集结果，释放 ${formatBytes(result.bytes)}；运行记录和运行摘要保留。`
              : `已清理「${name}」的采集结果，释放 ${formatBytes(result.bytes)}；运行记录和运行摘要保留。`
            : selected.level === "remove_task"
              ? target.kind === "group"
                ? `已删除目录「${name}」下的 ${groupTaskCount} 个任务；运行记录和结果保留在最近运行。`
                : `已删除任务「${name}」；运行记录和结果保留在最近运行。`
              : selected.level === "delete_task"
                ? target.kind === "group"
                  ? `已删除目录「${name}」下的 ${groupTaskCount} 个任务及其全部运行。`
                  : `已删除任务「${name}」及其全部运行。`
                : `已删除运行记录 ${target.kind === "run" ? target.taskId : name}。`;
      onCompleted(result.duplicate ? `${message} 这次请求已经完成过。` : message, {
        level: selected.level,
        deleted,
        bytes: result.bytes,
        files: result.files,
        nodeIds: result.node_ids,
        taskIds: result.task_ids,
      });
      onOpenChange(false);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy(false);
    }
  }

  const title =
    target?.kind === "run"
      ? `清理数据 · ${target.name || target.taskId}`
      : target?.kind === "group"
        ? `清理数据 · ${target?.name ?? ""}（目录）`
        : `清理数据 · ${target?.name ?? ""}`;
  const description =
    target?.kind === "group"
      ? "清理范围包含目录和嵌套目录下的全部任务；目录本身保留。选择保留层级后，不可恢复的操作需要显式确认。"
      : "选择保留层级；清理会删除部分数据，删除会移除对象记录。不可恢复的操作需要显式确认。";

  return (
    <Dialog.Root open={open} onOpenChange={(next) => !busy && onOpenChange(next)}>
      <Dialog.Portal>
        <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-50 bg-ink/35" />
        <Dialog.Content
          className="animate-dialog-in fixed left-1/2 top-1/2 z-50 max-h-[92vh] w-[min(640px,calc(100vw-24px))] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-overlay border border-line bg-surface shadow-overlay focus:outline-none"
          tabIndex={-1}
          onOpenAutoFocus={(event) => {
            event.preventDefault();
            document.getElementById("workbench-cleanup-cancel")?.focus();
          }}
        >
          <header className="flex items-start justify-between gap-4 border-b border-line px-4 py-4 sm:px-6">
            <div className="flex items-start gap-3">
              <span
                className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-danger-soft text-danger"
                aria-hidden="true"
              >
                {target?.kind === "run" ? (
                  <Trash2 size={17} />
                ) : (
                  <AlertTriangle size={17} />
                )}
              </span>
              <div>
                <Dialog.Title className="text-[20px] leading-7 font-semibold tracking-[-0.01em] text-ink">
                  {title}
                </Dialog.Title>
                <Dialog.Description className="mt-1 text-sm leading-6 text-ink-2">
                  {description}
                </Dialog.Description>
              </div>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control text-ink-3 hover:bg-surface-muted hover:text-ink"
                aria-label="关闭清理对话框"
                disabled={busy}
              >
                <X size={17} aria-hidden="true" />
              </button>
            </Dialog.Close>
          </header>

          <div className="space-y-4 px-4 py-5 sm:px-6">
            <div className="rounded-control border border-line bg-surface-muted px-3 py-3 text-xs leading-5 text-ink-2">
              <p className="font-medium text-ink">
                {taskPreview?.name ?? target?.name ?? ""}
              </p>
              <p className="mt-0.5">
                {target?.kind === "run"
                  ? `运行编号 ${target.taskId}`
                  : `${groupPreview ? `目录下 ${formatNumber(groupPreview.task_count)} 个任务 · ` : ""}${formatNumber(taskPreview?.run_count ?? 0)} 个运行 · ${formatNumber(
                      taskPreview?.active_count ?? 0,
                    )} 个未结束`}
              </p>
              {preview ? (
                <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
                  <span>总占用 {formatBytes(preview.bytes)}</span>
                  <span>{formatNumber(preview.files)} 个文件</span>
                  <span>关联验收反馈 {formatNumber(preview.feedback_count ?? 0)}</span>
                </div>
              ) : null}
              {target?.kind === "group" ? (
                <p className="mt-1">清理范围包含嵌套目录中的全部任务；目录本身保留。</p>
              ) : null}
            </div>

            {previewQuery.isPending ? (
              <p className="text-sm text-ink-3" role="status">
                正在检查引用和可清理范围…
              </p>
            ) : null}
            {previewQuery.isError ? (
              <ErrorNotice
                title="读取清理预检失败"
                message={
                  previewQuery.error instanceof Error
                    ? previewQuery.error.message
                    : "无法读取清理预检。"
                }
                compact
                onRetry={() => void previewQuery.refetch()}
              />
            ) : null}

            {preview ? (
              <>
                {levels.length ? (
                  <div>
                    <p className="mb-2 text-xs font-medium text-ink">清理方式</p>
                    <div role="radiogroup" aria-label="清理方式" className="grid gap-2">
                      {levels.map((option) => (
                        <label
                          key={option.level}
                          className={cn(
                            "flex cursor-pointer gap-3 rounded-control border px-3 py-3 transition-colors",
                            option.available
                              ? "border-line hover:border-line-strong hover:bg-surface-muted"
                              : "cursor-not-allowed border-line bg-surface-muted opacity-60",
                            effectiveLevel === option.level && option.available
                              ? "border-accent bg-accent-soft/40 ring-1 ring-accent/20"
                              : "",
                          )}
                        >
                          <input
                            type="radio"
                            className="mt-1 h-4 w-4 accent-accent"
                            name="workbench-cleanup-level"
                            value={option.level}
                            checked={effectiveLevel === option.level}
                            disabled={!option.available || busy}
                            onChange={() => chooseLevel(option.level)}
                          />
                          <span className="min-w-0 flex-1">
                            <span className="flex flex-wrap items-center justify-between gap-2">
                              <span className="text-sm font-medium text-ink">
                                {levelTitle(option.level)}
                              </span>
                              <span className="text-[11px] text-ink-3">
                                {option.frees_bytes > 0
                                  ? `约释放 ${formatBytes(option.frees_bytes)}`
                                  : "不释放空间"}
                              </span>
                            </span>
                            <span className="mt-1 block text-xs leading-5 text-ink-2">
                              {LEVEL_META[option.level].hint}
                            </span>
                            {!option.available && option.blockers.length ? (
                              <span className="mt-1 block text-[11px] leading-5 text-danger">
                                {option.blockers[0]}
                              </span>
                            ) : null}
                          </span>
                        </label>
                      ))}
                    </div>
                  </div>
                ) : (
                  <p className="text-sm text-ink-3">服务端没有返回可用的清理方式。</p>
                )}

                {blockers.length ? (
                  <div className="rounded-control border border-danger/25 bg-danger-soft px-3 py-2 text-xs leading-5 text-danger">
                    {blockers.map((blocker) => (
                      <p key={blocker}>{blocker}</p>
                    ))}
                  </div>
                ) : null}

                {requires.length ? (
                  <div className="space-y-2 rounded-control border border-warning/30 bg-warning-soft px-3 py-3 text-xs leading-5 text-warning">
                    <p className="font-medium">执行前确认</p>
                    {requires.includes("detach_batch") && batchLinkText(preview) ? (
                      <p>会解除分组关联：{batchLinkText(preview)}</p>
                    ) : null}
                    {requires
                      .filter((requirement) => requirement !== "confirm_name")
                      .map((requirement) => (
                        <label
                          key={requirement}
                          className="flex items-start gap-2 text-ink-2"
                        >
                          <Checkbox
                            className="mt-0.5"
                            checked={Boolean(confirmed[requirement])}
                            disabled={busy}
                            onChange={(event) =>
                              setConfirmed((current) => ({
                                ...current,
                                [requirement]: event.target.checked,
                              }))
                            }
                          />
                          <span>
                            {requirement === "purge_feedback"
                              ? `同时删除 ${formatNumber(
                                  preview.feedback_count ?? 0,
                                )} 条验收反馈`
                              : (REQUIREMENT_LABELS[requirement] ?? requirement)}
                          </span>
                        </label>
                      ))}
                    {requires.includes("confirm_name") ? (
                      <div className="space-y-1.5">
                        <label
                          htmlFor="workbench-cleanup-confirm-name"
                          className="block text-ink-2"
                        >
                          输入{target?.kind === "group" ? "目录" : "任务"}名称「
                          {confirmTarget}」以确认删除
                        </label>
                        <Input
                          id="workbench-cleanup-confirm-name"
                          value={confirmName}
                          onChange={(event) => setConfirmName(event.target.value)}
                          placeholder={String(confirmTarget)}
                          autoComplete="off"
                          disabled={busy}
                        />
                        {confirmName && !confirmNameMatches ? (
                          <p className="text-danger">名称不一致，不能继续。</p>
                        ) : null}
                      </div>
                    ) : null}
                  </div>
                ) : null}

                {taskPreview && taskPreview.runs.length ? (
                  <details className="rounded-control border border-line px-3 py-2 text-xs text-ink-2">
                    <summary className="cursor-pointer select-none font-medium text-ink">
                      查看 {formatNumber(taskPreview.runs.length)} 个运行的影响
                    </summary>
                    <ul className="mt-2 space-y-1.5">
                      {taskPreview.runs.map((run) => (
                        <li
                          key={run.task_id}
                          className="flex flex-wrap items-center justify-between gap-2 border-t border-line/60 pt-1.5 first:border-0 first:pt-0"
                        >
                          <span className="min-w-0 truncate">
                            {run.node_name ? (
                              <span className="mr-2 text-ink-3">{run.node_name}</span>
                            ) : null}
                            <span className="font-mono text-[11px]">{run.task_id}</span>
                            <span className="ml-2">
                              {taskStatusLabel(run.state, run.outcome)}
                            </span>
                            {run.current_delivery ? (
                              <span className="ml-2 text-success">当前交付</span>
                            ) : null}
                            {run.details_cleared_at ? (
                              <span className="ml-2 text-ink-3">过程数据已清理</span>
                            ) : null}
                            {run.results_cleared_at ? (
                              <span className="ml-2 text-ink-3">结果已清理</span>
                            ) : null}
                          </span>
                          <span className="text-ink-3">
                            {formatBytes(run.bytes)} · {formatNumber(run.files)} 文件
                          </span>
                        </li>
                      ))}
                    </ul>
                  </details>
                ) : null}

                {error ? (
                  <ErrorNotice title="清理失败" message={error} compact />
                ) : null}
              </>
            ) : null}
          </div>

          <footer className="sticky bottom-0 z-10 flex flex-wrap items-center justify-end gap-2 border-t border-line bg-surface-muted px-4 py-3 sm:px-5">
            <Button
              id="workbench-cleanup-cancel"
              type="button"
              onClick={() => onOpenChange(false)}
              disabled={busy}
            >
              取消
            </Button>
            <Button
              type="button"
              variant={selected?.level === "details" ? "secondary" : "danger"}
              onClick={() => void confirm()}
              disabled={!canConfirm}
            >
              {busy
                ? "处理中…"
                : selected
                  ? LEVEL_META[selected.level].cta
                  : "确认清理"}
            </Button>
          </footer>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
