import * as Dialog from "@radix-ui/react-dialog";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Trash2, X } from "lucide-react";
import { useState } from "react";
import {
  cleanupBatchRuns,
  cleanupBatchTasks,
  cleanupTask,
  cleanupWorkbenchNode,
  getBatchRunCleanupPreview,
  getBatchTaskCleanupPreview,
  getTaskCleanup,
  getWorkbenchNodeCleanup,
  type WorkbenchBatchCleanupPreview,
  type WorkbenchCleanupActionRequest,
  type WorkbenchCleanupLevel,
  type WorkbenchCleanupLevelOption,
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
  | { kind: "run"; taskId: string; name: string }
  | { kind: "runs"; taskIds: string[]; name: string }
  | { kind: "tasks"; nodeIds: string[]; name: string };

export interface WorkbenchCleanupOutcome {
  level: WorkbenchCleanupLevel;
  disposition?: "trash" | "purge";
  deleted: boolean;
  trash: boolean;
  bytes: number;
  trashBytes: number;
  files: number;
  nodeIds?: string[];
  taskIds?: string[];
}

interface WorkbenchCleanupDialogProps {
  open: boolean;
  target: WorkbenchCleanupTarget | null;
  onOpenChange: (open: boolean) => void;
  onCompleted: (message: string, outcome: WorkbenchCleanupOutcome) => void;
  onExcludeBlocked?: (ids: string[]) => void;
}

type CleanupDisposition = "trash" | "purge";

const LEVEL_META: Record<
  WorkbenchCleanupLevel,
  { title: string; hint: string; cta: string; group: "clean" | "delete" }
> = {
  details: {
    title: "清理过程数据",
    hint: "保留任务、采集结果和运行摘要；删除日志、工作项、请求记录和浏览器缓存。",
    cta: "清理过程数据",
    group: "clean",
  },
  results: {
    title: "清理采集结果",
    hint: "保留任务、运行记录和运行摘要；删除商品 CSV、明细、导出文件和过程数据。",
    cta: "清理采集结果",
    group: "clean",
  },
  remove_task: {
    title: "移出任务树（保留运行）",
    hint: "任务从目录树移除；历史运行、采集结果和验收反馈保留。",
    cta: "移出任务树",
    group: "delete",
  },
  delete_task: {
    title: "删除任务及全部数据",
    hint: "任务、全部运行、采集结果和过程数据一起移除；默认进入回收站。",
    cta: "删除任务和全部数据",
    group: "delete",
  },
  delete_run: {
    title: "删除运行记录",
    hint: "这次运行的记录、结果和过程数据一起移除；默认进入回收站。",
    cta: "删除运行记录",
    group: "delete",
  },
};

const CATEGORY_LABELS: Record<string, string> = {
  process: "过程数据（日志、请求、浏览器缓存）",
  results: "采集结果（CSV、明细、导出）",
  summary: "运行摘要",
  other: "其他文件",
};

const REQUIREMENT_LABELS: Record<string, string> = {
  accept_no_continue: "我知晓清理后不能续采",
  accept_delivery_impact: "我接受分组导出缺少该站点结果",
  accept_feedback_impact: "我接受验收反馈中的样本可能无法预览",
  detach_batch: "同时解除分组关联",
  purge_feedback: "同时删除关联验收反馈",
  accept_unrecoverable: "我已知晓不可恢复",
  accept_trash: "我已知晓这些记录会移入回收站",
};

function targetKey(target: WorkbenchCleanupTarget | null): string {
  if (!target) return "";
  if (target.kind === "run") return `run:${target.taskId}`;
  if (target.kind === "runs") return `runs:${target.taskIds.join(",")}`;
  if (target.kind === "tasks") return `tasks:${target.nodeIds.join(",")}`;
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
  preview:
    | WorkbenchDefinitionCleanupPreview
    | WorkbenchBatchCleanupPreview
    | WorkbenchRunCleanupPreview,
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
  preview:
    | WorkbenchDefinitionCleanupPreview
    | WorkbenchBatchCleanupPreview
    | WorkbenchRunCleanupPreview
    | null,
): preview is
  | WorkbenchDefinitionCleanupPreview
  | WorkbenchGroupCleanupPreview
  | WorkbenchBatchCleanupPreview {
  return Boolean(preview && "runs" in preview);
}

function isGroupPreview(
  preview: WorkbenchDefinitionCleanupPreview | WorkbenchBatchCleanupPreview | null,
): preview is WorkbenchGroupCleanupPreview {
  return Boolean(preview && "node_ids" in preview && "task_count" in preview);
}

export function WorkbenchCleanupDialog({
  open,
  target,
  onOpenChange,
  onCompleted,
  onExcludeBlocked,
}: WorkbenchCleanupDialogProps) {
  const [level, setLevel] = useState<WorkbenchCleanupLevel | null>(null);
  const [disposition, setDisposition] = useState<CleanupDisposition>("trash");
  const [confirmed, setConfirmed] = useState<Record<string, boolean>>({});
  const [confirmName, setConfirmName] = useState("");
  const [confirmPhrase, setConfirmPhrase] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [requestId] = useState(() => (target ? makeRequestId(target) : ""));

  function chooseLevel(next: WorkbenchCleanupLevel) {
    setLevel(next);
    setConfirmed({});
    setConfirmName("");
    setConfirmPhrase("");
    if (LEVEL_META[next].group === "delete") {
      setDisposition("trash");
    }
  }

  function chooseDisposition(next: CleanupDisposition) {
    setDisposition(next);
    setConfirmed({});
    setConfirmName("");
    setConfirmPhrase("");
  }

  const previewQuery = useQuery<
    | WorkbenchDefinitionCleanupPreview
    | WorkbenchGroupCleanupPreview
    | WorkbenchRunCleanupPreview
    | WorkbenchBatchCleanupPreview
  >({
    queryKey: ["cleanup-preview", target?.kind ?? "", targetKey(target)],
    queryFn: ({ signal }) => {
      if (!target) throw new Error("cleanup target is missing");
      if (target.kind === "run") return getTaskCleanup(target.taskId, signal);
      if (target.kind === "runs") {
        return getBatchRunCleanupPreview(target.taskIds);
      }
      if (target.kind === "tasks") {
        return getBatchTaskCleanupPreview(target.nodeIds);
      }
      return getWorkbenchNodeCleanup(target.nodeId, signal);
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
  const selectedGroup = selected ? LEVEL_META[selected.level].group : "clean";
  const isDeleteLevel = selectedGroup === "delete";
  const blockers = selected?.blockers ?? preview?.blockers ?? [];
  const batchRuns = preview && "runs" in preview ? preview.runs : [];
  const batchNodes = preview && "nodes" in preview ? preview.nodes : [];
  const blockedBatchIds =
    target?.kind === "runs"
      ? batchRuns
          .filter((run) => run.state !== "FINISHED" && run.state !== "CANCELLED")
          .map((run) => run.task_id)
      : target?.kind === "tasks"
        ? batchNodes
            .filter((node) => node.blockers.length > 0)
            .map((node) => node.node_id)
        : [];
  const requires = isDeleteLevel
    ? ((disposition === "trash"
        ? selected?.requires_trash
        : selected?.requires_purge) ??
      selected?.requires ??
      [])
    : (selected?.requires ?? []);
  const confirmTarget =
    taskPreview?.name ??
    (target?.kind === "run" ? target.taskId : (target?.name ?? ""));
  const requiresConfirmName = requires.includes("confirm_name");
  const confirmNameMatches =
    !requiresConfirmName ||
    (confirmName.trim() !== "" && confirmName.trim() === String(confirmTarget).trim());
  const requiresConfirmPhrase = requires.includes("confirm_phrase");
  const confirmPhraseMatches =
    !requiresConfirmPhrase || confirmPhrase.trim() === "彻底删除";
  const requirementsMet = requires.every((requirement) => {
    if (requirement === "confirm_name") return confirmNameMatches;
    if (requirement === "confirm_phrase") return confirmPhraseMatches;
    return Boolean(confirmed[requirement]);
  });
  const canConfirm =
    Boolean(selected?.available) && !busy && blockers.length === 0 && requirementsMet;
  const categoryLabels = Object.entries(preview?.bytes_by_category ?? {}).filter(
    ([key, value]) => key in CATEGORY_LABELS && Number(value) > 0,
  );
  const cleanLevels = levels.filter((item) => LEVEL_META[item.level].group === "clean");
  const deleteLevels = levels.filter(
    (item) => LEVEL_META[item.level].group === "delete",
  );

  function renderLevelOption(option: WorkbenchCleanupLevelOption) {
    const meta = LEVEL_META[option.level];
    const deleteLevel = meta.group === "delete";
    const trashSelected = deleteLevel && disposition === "trash";
    const sizeLabel = !deleteLevel
      ? option.frees_bytes > 0
        ? `约释放 ${formatBytes(option.frees_bytes)}`
        : "不释放空间"
      : trashSelected
        ? option.process_bytes
          ? `立即释放 ${formatBytes(option.process_bytes)}`
          : "不释放空间"
        : option.frees_bytes > 0
          ? `彻底删除 ${formatBytes(option.frees_bytes)}`
          : "不释放空间";
    return (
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
            <span className="text-sm font-medium text-ink">{meta.title}</span>
            <span className="text-[11px] text-ink-3">{sizeLabel}</span>
          </span>
          <span className="mt-1 block text-xs leading-5 text-ink-2">{meta.hint}</span>
          {deleteLevel ? (
            <span className="mt-1 block text-[11px] leading-5 text-ink-3">
              {trashSelected
                ? option.level === "remove_task"
                  ? "只移入任务配置；运行、结果和反馈保留。"
                  : `结果和摘要 ${
                      option.trash_bytes ? formatBytes(option.trash_bytes) : "已清理"
                    } 进入回收站，可在系统设置还原。`
                : "不进入回收站，立即释放全部占用，不可还原。"}
            </span>
          ) : null}
          {!option.available && option.blockers.length ? (
            <span className="mt-1 block text-[11px] leading-5 text-danger">
              {option.blockers[0]}
            </span>
          ) : null}
        </span>
      </label>
    );
  }

  async function confirm() {
    if (!target || !preview || !selected) return;
    setBusy(true);
    setError("");
    const body: WorkbenchCleanupActionRequest = {
      level: selected.level,
      request_id: requestId || makeRequestId(target),
      ...(isDeleteLevel ? { disposition } : {}),
    };
    for (const requirement of requires) {
      if (requirement === "confirm_name") {
        body.confirm_name = confirmName.trim();
      } else if (requirement === "confirm_phrase") {
        body.confirm_phrase = confirmPhrase.trim();
      } else if (requirement === "purge_feedback") {
        body.purge_feedback = true;
      } else if (requirement === "detach_batch") {
        body.detach_batch = true;
      } else if (requirement === "accept_trash") {
        body.accept_trash = true;
      } else {
        (body as unknown as Record<string, unknown>)[requirement] = true;
      }
    }
    try {
      const result =
        target.kind === "runs"
          ? await cleanupBatchRuns(target.taskIds, body)
          : target.kind === "tasks"
            ? await cleanupBatchTasks(target.nodeIds, body)
            : target.kind === "run"
              ? await cleanupTask(target.taskId, body)
              : await cleanupWorkbenchNode(target.nodeId, body);
      const deleted = isDeleteLevel;
      const trash = isDeleteLevel && disposition === "trash";
      const name =
        taskPreview?.name ?? (target.kind === "run" ? target.taskId : target.name);
      const isBatch = target.kind === "runs" || target.kind === "tasks";
      const batchCount =
        target.kind === "runs"
          ? target.taskIds.length
          : target.kind === "tasks"
            ? target.nodeIds.length
            : 0;
      const groupTaskCount = groupPreview?.task_count ?? taskPreview?.runs.length ?? 0;
      const subject =
        target.kind === "runs"
          ? `${batchCount} 个运行`
          : target.kind === "tasks"
            ? `${batchCount} 个任务`
            : `「${name}」`;
      const trashBytes = result.trash_bytes ?? selected.trash_bytes ?? 0;
      const message =
        selected.level === "details"
          ? target.kind === "group"
            ? `已清理目录「${name}」下 ${groupTaskCount} 个任务的过程数据，释放 ${formatBytes(result.bytes)}；采集结果和运行摘要保留。`
            : `已清理${isBatch ? subject : `「${name}」`}的过程数据，释放 ${formatBytes(result.bytes)}；采集结果和运行摘要保留。`
          : selected.level === "results"
            ? target.kind === "group"
              ? `已清理目录「${name}」下 ${groupTaskCount} 个任务的采集结果，释放 ${formatBytes(result.bytes)}；运行记录和运行摘要保留。`
              : `已清理${isBatch ? subject : `「${name}」`}的采集结果，释放 ${formatBytes(result.bytes)}；运行记录和运行摘要保留。`
            : trash
              ? selected.level === "remove_task"
                ? `已把${isBatch ? subject : `任务「${name}」`}移出任务树并移入回收站；运行记录和结果保留。`
                : target.kind === "group"
                  ? `已把目录「${name}」下的 ${groupTaskCount} 个任务移入回收站；立即释放 ${formatBytes(result.bytes)}，结果和摘要 ${formatBytes(trashBytes)} 保留在回收站。`
                  : `已把${isBatch ? subject : `「${name}」`}移入回收站；立即释放 ${formatBytes(result.bytes)}，结果和摘要 ${formatBytes(trashBytes)} 保留在回收站。`
              : selected.level === "remove_task"
                ? `已彻底删除${isBatch ? subject : `任务「${name}」`}的配置和节点；运行记录保留。`
                : target.kind === "group"
                  ? `已彻底删除目录「${name}」下的 ${groupTaskCount} 个任务及其全部数据。`
                  : `已彻底删除${isBatch ? subject : `「${name}」`}及其全部数据。`;
      const partial = (result.results ?? []).filter(
        (item) => item.status !== "DONE",
      ).length;
      const finalMessage = result.duplicate
        ? `${message} 这次请求已经完成过。`
        : partial
          ? `${message} ${partial} 项未完成，请检查逐项结果。`
          : message;
      onCompleted(finalMessage, {
        level: selected.level,
        disposition: isDeleteLevel ? disposition : undefined,
        deleted,
        trash,
        bytes: result.bytes,
        trashBytes,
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
      ? "清理范围包含目录和嵌套目录下的全部任务；目录本身保留。清理数据立即生效，删除记录默认移入回收站。"
      : "清理数据会立即删除文件；删除记录默认移入回收站，也可以彻底删除。";
  const ctaLabel = selected
    ? LEVEL_META[selected.level].group === "clean"
      ? LEVEL_META[selected.level].cta
      : disposition === "trash"
        ? selected.level === "remove_task"
          ? "移出任务树并移入回收站"
          : "移入回收站"
        : "彻底删除"
    : "确认清理";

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

          <div className="space-y-4 px-4 pb-24 pt-5 sm:px-6">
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
                <>
                  <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
                    <span>总占用 {formatBytes(preview.bytes)}</span>
                    <span>{formatNumber(preview.files)} 个文件</span>
                    <span>
                      关联验收反馈 {formatNumber(preview.feedback_count ?? 0)}
                    </span>
                  </div>
                  {categoryLabels.length ? (
                    <ul className="mt-2 space-y-0.5">
                      {categoryLabels.map(([key, value]) => (
                        <li key={key}>
                          {CATEGORY_LABELS[key]} {formatBytes(Number(value))}
                        </li>
                      ))}
                    </ul>
                  ) : null}
                </>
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
                    <div role="radiogroup" aria-label="清理方式" className="grid gap-4">
                      {cleanLevels.length ? (
                        <div className="space-y-2">
                          <p className="text-xs font-medium text-ink">
                            清理数据（保留记录）
                          </p>
                          <div className="grid gap-2">
                            {cleanLevels.map(renderLevelOption)}
                          </div>
                        </div>
                      ) : null}
                      {deleteLevels.length ? (
                        <div className="space-y-2">
                          <div className="flex flex-wrap items-baseline justify-between gap-2">
                            <p className="text-xs font-medium text-ink">删除记录</p>
                            <p className="text-[11px] text-ink-3">
                              删除记录默认移入回收站
                            </p>
                          </div>
                          <div className="grid gap-2">
                            {deleteLevels.map(renderLevelOption)}
                          </div>
                          {isDeleteLevel ? (
                            <div className="rounded-control border border-line bg-surface-muted px-3 py-2.5">
                              <p className="mb-2 text-[11px] font-medium text-ink">
                                处理方式
                              </p>
                              <div
                                role="radiogroup"
                                aria-label="处理方式"
                                className="grid gap-2"
                              >
                                <label className="flex cursor-pointer items-start gap-2 text-xs leading-5 text-ink-2">
                                  <input
                                    type="radio"
                                    className="mt-0.5 h-3.5 w-3.5 accent-accent"
                                    name="workbench-cleanup-disposition"
                                    value="trash"
                                    aria-label="移入回收站"
                                    checked={disposition === "trash"}
                                    disabled={busy}
                                    onChange={() => chooseDisposition("trash")}
                                  />
                                  <span>
                                    <span className="font-medium text-ink">
                                      移入回收站
                                    </span>
                                    <span className="mt-0.5 block text-[11px] text-ink-3">
                                      立即释放过程数据，结果和摘要保留，可在系统设置还原。
                                    </span>
                                  </span>
                                </label>
                                <label className="flex cursor-pointer items-start gap-2 text-xs leading-5 text-ink-2">
                                  <input
                                    type="radio"
                                    className="mt-0.5 h-3.5 w-3.5 accent-accent"
                                    name="workbench-cleanup-disposition"
                                    value="purge"
                                    aria-label="彻底删除"
                                    checked={disposition === "purge"}
                                    disabled={busy}
                                    onChange={() => chooseDisposition("purge")}
                                  />
                                  <span>
                                    <span className="font-medium text-ink">
                                      彻底删除
                                    </span>
                                    <span className="mt-0.5 block text-[11px] text-ink-3">
                                      立即释放全部占用，不进入回收站，不可还原。
                                    </span>
                                  </span>
                                </label>
                              </div>
                            </div>
                          ) : null}
                        </div>
                      ) : null}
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
                    {onExcludeBlocked && blockedBatchIds.length ? (
                      <Button
                        type="button"
                        size="sm"
                        variant="secondary"
                        className="mt-2 h-7 px-2 text-[11px]"
                        onClick={() => {
                          onExcludeBlocked(blockedBatchIds);
                          onOpenChange(false);
                        }}
                      >
                        排除阻断项（{blockedBatchIds.length}）
                      </Button>
                    ) : null}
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
                    {requires.includes("confirm_phrase") ? (
                      <div className="space-y-1.5">
                        <label
                          htmlFor="workbench-cleanup-confirm-phrase"
                          className="block text-ink-2"
                        >
                          输入「彻底删除」以确认批量删除
                        </label>
                        <Input
                          id="workbench-cleanup-confirm-phrase"
                          value={confirmPhrase}
                          onChange={(event) => setConfirmPhrase(event.target.value)}
                          placeholder="彻底删除"
                          autoComplete="off"
                          disabled={busy}
                        />
                        {confirmPhrase && !confirmPhraseMatches ? (
                          <p className="text-danger">请完整输入「彻底删除」。</p>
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
              variant={
                selected && LEVEL_META[selected.level].group === "clean"
                  ? "secondary"
                  : "danger"
              }
              onClick={() => void confirm()}
              disabled={!canConfirm}
            >
              {busy ? "处理中…" : ctaLabel}
            </Button>
          </footer>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
