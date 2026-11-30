import * as Dialog from "@radix-ui/react-dialog";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Trash2, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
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
  type WorkbenchCleanupComponent,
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
  | { kind: "run"; taskId: string; name: string }
  | { kind: "runs"; taskIds: string[]; name: string }
  | { kind: "tasks"; nodeIds: string[]; name: string };

export interface WorkbenchCleanupOutcome {
  level?: WorkbenchCleanupLevel | "custom";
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
type CleanupMode =
  | "process"
  | "space"
  | "delete-run"
  | "delete-task"
  | "results"
  | "remove-task"
  | "detach"
  | "rule-files"
  | "builds"
  | "custom";

const CATEGORY_LABELS: Record<string, string> = {
  process: "过程数据",
  results: "采集结果",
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
  accept_summary_loss: "我已知晓删除运行摘要后，计数和停止原因只能从运行记录核对",
  accept_rule_loss: "我已知晓规则文件删除后不能恢复，相关运行可能无法按原规则复跑",
  accept_build_loss:
    "我已知晓构建工作区删除后，截图、session 和 validation.db 不能恢复",
};

const SPACE_LABELS: Record<string, string> = {
  large: "空间大头",
  medium: "中等",
  small: "较小",
  key: "关键但小",
  deliverable: "可交付",
  keep: "建议保留",
  none: "不占空间",
  total: "全部数据",
  unknown: "未知",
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

function componentSize(component: WorkbenchCleanupComponent): string {
  return component.bytes > 0
    ? `${formatBytes(component.bytes)} · ${formatNumber(component.files)} 个文件`
    : "没有可清理数据";
}

function componentBadge(component: WorkbenchCleanupComponent): string {
  return SPACE_LABELS[component.space_class] ?? "";
}

export function WorkbenchCleanupDialog({
  open,
  target,
  onOpenChange,
  onCompleted,
  onExcludeBlocked,
}: WorkbenchCleanupDialogProps) {
  const key = targetKey(target);
  const [mode, setMode] = useState<CleanupMode>("process");
  const [selected, setSelected] = useState<Set<string>>(new Set());
  const [customOpen, setCustomOpen] = useState(false);
  const [disposition, setDisposition] = useState<CleanupDisposition>("trash");
  const [confirmed, setConfirmed] = useState<Record<string, boolean>>({});
  const [confirmName, setConfirmName] = useState("");
  const [confirmPhrase, setConfirmPhrase] = useState("");
  const [riskConfirmOpen, setRiskConfirmOpen] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [requestId, setRequestId] = useState(() =>
    target ? makeRequestId(target) : "",
  );

  /* eslint-disable react-hooks/set-state-in-effect */
  useEffect(() => {
    if (!open || !target) return;
    setMode("process");
    setSelected(new Set());
    setCustomOpen(false);
    setDisposition("trash");
    setConfirmed({});
    setConfirmName("");
    setConfirmPhrase("");
    setRiskConfirmOpen(false);
    setError("");
    setRequestId(makeRequestId(target));
  }, [open, key, target]);
  /* eslint-enable react-hooks/set-state-in-effect */

  const previewQuery = useQuery<
    | WorkbenchDefinitionCleanupPreview
    | WorkbenchGroupCleanupPreview
    | WorkbenchRunCleanupPreview
    | WorkbenchBatchCleanupPreview
  >({
    queryKey: ["cleanup-preview", target?.kind ?? "", key],
    queryFn: ({ signal }) => {
      if (!target) throw new Error("cleanup target is missing");
      if (target.kind === "run") return getTaskCleanup(target.taskId, signal);
      if (target.kind === "runs") return getBatchRunCleanupPreview(target.taskIds);
      if (target.kind === "tasks") return getBatchTaskCleanupPreview(target.nodeIds);
      return getWorkbenchNodeCleanup(target.nodeId, signal);
    },
    enabled: open && Boolean(target),
    retry: false,
  });
  const preview = previewQuery.data ?? null;
  const taskPreview = isDefinitionPreview(preview) ? preview : null;
  const groupPreview =
    target?.kind === "group" && isGroupPreview(taskPreview) ? taskPreview : null;
  const components = preview?.components ?? [];
  const levels = preview?.levels ?? [];
  const processComponents = components.filter((item) => item.parent === "process");
  const resultComponents = components.filter((item) => item.parent === "results");
  const summaryComponents = components.filter((item) => item.parent === "summary");
  const linkComponents = components.filter((item) => item.parent === "links");
  const ruleComponents = components.filter((item) => item.parent === "rule");
  const buildComponents = components.filter((item) => item.parent === "build");

  const processIds = processComponents.map((item) => item.id);
  const resultIds = resultComponents.map((item) => item.id);
  const other = components.find((item) => item.id === "other");
  const runRecord = components.find((item) => item.id === "run_record");
  const taskConfig = components.find((item) => item.id === "task_config");

  const levelForMode = (nextMode: CleanupMode): WorkbenchCleanupLevel | null => {
    if (nextMode === "process") return "details";
    if (nextMode === "delete-run") {
      if (target?.kind === "tasks") return null;
      return target?.kind === "run" || target?.kind === "runs"
        ? "delete_run"
        : "delete_runs";
    }
    if (nextMode === "delete-task") return "delete_task";
    if (nextMode === "results") return "results_only";
    if (nextMode === "remove-task") return "remove_task";
    return null;
  };

  const componentsForMode = (nextMode: CleanupMode): string[] => {
    if (nextMode === "space") {
      return [...processIds, ...resultIds, ...(other ? ["other"] : [])];
    }
    if (nextMode === "detach") return ["feedback", "batch_links"];
    if (nextMode === "rule-files") return ["rule_files"];
    if (nextMode === "builds") return ["build_workspace"];
    if (nextMode === "custom") return [...selected];
    return [];
  };

  const activeLevel = levelForMode(mode);
  const activeComponents = componentsForMode(mode);
  const selectedLevel = activeLevel
    ? (levels.find((item) => item.level === activeLevel) ?? null)
    : null;
  const recordComponent =
    mode === "delete-task" || mode === "remove-task"
      ? (taskConfig ?? runRecord)
      : mode === "delete-run"
        ? runRecord
        : null;
  const recordRequirements = recordComponent
    ? ((disposition === "trash"
        ? recordComponent.requires_trash
        : recordComponent.requires_purge) ??
      recordComponent.requires ??
      [])
    : [];
  const selectedComponents = components.filter((item) =>
    activeComponents.includes(item.id),
  );
  const primaryBlockers = Array.from(
    new Set([
      ...(preview?.blockers ?? []),
      ...(activeLevel
        ? (selectedLevel?.blockers ?? recordComponent?.blockers ?? [])
        : selectedComponents.flatMap((item) => item.blockers ?? [])),
    ]),
  );

  const requirements = (() => {
    const values = new Set<string>();
    if (selectedLevel) {
      const base =
        disposition === "trash"
          ? selectedLevel.requires_trash
          : selectedLevel.requires_purge;
      for (const item of base ?? selectedLevel.requires ?? []) values.add(item);
    } else if (recordComponent) {
      for (const item of recordRequirements) values.add(item);
    } else {
      for (const component of selectedComponents) {
        for (const item of component.requires ?? []) values.add(item);
      }
    }
    return [...values];
  })();

  const confirmTarget =
    taskPreview?.name ??
    (target?.kind === "run" ? target.taskId : (target?.name ?? ""));
  const requiresConfirmName = requirements.includes("confirm_name");
  const confirmNameMatches =
    !requiresConfirmName ||
    (confirmName.trim() !== "" && confirmName.trim() === String(confirmTarget).trim());
  const requiresConfirmPhrase = requirements.includes("confirm_phrase");
  const confirmPhraseMatches =
    !requiresConfirmPhrase || confirmPhrase.trim() === "彻底删除";
  const requirementsMet = requirements.every((requirement) => {
    if (requirement === "confirm_name") return confirmNameMatches;
    if (requirement === "confirm_phrase") return confirmPhraseMatches;
    return Boolean(confirmed[requirement]);
  });
  const hasSelection = activeLevel
    ? Boolean(selectedLevel || recordComponent)
    : activeComponents.length > 0;
  const canConfirm =
    hasSelection &&
    Boolean(
      activeLevel ? (selectedLevel?.available ?? recordComponent?.available) : true,
    ) &&
    !busy &&
    primaryBlockers.length === 0 &&
    requirementsMet;
  const categoryLabels = Object.entries(preview?.bytes_by_category ?? {}).filter(
    ([category, value]) => category in CATEGORY_LABELS && Number(value) > 0,
  );
  const batchPreview = preview as WorkbenchBatchCleanupPreview | null;
  const blockedBatchIds =
    target?.kind === "runs"
      ? (batchPreview?.runs ?? [])
          .filter((run) => run.state !== "FINISHED" && run.state !== "CANCELLED")
          .map((run) => run.task_id)
      : target?.kind === "tasks"
        ? (batchPreview?.nodes ?? [])
            .filter((node) => node.blockers.length > 0)
            .map((node) => node.node_id)
        : [];

  function resetConfirmations() {
    setConfirmed({});
    setConfirmName("");
    setConfirmPhrase("");
  }

  function chooseMode(next: CleanupMode) {
    setMode(next);
    setCustomOpen(next === "custom");
    setDisposition("trash");
    resetConfirmations();
    if (next === "custom" && selected.size === 0) {
      setSelected(
        new Set(
          processComponents.filter((item) => item.available).map((item) => item.id),
        ),
      );
    }
  }

  function toggleComponent(id: string) {
    setMode("custom");
    setCustomOpen(true);
    setSelected((current) => {
      const next = new Set(current);
      if (next.has(id)) next.delete(id);
      else next.add(id);
      return next;
    });
    resetConfirmations();
  }

  function toggleGroup(ids: string[]) {
    if (!ids.length) return;
    const allSelected = ids.every((id) => selected.has(id));
    setMode("custom");
    setCustomOpen(true);
    setSelected((current) => {
      const next = new Set(current);
      for (const id of ids) {
        if (allSelected) next.delete(id);
        else next.add(id);
      }
      return next;
    });
    resetConfirmations();
  }

  const selectedSize = activeLevel
    ? selectedLevel
      ? disposition === "trash"
        ? (selectedLevel.process_bytes ?? selectedLevel.frees_bytes ?? 0)
        : (selectedLevel.frees_bytes ?? 0)
      : (recordComponent?.bytes ?? 0)
    : selectedComponents.reduce((total, item) => total + item.bytes, 0);
  const selectedFiles = activeLevel
    ? disposition === "trash"
      ? (selectedLevel?.process_files ??
        selectedLevel?.frees_files ??
        recordComponent?.files ??
        0)
      : (selectedLevel?.frees_files ?? recordComponent?.files ?? 0)
    : selectedComponents.reduce((total, item) => total + item.files, 0);

  const ctaLabel = (() => {
    if (mode === "process") return "清理过程数据";
    if (mode === "space") return "清理过程和采集结果";
    if (mode === "results") return "清理采集结果";
    if (mode === "detach") return "解除关联";
    if (mode === "rule-files") return "清理规则文件";
    if (mode === "builds") return "清理构建工作区";
    if (mode === "custom") return "清理所选数据";
    if (mode === "remove-task") {
      return disposition === "trash" ? "移出任务树并移入回收站" : "彻底删除任务配置";
    }
    return disposition === "trash" ? "移入回收站" : "彻底删除";
  })();

  const requiresRiskConfirmation =
    mode === "delete-run" ||
    mode === "delete-task" ||
    (mode === "remove-task" && disposition === "purge") ||
    (mode === "custom" &&
      ["run_record", "task_config", "rule_files"].some((id) => selected.has(id)));
  const riskTrash =
    (mode === "delete-run" || mode === "delete-task" || mode === "remove-task") &&
    disposition === "trash";
  const riskTargetName =
    taskPreview?.name ??
    (target?.kind === "run" ? target.taskId : (target?.name ?? ""));
  const riskTargetLabel =
    target?.kind === "runs"
      ? `${formatNumber(target.taskIds.length)} 个运行`
      : target?.kind === "tasks"
        ? `${formatNumber(target.nodeIds.length)} 个任务`
        : riskTargetName;
  const riskTitle =
    mode === "delete-run"
      ? "再确认一次：删除运行记录？"
      : mode === "delete-task"
        ? "再确认一次：删除任务及全部数据？"
        : mode === "remove-task"
          ? "再确认一次：彻底删除任务配置？"
          : "再确认一次：删除所选记录？";
  const riskDescription = riskTrash
    ? "记录会移入回收站，7 天内可以在「回收站」还原；过程数据仍会立即释放。"
    : "这是不可逆操作，确认后会立即删除，不能还原，也不会进入回收站。";
  const riskImpact =
    mode === "delete-run"
      ? "将删除这次运行的全部数据、结果文件和关联引用；分组交付指针会解除。"
      : mode === "delete-task"
        ? "将删除任务配置、节点、全部运行、结果和过程数据；共享规则、站点指针和分组本身保留。"
        : mode === "remove-task"
          ? "将删除任务配置和节点；运行记录和结果保留。"
          : "将删除所选组件；未选中的项目保留。";
  const riskConfirmLabel =
    mode === "custom" ? "确认删除" : riskTrash ? "确认移入回收站" : "确认彻底删除";

  function confirm() {
    if (!target || !preview) return;
    if (requiresRiskConfirmation) {
      setRiskConfirmOpen(true);
      return;
    }
    void performCleanup();
  }

  async function performCleanup() {
    if (!target || !preview || busy) return;
    setRiskConfirmOpen(false);
    setBusy(true);
    setError("");
    const body: WorkbenchCleanupActionRequest = {
      request_id: requestId || makeRequestId(target),
      preset: mode,
      ...(activeLevel ? { level: activeLevel } : { components: activeComponents }),
      ...(mode === "delete-run" || mode === "delete-task" || mode === "remove-task"
        ? { disposition }
        : {}),
    };
    for (const requirement of requirements) {
      if (requirement === "confirm_name") body.confirm_name = confirmName.trim();
      else if (requirement === "confirm_phrase")
        body.confirm_phrase = confirmPhrase.trim();
      else if (requirement === "purge_feedback") body.purge_feedback = true;
      else if (requirement === "detach_batch") body.detach_batch = true;
      else if (requirement === "accept_trash") body.accept_trash = true;
      else (body as unknown as Record<string, unknown>)[requirement] = true;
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
      const deleted =
        mode === "delete-run" || mode === "delete-task" || mode === "remove-task";
      const trash = deleted && disposition === "trash";
      const name =
        taskPreview?.name ?? (target.kind === "run" ? target.taskId : target.name);
      const isBatch = target.kind === "runs" || target.kind === "tasks";
      const batchCount =
        target.kind === "runs"
          ? target.taskIds.length
          : target.kind === "tasks"
            ? target.nodeIds.length
            : 0;
      const subject =
        target.kind === "runs"
          ? `${batchCount} 个运行`
          : target.kind === "tasks"
            ? `${batchCount} 个任务`
            : `「${name}」`;
      const trashBytes = result.trash_bytes ?? selectedLevel?.trash_bytes ?? 0;
      const message =
        mode === "process"
          ? `已清理${isBatch ? subject : `「${name}」`}的过程数据，释放 ${formatBytes(result.bytes)}；采集结果、运行摘要和运行记录保留。`
          : mode === "space"
            ? `已清理${isBatch ? subject : `「${name}」`}的过程数据和采集结果，释放 ${formatBytes(result.bytes)}；运行摘要和运行记录保留。`
            : mode === "results"
              ? `已清理${isBatch ? subject : `「${name}」`}的采集结果，释放 ${formatBytes(result.bytes)}；过程数据、运行摘要和运行记录保留。`
              : mode === "detach"
                ? `已解除${isBatch ? subject : `「${name}」`}的关联；运行和结果保留。`
                : mode === "remove-task"
                  ? trash
                    ? `已把${isBatch ? subject : `任务「${name}」`}移出任务树并移入回收站，可在「回收站」中找回；运行记录和结果保留。`
                    : `已彻底删除${isBatch ? subject : `任务「${name}」`}的配置和节点；运行记录保留。`
                  : mode === "delete-task"
                    ? trash
                      ? `已把${isBatch ? subject : `「${name}」`}移入回收站，可在「回收站」中找回；立即释放 ${formatBytes(result.bytes)}，结果和摘要 ${formatBytes(trashBytes)} 保留在回收站。`
                      : `已彻底删除${isBatch ? subject : `「${name}」`}及其全部数据。`
                    : mode === "delete-run"
                      ? trash
                        ? `已把${isBatch ? subject : `「${name}」`}移入回收站，可在「回收站」中找回。`
                        : `已彻底删除${isBatch ? subject : `「${name}」`}。`
                      : `已清理${isBatch ? subject : `「${name}」`}的所选项目，释放 ${formatBytes(result.bytes)}；未选中的项目保留。`;
      const partial = (result.results ?? []).filter(
        (item) => item.status !== "DONE",
      ).length;
      const finalMessage = result.duplicate
        ? `${message} 这次请求已经完成过。`
        : partial
          ? `${message} ${partial} 项未完成，请检查逐项结果。`
          : message;
      onCompleted(finalMessage, {
        level: activeLevel ?? "custom",
        disposition: deleted ? disposition : undefined,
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

  const primaryModes: Array<{
    id: CleanupMode;
    title: string;
    hint: string;
    badge: string;
    size: number;
    disabled: boolean;
  }> = [];
  const processSize = processComponents.reduce((total, item) => total + item.bytes, 0);
  const resultSize = resultComponents.reduce((total, item) => total + item.bytes, 0);
  const otherSize = other?.bytes ?? 0;
  const totalSize = preview?.bytes ?? 0;
  primaryModes.push({
    id: "process",
    title: "清理过程数据",
    hint: "保留采集结果和运行记录",
    badge: "推荐",
    size: processSize,
    disabled: !processComponents.some((item) => item.available),
  });
  primaryModes.push({
    id: "space",
    title: "释放空间，保留记录",
    hint: "过程和结果都清，保留记录",
    badge: "常用",
    size: processSize + resultSize + otherSize,
    disabled:
      !processComponents.some((item) => item.available) ||
      !resultComponents.some((item) => item.available),
  });
  if (target?.kind !== "tasks") {
    primaryModes.push({
      id: "delete-run",
      title:
        target?.kind === "run"
          ? "删除运行记录"
          : target?.kind === "runs"
            ? "删除运行记录"
            : "删除运行记录",
      hint:
        target?.kind === "run"
          ? "这次运行的全部数据"
          : target?.kind === "runs"
            ? "选中的运行及其全部数据"
            : "全部运行及其全部数据",
      badge: "高风险",
      size: totalSize,
      disabled: !runRecord?.available,
    });
  }
  if (target?.kind === "node" || target?.kind === "group" || target?.kind === "tasks") {
    primaryModes.push({
      id: "delete-task",
      title: "删除任务及全部数据",
      hint:
        target.kind === "group"
          ? "目录下全部任务、运行和关联数据"
          : target.kind === "tasks"
            ? "选中的任务、运行和关联数据"
            : "任务、全部运行和关联数据",
      badge: "高风险",
      size: totalSize,
      disabled: !taskConfig?.available,
    });
  }

  return (
    <Dialog.Root
      open={open}
      onOpenChange={(next) => {
        if (riskConfirmOpen || busy) return;
        onOpenChange(next);
      }}
    >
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
                    <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1">
                      {categoryLabels.map(([keyName, value]) => (
                        <li key={keyName}>
                          {CATEGORY_LABELS[keyName]} {formatBytes(Number(value))}
                        </li>
                      ))}
                    </ul>
                  ) : null}
                  <p className="mt-1">占空间最多：浏览器缓存、构建工作区、导出文件。</p>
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
                <section className="space-y-2">
                  <div className="flex flex-wrap items-baseline justify-between gap-2">
                    <h3 className="text-xs font-medium text-ink">清理方式</h3>
                    <p className="text-[11px] text-ink-3">
                      选一个常用方式；需要时再自定义
                    </p>
                  </div>
                  <div className="grid gap-2" role="radiogroup" aria-label="清理方式">
                    {primaryModes.map((item) => (
                      <label
                        key={item.id}
                        htmlFor={`cleanup-mode-${item.id}`}
                        className={cn(
                          "flex cursor-pointer gap-3 rounded-control border px-3 py-3 transition-colors",
                          item.disabled
                            ? "cursor-not-allowed border-line bg-surface-muted opacity-60"
                            : "border-line hover:border-line-strong hover:bg-surface-muted",
                          mode === item.id && !item.disabled
                            ? "border-accent bg-accent-soft/40 ring-1 ring-accent/20"
                            : "",
                        )}
                      >
                        <input
                          id={`cleanup-mode-${item.id}`}
                          type="radio"
                          name="workbench-cleanup-mode"
                          aria-label={item.title}
                          className="mt-1 h-4 w-4 accent-accent"
                          checked={mode === item.id}
                          disabled={item.disabled || busy}
                          onChange={() => chooseMode(item.id)}
                        />
                        <span className="min-w-0 flex-1">
                          <span className="flex flex-wrap items-center justify-between gap-2">
                            <span className="text-sm font-medium text-ink">
                              {item.title}
                            </span>
                            <span className="text-[11px] text-ink-3">
                              {item.size > 0
                                ? `约释放 ${formatBytes(item.size)}`
                                : "不释放空间"}
                            </span>
                          </span>
                          <span className="mt-1 block text-xs leading-5 text-ink-2">
                            {item.hint}
                          </span>
                        </span>
                      </label>
                    ))}
                  </div>

                  {mode === "delete-run" ||
                  mode === "delete-task" ||
                  mode === "remove-task" ? (
                    <div className="rounded-control border border-line bg-surface-muted px-3 py-2.5">
                      <p className="mb-2 text-[11px] font-medium text-ink">处理方式</p>
                      <div
                        className="grid gap-2"
                        role="radiogroup"
                        aria-label="处理方式"
                      >
                        <label className="flex cursor-pointer items-start gap-2 text-xs leading-5 text-ink-2">
                          <input
                            type="radio"
                            name="workbench-cleanup-disposition"
                            aria-label="移入回收站"
                            className="mt-0.5 h-3.5 w-3.5 accent-accent"
                            checked={disposition === "trash"}
                            disabled={busy}
                            onChange={() => {
                              setDisposition("trash");
                              resetConfirmations();
                            }}
                          />
                          <span>
                            <span className="font-medium text-ink">移入回收站</span>
                            <span className="mt-0.5 block text-[11px] text-ink-3">
                              {mode === "remove-task"
                                ? "任务配置移入回收站，运行和结果保留。"
                                : "立即释放过程数据；结果和摘要移入回收站，可在「回收站」还原。"}
                            </span>
                          </span>
                        </label>
                        <label className="flex cursor-pointer items-start gap-2 text-xs leading-5 text-ink-2">
                          <input
                            type="radio"
                            name="workbench-cleanup-disposition"
                            aria-label="彻底删除"
                            className="mt-0.5 h-3.5 w-3.5 accent-accent"
                            checked={disposition === "purge"}
                            disabled={busy}
                            onChange={() => {
                              setDisposition("purge");
                              resetConfirmations();
                            }}
                          />
                          <span>
                            <span className="font-medium text-ink">彻底删除</span>
                            <span className="mt-0.5 block text-[11px] text-ink-3">
                              {mode === "remove-task"
                                ? "不进入回收站，任务配置和树节点立即消失；运行和结果保留。"
                                : "立即释放全部占用，不进入回收站，不可还原。"}
                            </span>
                          </span>
                        </label>
                      </div>
                    </div>
                  ) : null}

                  <details className="rounded-control border border-line px-3 py-2 text-xs text-ink-2">
                    <summary className="cursor-pointer select-none text-[11px] text-ink-3">
                      更多清理方式
                    </summary>
                    <div className="mt-2 flex flex-wrap gap-2">
                      {[
                        {
                          id: "results" as CleanupMode,
                          title: "只清采集结果",
                          disabled: !resultComponents.some((item) => item.available),
                        },
                        {
                          id: "remove-task" as CleanupMode,
                          title: "移出任务树",
                          disabled:
                            !["node", "group"].includes(target?.kind ?? "") ||
                            !taskConfig?.available,
                        },
                        {
                          id: "detach" as CleanupMode,
                          title: "只解除关联",
                          disabled:
                            !components.some(
                              (item) => item.id === "feedback" && item.available,
                            ) &&
                            !components.some(
                              (item) => item.id === "batch_links" && item.available,
                            ),
                        },
                        {
                          id: "builds" as CleanupMode,
                          title: "只清构建工作区",
                          disabled: !buildComponents.some((item) => item.available),
                        },
                      ].map((item) => (
                        <button
                          key={item.id}
                          type="button"
                          className="rounded-control border border-line bg-surface px-2.5 py-1.5 text-[11px] text-ink-2 hover:bg-surface-muted disabled:cursor-not-allowed disabled:opacity-45"
                          disabled={item.disabled || busy}
                          onClick={() => chooseMode(item.id)}
                        >
                          {item.title}
                        </button>
                      ))}
                    </div>
                    <p className="mt-2 text-[11px] leading-5 text-ink-3">
                      规则文件不在这里删除；删除任务后到「规则与修复」停用站点规则并清理版本。
                    </p>
                  </details>

                  <button
                    type="button"
                    className="text-left text-[11px] text-accent underline underline-offset-2 hover:text-accent-hover"
                    onClick={() => {
                      const next = !customOpen;
                      setCustomOpen(next);
                      if (next) {
                        setMode("custom");
                        if (selected.size === 0) {
                          setSelected(
                            new Set(
                              processComponents
                                .filter((item) => item.available)
                                .map((item) => item.id),
                            ),
                          );
                        }
                      } else if (mode === "custom") {
                        setMode("process");
                      }
                    }}
                  >
                    {customOpen ? "收起自定义清理项" : "自定义清理项（高级）"}
                  </button>

                  {customOpen ? (
                    <div className="space-y-3 rounded-control border border-line bg-surface-muted/40 p-3">
                      <p className="text-[11px] text-ink-3">
                        勾选任意子项后会切换到自定义；运行摘要、其他文件、验收反馈和分组关联都可独立选择。
                      </p>
                      {[
                        {
                          key: "process",
                          label: "过程数据",
                          items: processComponents,
                        },
                        {
                          key: "results",
                          label: "采集结果",
                          items: resultComponents,
                        },
                        {
                          key: "summary",
                          label: "运行摘要",
                          items: summaryComponents,
                        },
                        {
                          key: "links",
                          label: "关联处理",
                          items: linkComponents,
                        },
                        ...(other
                          ? [{ key: "other", label: "其他文件", items: [other] }]
                          : []),
                        ...(ruleComponents.length
                          ? [{ key: "rule", label: "规则文件", items: ruleComponents }]
                          : []),
                        ...(buildComponents.length
                          ? [
                              {
                                key: "build",
                                label: "构建工作区",
                                items: buildComponents,
                              },
                            ]
                          : []),
                      ].map((group) => (
                        <ComponentGroup
                          key={group.key}
                          label={group.label}
                          items={group.items}
                          selected={selected}
                          busy={busy}
                          onToggle={toggleComponent}
                          onToggleGroup={toggleGroup}
                        />
                      ))}
                      <p className="text-[11px] leading-5 text-ink-3">
                        全局账本 tasks.db
                        不在这里删除；清理行后文件通常不会自动缩小，压缩是独立维护动作。
                      </p>
                    </div>
                  ) : null}
                </section>

                {primaryBlockers.length ? (
                  <div className="rounded-control border border-danger/25 bg-danger-soft px-3 py-2 text-xs leading-5 text-danger">
                    {primaryBlockers.map((blocker) => (
                      <p key={blocker}>{blocker}</p>
                    ))}
                    {onExcludeBlocked &&
                    target &&
                    (target.kind === "runs" || target.kind === "tasks") ? (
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

                {requirements.length ? (
                  <div className="space-y-2 rounded-control border border-warning/30 bg-warning-soft px-3 py-3 text-xs leading-5 text-warning">
                    <p className="font-medium">执行前确认</p>
                    {requirements.includes("detach_batch") && batchLinkText(preview) ? (
                      <p>会解除分组关联：{batchLinkText(preview)}</p>
                    ) : null}
                    {requirements
                      .filter(
                        (requirement) =>
                          requirement !== "confirm_name" &&
                          requirement !== "confirm_phrase",
                      )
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
                              ? `同时删除 ${formatNumber(preview.feedback_count ?? 0)} 条验收反馈`
                              : (REQUIREMENT_LABELS[requirement] ?? requirement)}
                          </span>
                        </label>
                      ))}
                    {requiresConfirmName ? (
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
                    {requiresConfirmPhrase ? (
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

                <div className="rounded-control border border-line bg-surface-muted px-3 py-2 text-xs leading-5 text-ink-2">
                  {hasSelection
                    ? mode === "builds"
                      ? `将清理已结束构建工作区 ${formatBytes(selectedSize)}；构建记录、规则文件和运行数据保留。`
                      : mode === "rule-files"
                        ? "将清理未被引用的规则文件；任务、运行和结果保留。"
                        : mode === "detach"
                          ? "将解除验收反馈和分组关联；运行和结果保留。"
                          : mode === "delete-run" ||
                              mode === "delete-task" ||
                              mode === "remove-task"
                            ? `预计释放 ${formatBytes(selectedSize)} · 删除记录默认移入回收站。`
                            : mode === "process"
                              ? `预计释放 ${formatBytes(selectedSize)} · 保留采集结果、运行摘要和运行记录。`
                              : mode === "space"
                                ? `预计释放 ${formatBytes(selectedSize)} · 保留运行摘要和运行记录。`
                                : `预计释放 ${formatBytes(selectedSize)} · 未选中的项目保留。`
                    : "请选择清理方式或自定义清理项。"}
                </div>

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
                mode === "delete-run" ||
                mode === "delete-task" ||
                mode === "remove-task"
                  ? "danger"
                  : "secondary"
              }
              onClick={() => void confirm()}
              disabled={!canConfirm}
            >
              {busy ? "处理中…" : ctaLabel}
            </Button>
          </footer>

          <Dialog.Root
            open={riskConfirmOpen}
            onOpenChange={(next) => {
              if (!busy) setRiskConfirmOpen(next);
            }}
          >
            <Dialog.Portal>
              <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-[60] bg-ink/45" />
              <Dialog.Content
                className="animate-dialog-in fixed left-1/2 top-1/2 z-[60] max-h-[90vh] w-[min(520px,calc(100vw-24px))] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-overlay border border-line bg-surface shadow-overlay focus:outline-none"
                tabIndex={-1}
                onOpenAutoFocus={(event) => {
                  event.preventDefault();
                  document.getElementById("workbench-cleanup-risk-cancel")?.focus();
                }}
              >
                <header className="flex items-start justify-between gap-4 border-b border-line px-4 py-4 sm:px-5">
                  <div className="flex items-start gap-3">
                    <span
                      className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-danger-soft text-danger"
                      aria-hidden="true"
                    >
                      <AlertTriangle size={17} />
                    </span>
                    <div>
                      <Dialog.Title className="text-[18px] leading-6 font-semibold tracking-[-0.01em] text-ink">
                        {riskTitle}
                      </Dialog.Title>
                      <Dialog.Description className="mt-1 text-sm leading-6 text-ink-2">
                        {riskDescription}
                      </Dialog.Description>
                    </div>
                  </div>
                  <Dialog.Close asChild>
                    <button
                      type="button"
                      className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control text-ink-3 hover:bg-surface-muted hover:text-ink"
                      aria-label="关闭二次确认"
                      disabled={busy}
                    >
                      <X size={17} />
                    </button>
                  </Dialog.Close>
                </header>

                <div className="space-y-3 px-4 py-5 text-sm leading-6 text-ink-2 sm:px-5">
                  <div className="rounded-control border border-danger/25 bg-danger-soft px-3 py-3 text-xs leading-5 text-danger">
                    <p className="font-medium text-ink">{riskTargetLabel}</p>
                    <p className="mt-1">{riskImpact}</p>
                  </div>
                  <dl className="grid grid-cols-2 gap-2 text-xs">
                    <div>
                      <dt className="text-ink-3">方式</dt>
                      <dd className="font-medium text-ink">
                        {riskTrash ? "移入回收站" : "彻底删除"}
                      </dd>
                    </div>
                    <div>
                      <dt className="text-ink-3">预计释放</dt>
                      <dd className="font-medium text-ink">
                        {formatBytes(selectedSize)} · {formatNumber(selectedFiles)}{" "}
                        个文件
                      </dd>
                    </div>
                    {riskTrash && (selectedLevel?.trash_bytes ?? 0) > 0 ? (
                      <div>
                        <dt className="text-ink-3">回收站占用</dt>
                        <dd className="font-medium text-ink">
                          {formatBytes(selectedLevel?.trash_bytes ?? 0)}
                          {selectedLevel?.trash_files
                            ? ` · ${formatNumber(selectedLevel.trash_files)} 个文件`
                            : ""}
                        </dd>
                      </div>
                    ) : null}
                    {(preview?.feedback_count ?? 0) > 0 ? (
                      <div>
                        <dt className="text-ink-3">关联验收反馈</dt>
                        <dd className="font-medium text-ink">
                          {formatNumber(preview?.feedback_count ?? 0)} 条
                        </dd>
                      </div>
                    ) : null}
                  </dl>
                  {preview && batchLinkText(preview) ? (
                    <p className="text-xs leading-5 text-ink-3">
                      批次关联：{batchLinkText(preview)}
                    </p>
                  ) : null}
                  <p
                    className={
                      riskTrash
                        ? "text-xs leading-5 text-ink-3"
                        : "text-xs leading-5 text-danger"
                    }
                  >
                    {riskTrash
                      ? "移入回收站后可在「回收站」还原，保留 7 天。"
                      : "确认后立即删除，不能还原，也不会进入回收站。"}
                  </p>
                </div>

                <footer className="flex justify-end gap-2 border-t border-line bg-surface-muted px-4 py-3 sm:px-5">
                  <Button
                    id="workbench-cleanup-risk-cancel"
                    type="button"
                    onClick={() => setRiskConfirmOpen(false)}
                    disabled={busy}
                  >
                    返回检查
                  </Button>
                  <Button
                    type="button"
                    variant="danger"
                    onClick={() => void performCleanup()}
                    disabled={busy}
                  >
                    {riskConfirmLabel}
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

function ComponentGroup({
  label,
  items,
  selected,
  busy,
  onToggle,
  onToggleGroup,
}: {
  label: string;
  items: WorkbenchCleanupComponent[];
  selected: Set<string>;
  busy: boolean;
  onToggle: (id: string) => void;
  onToggleGroup: (ids: string[]) => void;
}) {
  const ref = useRef<HTMLInputElement>(null);
  const ids = items.map((item) => item.id);
  const count = ids.filter((id) => selected.has(id)).length;
  const all = count === ids.length && ids.length > 0;
  const some = count > 0 && count < ids.length;
  useEffect(() => {
    if (ref.current) ref.current.indeterminate = some;
  }, [some]);
  if (!items.length) return null;
  return (
    <div className="space-y-1.5">
      <label className="flex cursor-pointer items-center gap-2 text-[11px] font-medium text-ink">
        <input
          ref={ref}
          type="checkbox"
          className="h-3.5 w-3.5 accent-accent"
          checked={all}
          disabled={
            busy || ids.every((id) => !items.find((item) => item.id === id)?.available)
          }
          onChange={() => onToggleGroup(ids)}
        />
        <span>{label}</span>
        <span className="font-normal text-ink-3">
          {count}/{ids.length}
        </span>
      </label>
      <div className="grid gap-1.5 pl-5">
        {items.map((item) => (
          <label
            key={item.id}
            className={cn(
              "flex cursor-pointer items-start gap-2 rounded-control border px-2 py-1.5",
              selected.has(item.id)
                ? "border-accent bg-accent-soft/40"
                : "border-line bg-surface",
              !item.available && !selected.has(item.id)
                ? "cursor-not-allowed opacity-55"
                : "",
            )}
          >
            <input
              type="checkbox"
              className="mt-0.5 h-3.5 w-3.5 accent-accent"
              checked={selected.has(item.id)}
              disabled={busy || (!item.available && !selected.has(item.id))}
              onChange={() => onToggle(item.id)}
            />
            <span className="min-w-0 flex-1">
              <span className="flex flex-wrap items-center justify-between gap-1">
                <span className="text-[11px] font-medium text-ink">{item.label}</span>
                <span className="text-[10px] text-ink-3">{componentSize(item)}</span>
              </span>
              <span className="mt-0.5 flex flex-wrap gap-1 text-[10px] text-ink-3">
                {componentBadge(item) ? <span>{componentBadge(item)}</span> : null}
                {item.blocks_continue ? <span>影响续采</span> : null}
                {item.cleared_at ? <span>已清理</span> : null}
              </span>
              {item.blockers.length ? (
                <span className="mt-0.5 block text-[10px] leading-4 text-danger">
                  {item.blockers[0]}
                </span>
              ) : null}
            </span>
          </label>
        ))}
      </div>
    </div>
  );
}
