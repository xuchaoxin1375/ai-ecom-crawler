import { useEffect, useMemo, useRef, useState, type MouseEvent } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Archive,
  Ban,
  ChevronLeft,
  ChevronRight,
  Copy,
  Download,
  Eye,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  Trash2,
} from "lucide-react";
import {
  archiveTask,
  bulkControlTasks,
  cancelTask,
  getTasks,
  pauseTask,
  restoreTask,
  resumeTask,
  startTask,
  taskExportUrl,
  type BulkTaskControlAction,
  type BulkTaskControlResult,
  type TaskPage,
  type TaskSummary,
} from "../../lib/api";
import {
  coverageLabel,
  formatNumber,
  formatTime,
  outcomeLabel,
  taskStateLabel,
  taskStateTone,
} from "../../lib/format";
import { cn } from "../../lib/cn";
import { isManualRunType, manualRunStats } from "../../lib/runCounts";
import { useDelayedFlag } from "../../lib/liveRefresh";
import { rememberListReturn, useListReturnRestore } from "../../lib/listReturn";
import { taskResultsUnavailable } from "./taskResults";
import { Badge } from "../../components/ui/Badge";
import { BulkActionBar, type BulkAction } from "../../components/ui/BulkActionBar";
import { Button } from "../../components/ui/Button";
import { Checkbox, Select } from "../../components/ui/Input";
import { SearchInput } from "../../components/ui/SearchInput";
import { DataTable, type DataTableColumn } from "../../components/ui/DataTable";
import { TableDisplayOptions } from "../../components/ui/TableDisplayOptions";
import {
  densityViewOptions,
  TableViewToggle,
} from "../../components/ui/TableViewToggle";
import {
  useTablePreferences,
  type TableSort,
} from "../../components/ui/tablePreferences";
import { EmptyState } from "../../components/ui/EmptyState";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { InlineNotice, type InlineNoticeTone } from "../../components/ui/InlineNotice";
import { MetricStrip } from "../../components/ui/MetricStrip";
import { PageHeader } from "../../components/ui/PageHeader";
import { RowActionsMenu, type RowActionItem } from "../../components/ui/DropdownMenu";
import { RowControlButton } from "../../components/ui/RowControlButton";
import { useRowSelection } from "../../components/ui/useRowSelection";
import { ConfirmActionDialog } from "../../components/ui/ConfirmActionDialog";
import {
  WorkbenchCleanupDialog,
  type WorkbenchCleanupTarget,
} from "../workbench/WorkbenchCleanupDialog";
import { taskIsActive } from "../sites/site";
import { taskPrimaryControl } from "../../lib/taskControl";
import {
  TASK_STATE_OPTIONS,
  TASK_TYPE_OPTIONS,
  summarizeTasks,
  taskNeedsAttention,
  tasksNeedLiveRefresh,
} from "./task";

const PAGE_SIZE = 30;

const BULK_ACTION_LABELS: Record<BulkTaskControlAction, string> = {
  pause: "暂停",
  resume: "继续",
  cancel: "取消",
};

const PAUSABLE_STATES = new Set(["QUEUED", "RUNNING"]);
const CANCELABLE_STATES = new Set(["DRAFT", "QUEUED", "RUNNING", "PAUSING", "PAUSED"]);

interface CancelTarget {
  ids: string[];
  title: string;
  description: string;
  consequence: string;
}

interface BulkReport {
  tone: InlineNoticeTone;
  title: string;
  summary: string;
  details: string[];
}

async function copyText(value: string): Promise<void> {
  if (navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(value);
    return;
  }
  const textarea = document.createElement("textarea");
  textarea.value = value;
  textarea.setAttribute("readonly", "");
  textarea.style.position = "fixed";
  textarea.style.opacity = "0";
  document.body.appendChild(textarea);
  textarea.select();
  const copied = document.execCommand("copy");
  textarea.remove();
  if (!copied) throw new Error("浏览器拒绝了复制操作");
}

function bulkReportFor(result: BulkTaskControlResult): BulkReport {
  const label = BULK_ACTION_LABELS[result.action];
  const tone: InlineNoticeTone =
    result.failed > 0 ? "danger" : result.skipped > 0 ? "warning" : "success";
  const details = result.items
    .filter((item) => !item.ok)
    .slice(0, 3)
    .map((item) => `${item.task_id}：${item.message ?? item.code ?? "未执行"}`);
  const extra = result.items.filter((item) => !item.ok).length - details.length;
  if (extra > 0) details.push(`另有 ${extra} 项未执行，见逐项结果。`);
  return {
    tone,
    title:
      result.failed > 0 || result.skipped > 0
        ? `批量${label}部分完成`
        : `批量${label}已完成`,
    summary: `成功 ${result.succeeded} 个，跳过 ${result.skipped} 个，失败 ${result.failed} 个。`,
    details,
  };
}

export function TasksPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const location = useLocation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const listRef = useRef<HTMLDivElement>(null);

  const state = searchParams.get("state") ?? "";
  const taskType = searchParams.get("type") ?? "";
  const siteKey = searchParams.get("site") ?? "";
  const includeArchived = searchParams.get("archived") === "1";
  const queryParam = searchParams.get("q") ?? "";
  const offset = Math.max(0, Number(searchParams.get("offset") ?? 0) || 0);
  const sortKey = searchParams.get("sort") ?? "";
  const sortOrder: "asc" | "desc" =
    searchParams.get("order") === "asc" ? "asc" : "desc";
  const tableSort: TableSort = sortKey ? { key: sortKey, direction: sortOrder } : null;

  const [queryDraft, setQueryDraft] = useState(queryParam);
  const resetWidthsRef = useRef<(() => void) | null>(null);
  const [widthsCustomized, setWidthsCustomized] = useState(false);
  const [siteDraft, setSiteDraft] = useState(siteKey);
  const [busy, setBusy] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [bulkBusy, setBulkBusy] = useState<BulkTaskControlAction | "">("");
  const [bulkReport, setBulkReport] = useState<BulkReport | null>(null);
  const [confirmCancel, setConfirmCancel] = useState<CancelTarget | null>(null);
  const [confirmBusy, setConfirmBusy] = useState(false);
  const [confirmError, setConfirmError] = useState("");
  const [cleanupTarget, setCleanupTarget] = useState<WorkbenchCleanupTarget | null>(
    null,
  );

  // URL is the source of truth; keep the editable drafts in sync on back/forward
  // and reset.
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => setQueryDraft(queryParam), [queryParam]);
  // eslint-disable-next-line react-hooks/set-state-in-effect
  useEffect(() => setSiteDraft(siteKey), [siteKey]);

  function updateParams(updates: Record<string, string>, resetOffset = true) {
    const next = new URLSearchParams(searchParams);
    for (const [key, value] of Object.entries(updates)) {
      if (value) next.set(key, value);
      else next.delete(key);
    }
    if (resetOffset) next.delete("offset");
    setSearchParams(next, { replace: true });
  }

  function commitText(key: string, value: string) {
    if ((searchParams.get(key) ?? "") !== value) updateParams({ [key]: value });
  }

  function resetFilters() {
    setSearchParams(new URLSearchParams(), { replace: true });
    setQueryDraft("");
    setSiteDraft("");
  }

  const query = useQuery({
    queryKey: [
      "tasks",
      state,
      taskType,
      siteKey,
      queryParam,
      includeArchived,
      offset,
      sortKey,
      sortOrder,
    ],
    queryFn: ({ signal }) =>
      getTasks(
        {
          state: state || undefined,
          taskType: taskType || undefined,
          siteKey: siteKey || undefined,
          q: queryParam || undefined,
          includeArchived,
          limit: PAGE_SIZE,
          offset,
          sort: sortKey || undefined,
          order: sortKey ? sortOrder : undefined,
        },
        signal,
      ),
    placeholderData: keepPreviousData,
    refetchInterval: (current) =>
      tasksNeedLiveRefresh(current.state.data?.items ?? []) ? 3000 : false,
  });

  const items = useMemo(() => query.data?.items ?? [], [query.data]);
  const liveRefresh = tasksNeedLiveRefresh(items);
  const showUpdating = useDelayedFlag(query.isFetching);
  const total = query.data?.total ?? 0;
  const summary = summarizeTasks(items, total);
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const page = Math.floor(offset / PAGE_SIZE) + 1;
  const selectionResetKey = [
    state,
    taskType,
    siteKey,
    includeArchived,
    queryParam,
    offset,
    sortKey,
    sortOrder,
  ].join("|");
  const selection = useRowSelection(items, (task) => task.task_id, selectionResetKey);

  useListReturnRestore({
    ready: Boolean(query.data),
    locationKey: location.key,
    navigationState: location.state,
    containerRef: listRef,
  });

  const hasFilters = Boolean(
    state || taskType || siteKey || queryParam || includeArchived,
  );

  async function refresh() {
    setRefreshing(true);
    try {
      await queryClient.invalidateQueries({ queryKey: ["tasks"] });
    } finally {
      setRefreshing(false);
    }
  }

  function applyTaskSummary(updated: TaskSummary) {
    queryClient.setQueriesData<TaskPage>({ queryKey: ["tasks"] }, (data) => {
      if (!data) return data;
      let changed = false;
      const nextItems = data.items.map((item) => {
        if (item.task_id !== updated.task_id) return item;
        changed = true;
        return updated;
      });
      return changed ? { ...data, items: nextItems } : data;
    });
  }

  function applyBulkControlResult(result: BulkTaskControlResult) {
    const patches = new Map(
      result.items.filter((item) => item.ok).map((item) => [item.task_id, item]),
    );
    if (patches.size === 0) return;
    queryClient.setQueriesData<TaskPage>({ queryKey: ["tasks"] }, (data) => {
      if (!data) return data;
      let changed = false;
      const nextItems = data.items.map((task) => {
        const patch = patches.get(task.task_id);
        if (!patch) return task;
        changed = true;
        return {
          ...task,
          state: patch.state ?? task.state,
          outcome: patch.outcome === undefined ? task.outcome : patch.outcome,
          archived_at:
            patch.archived_at === undefined ? task.archived_at : patch.archived_at,
          updated_at: patch.updated_at ?? task.updated_at,
        };
      });
      return changed ? { ...data, items: nextItems } : data;
    });
  }

  async function executeBulkControl(
    action: BulkTaskControlAction,
    ids: string[],
  ): Promise<BulkTaskControlResult> {
    const result = await bulkControlTasks(action, [...new Set(ids)]);
    applyBulkControlResult(result);
    const succeeded = result.items
      .filter((item) => item.ok)
      .map((item) => item.task_id);
    selection.remove(succeeded);
    setBulkReport(bulkReportFor(result));
    return result;
  }

  async function runBulkControl(action: BulkTaskControlAction, ids: string[]) {
    if (!ids.length) return;
    setBulkBusy(action);
    setError("");
    setNotice("");
    setBulkReport(null);
    try {
      await executeBulkControl(action, ids);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBulkBusy("");
    }
  }

  async function runAction(
    task: TaskSummary,
    kind: "start" | "pause" | "resume" | "archive" | "restore",
  ) {
    setBusy(`${kind}-${task.task_id}`);
    setError("");
    try {
      const updated =
        kind === "start"
          ? await startTask(task.task_id)
          : kind === "pause"
            ? await pauseTask(task.task_id)
            : kind === "resume"
              ? await resumeTask(task.task_id)
              : kind === "archive"
                ? await archiveTask(task.task_id)
                : await restoreTask(task.task_id);
      setNotice(
        kind === "start"
          ? `启动请求已受理：${task.task_id}`
          : kind === "pause"
            ? `暂停请求已受理：${task.task_id}`
            : kind === "resume"
              ? `继续请求已受理：${task.task_id}`
              : kind === "archive"
                ? `运行已归档：${task.task_id}`
                : `运行已恢复：${task.task_id}`,
      );
      if (kind === "archive" || kind === "restore") await refresh();
      else applyTaskSummary(updated);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy("");
    }
  }

  async function confirmCancelTasks() {
    if (!confirmCancel) return;
    setConfirmBusy(true);
    setConfirmError("");
    setNotice("");
    try {
      if (confirmCancel.ids.length === 1) {
        const updated = await cancelTask(confirmCancel.ids[0]);
        applyTaskSummary(updated);
        selection.remove([updated.task_id]);
        setNotice(`取消请求已受理：${updated.task_id}`);
      } else {
        await executeBulkControl("cancel", confirmCancel.ids);
      }
      setConfirmCancel(null);
    } catch (exc) {
      setConfirmError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setConfirmBusy(false);
    }
  }

  async function copyId(task: TaskSummary) {
    try {
      await copyText(task.task_id);
      setNotice(`运行编号已复制：${task.task_id}`);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    }
  }

  function download(task: TaskSummary) {
    const link = document.createElement("a");
    link.href = taskExportUrl(task.task_id, taskIsActive(task));
    link.download = "";
    document.body.appendChild(link);
    link.click();
    link.remove();
  }

  function openTask(task: TaskSummary, event?: MouseEvent<HTMLAnchorElement>) {
    if (event) {
      if (
        event.defaultPrevented ||
        event.button !== 0 ||
        event.metaKey ||
        event.ctrlKey ||
        event.shiftKey ||
        event.altKey
      )
        return;
      event.preventDefault();
    }
    navigate(`/tasks/${encodeURIComponent(task.task_id)}`, {
      state: rememberListReturn(location.key, {
        href: `${location.pathname}${location.search}`,
        label: "Agent 运行记录",
        scrollTop: window.scrollY,
        focusKey: task.task_id,
      }),
    });
  }

  function askCancel(task: TaskSummary) {
    setConfirmError("");
    setConfirmCancel({
      ids: [task.task_id],
      title: "取消这次运行？",
      description: `运行 ${task.task_id} 会停止；已经产生的部分结果保留。`,
      consequence: "取消是运行级操作，不会删除任务或已有结果；可在任务工作台再次采集。",
    });
  }

  function askBulkCancel(ids: string[]) {
    if (!ids.length) return;
    const blocked = selection.selectedCount - ids.length;
    setConfirmError("");
    setConfirmCancel({
      ids,
      title: `取消所选 ${ids.length} 个运行？`,
      description: `将取消 ${ids.length} 个可取消运行${
        blocked > 0 ? `；${blocked} 个当前状态不可取消，会保留选择` : ""
      }。`,
      consequence: "已产生的部分结果保留；取消不会删除任务或运行记录。",
    });
  }

  function taskActions(task: TaskSummary): RowActionItem[][] {
    const active = taskIsActive(task);
    const groups: RowActionItem[][] = [
      [
        {
          key: "view",
          label: "查看运行详情",
          icon: <Eye size={14} />,
          onSelect: () => openTask(task),
        },
        {
          key: "copy",
          label: "复制运行编号",
          icon: <Copy size={14} />,
          onSelect: () => void copyId(task),
        },
      ],
    ];

    const control: RowActionItem[] = [];
    if (task.state === "QUEUED" || task.state === "RUNNING") {
      control.push({
        key: "pause",
        label: "暂停运行",
        icon: <Pause size={14} />,
        onSelect: () => void runAction(task, "pause"),
      });
    }
    if (task.state === "PAUSED") {
      control.push({
        key: "resume",
        label: "继续运行",
        icon: <Play size={14} />,
        onSelect: () => void runAction(task, "resume"),
      });
    }
    if (CANCELABLE_STATES.has(task.state)) {
      control.push({
        key: "cancel",
        label: "取消运行",
        icon: <Ban size={14} />,
        danger: true,
        onSelect: () => askCancel(task),
      });
    }
    if (control.length) groups.push(control);

    groups.push([
      {
        key: "export",
        label: taskResultsUnavailable(task)
          ? "下载运行摘要"
          : active
            ? "导出部分结果"
            : "导出 ZIP",
        icon: <Download size={14} />,
        onSelect: () => download(task),
      },
      {
        key: "archive",
        label: task.archived_at ? "恢复运行" : "归档运行",
        icon: task.archived_at ? <RotateCcw size={14} /> : <Archive size={14} />,
        onSelect: () => void runAction(task, task.archived_at ? "restore" : "archive"),
        disabled: active,
        hint: active ? "运行中不能归档" : undefined,
      },
    ]);

    return groups;
  }

  const selectedTasks = selection.selectedRows;
  const pauseIds = selectedTasks
    .filter((task) => PAUSABLE_STATES.has(task.state))
    .map((task) => task.task_id);
  const resumeIds = selectedTasks
    .filter((task) => task.state === "PAUSED")
    .map((task) => task.task_id);
  const cancelIds = selectedTasks
    .filter((task) => CANCELABLE_STATES.has(task.state))
    .map((task) => task.task_id);
  const cleanupIds = selectedTasks.map((task) => task.task_id);

  const bulkActions: BulkAction[] = [
    {
      key: "pause",
      label: pauseIds.length ? `暂停（${pauseIds.length}）` : "暂停",
      icon: <Pause size={14} aria-hidden="true" />,
      disabled: pauseIds.length === 0,
      hint:
        pauseIds.length === 0
          ? "所选运行中没有可暂停项；仅排队中或运行中可暂停。"
          : undefined,
      onClick: () => void runBulkControl("pause", pauseIds),
    },
    {
      key: "resume",
      label: resumeIds.length ? `继续（${resumeIds.length}）` : "继续",
      icon: <Play size={14} aria-hidden="true" />,
      disabled: resumeIds.length === 0,
      hint: resumeIds.length === 0 ? "所选运行中没有已暂停项。" : undefined,
      onClick: () => void runBulkControl("resume", resumeIds),
    },
    {
      key: "cancel",
      label: cancelIds.length ? `取消（${cancelIds.length}）` : "取消",
      icon: <Ban size={14} aria-hidden="true" />,
      danger: true,
      disabled: cancelIds.length === 0,
      hint: cancelIds.length === 0 ? "所选运行中没有可取消项。" : undefined,
      onClick: () => askBulkCancel(cancelIds),
    },
    {
      key: "cleanup",
      label: "清理数据…",
      icon: <Trash2 size={14} aria-hidden="true" />,
      danger: true,
      disabled: cleanupIds.length === 0,
      onClick: () =>
        setCleanupTarget({
          kind: "runs",
          taskIds: cleanupIds,
          name: `所选 ${cleanupIds.length} 个运行`,
        }),
    },
  ];

  const tableSelection = {
    selection,
    selectAllLabel: "选择当前页全部运行",
    rowLabel: (task: TaskSummary) => `选择运行 ${task.task_id}`,
  };

  const columns: DataTableColumn<TaskSummary>[] = [
    {
      key: "task",
      header: "站点 / 运行",
      label: "站点 / 运行",
      sortable: true,
      sortValue: (task) => task.site_key || task.plan_id,
      width: 280,
      minWidth: 200,
      maxWidth: 480,
      cell: (task) => {
        const site = task.site_key || task.plan_id;
        return (
          <div className="flex min-w-0 items-baseline gap-2">
            <Link
              className="min-w-0 truncate font-semibold text-ink hover:text-accent hover:underline"
              to={`/tasks/${encodeURIComponent(task.task_id)}`}
              onClick={(event) => openTask(task, event)}
              data-return-focus={task.task_id}
              title={`${site} · ${task.task_id}`}
            >
              {site}
            </Link>
            <span
              className="min-w-0 shrink-0 truncate font-mono text-[11px] text-ink-3"
              title={task.task_id}
            >
              {task.task_id}
            </span>
          </div>
        );
      },
    },
    {
      key: "state",
      header: "状态",
      label: "状态",
      hideable: true,
      sortable: true,
      sortValue: (task) => task.state,
      width: 160,
      minWidth: 130,
      maxWidth: 240,
      cell: (task) => {
        const secondary = task.archived_at
          ? "已归档"
          : task.outcome
            ? outcomeLabel(task.outcome)
            : "未结束";
        const attention = taskNeedsAttention(task);
        return (
          <div className="flex min-w-0 items-center gap-1.5 whitespace-nowrap">
            <Badge tone={taskStateTone(task.state)} dot={false}>
              {taskStateLabel(task.state)}
            </Badge>
            <span
              className="min-w-0 truncate text-xs text-ink-3"
              title={`${secondary}${attention ? " · 需关注" : ""}`}
            >
              {secondary}
              {attention ? " · 需关注" : ""}
            </span>
          </div>
        );
      },
    },
    {
      key: "results",
      header: (
        <span title="有效／发现 / 失败 / 排除；通用采集为记录 / 失败 / 重复">结果</span>
      ),
      label: "结果",
      hideable: true,
      sortable: true,
      sortValue: (task) => {
        if (isManualRunType(task.task_type)) {
          return manualRunStats(task.counts).records;
        }
        return task.task_type === "discovery"
          ? (task.counts.discovered_urls ?? 0)
          : (task.counts.valid_products ?? 0);
      },
      width: 196,
      minWidth: 150,
      maxWidth: 300,
      align: "right",
      cell: (task) => {
        if (isManualRunType(task.task_type)) {
          const stats = manualRunStats(task.counts);
          const summary = `通用记录 ${formatNumber(stats.records)} 条，失败 ${formatNumber(
            stats.failed,
          )}，重复 ${formatNumber(stats.duplicates)}，冲突 ${formatNumber(
            stats.conflicts,
          )}`;
          if (taskResultsUnavailable(task)) {
            return (
              <span
                className="whitespace-nowrap text-sm text-ink-3"
                title={`清理前：${summary}`}
              >
                已清理
              </span>
            );
          }
          return (
            <span
              className="whitespace-nowrap text-sm tabular"
              title={summary}
              aria-label={summary}
            >
              <span className="font-medium text-ink">
                {formatNumber(stats.records)} 条记录
              </span>
              <span className="text-ink-3">
                {" "}
                · 失败 {formatNumber(stats.failed)} · 重复{" "}
                {formatNumber(stats.duplicates)}
              </span>
            </span>
          );
        }
        const discovery = task.task_type === "discovery";
        const label = discovery ? "发现" : "有效";
        const primary = discovery
          ? (task.counts.discovered_urls ?? 0)
          : (task.counts.valid_products ?? 0);
        const failed = task.counts.failed_products ?? 0;
        const excluded = task.counts.excluded_products ?? 0;
        if (taskResultsUnavailable(task)) {
          return (
            <span
              className="whitespace-nowrap text-sm text-ink-3"
              title={`清理前：${label} ${formatNumber(primary)}，失败 ${formatNumber(
                failed,
              )}，排除 ${formatNumber(excluded)}`}
            >
              已清理
            </span>
          );
        }
        return (
          <span
            className="whitespace-nowrap text-sm tabular"
            title={`${label} / 失败 / 排除`}
            aria-label={`${label} ${formatNumber(primary)}，失败 ${formatNumber(
              failed,
            )}，排除 ${formatNumber(excluded)}`}
          >
            <span className="font-medium text-ink">{formatNumber(primary)}</span>
            <span className="text-ink-3">
              {" "}
              / {formatNumber(failed)} / {formatNumber(excluded)}
            </span>
          </span>
        );
      },
    },
    {
      key: "coverage",
      header: "覆盖",
      label: "覆盖",
      hideable: true,
      sortable: true,
      sortValue: (task) => task.coverage?.status ?? "",
      width: 120,
      minWidth: 100,
      maxWidth: 220,
      cell: (task) => {
        if (isManualRunType(task.task_type)) {
          return (
            <span
              className="whitespace-nowrap text-xs text-ink-3"
              title="通用采集运行不计算商品覆盖"
            >
              不适用
            </span>
          );
        }
        const coverage = coverageLabel(task.coverage?.status);
        const detail =
          task.coverage?.status !== "UNKNOWN" && task.coverage
            ? `${task.coverage.covered ?? "—"} / ${task.coverage.denominator ?? "—"}`
            : null;
        return (
          <span className="whitespace-nowrap text-sm">
            {coverage}
            {detail ? (
              <span className="text-xs text-ink-3 tabular"> {detail}</span>
            ) : null}
          </span>
        );
      },
    },
    {
      key: "quality",
      header: "质量异常",
      label: "质量异常",
      hideable: true,
      sortable: true,
      sortValue: (task) => task.quality_exceptions?.length ?? 0,
      width: 100,
      minWidth: 80,
      maxWidth: 160,
      align: "right",
      cell: (task) => {
        const count = task.quality_exceptions?.length ?? 0;
        return (
          <span
            className={cn(
              "whitespace-nowrap text-sm tabular",
              count > 0 && "font-medium text-warning",
            )}
          >
            {formatNumber(count)}
          </span>
        );
      },
    },
    {
      key: "updated",
      header: "更新",
      label: "更新",
      hideable: true,
      sortable: true,
      sortValue: (task) => task.updated_at,
      width: 110,
      minWidth: 90,
      maxWidth: 150,
      align: "right",
      cell: (task) => {
        const stamp = formatTime(task.updated_at);
        return (
          <span className="whitespace-nowrap text-xs text-ink-3 tabular" title={stamp}>
            {stamp === "-" ? "-" : stamp.slice(5)}
          </span>
        );
      },
    },
    {
      key: "actions",
      label: "操作",
      header: <span className="sr-only">操作</span>,
      width: 76,
      resizable: false,
      sticky: "right",
      hideable: false,
      align: "right",
      headerClassName: "px-2",
      cellClassName: "px-2",
      skeleton: false,
      cell: (task) => {
        const control = taskPrimaryControl(task.state);
        const rowBusy = busy.includes(task.task_id);
        return (
          <div className="flex items-center justify-end gap-0.5">
            {control ? (
              <RowControlButton
                label={
                  control === "start"
                    ? `开始采集 ${task.task_id}`
                    : control === "pause"
                      ? `暂停运行 ${task.task_id}`
                      : `继续运行 ${task.task_id}`
                }
                icon={
                  control === "pause" ? (
                    <Pause size={15} aria-hidden="true" />
                  ) : (
                    <Play size={15} aria-hidden="true" />
                  )
                }
                accent={control === "start"}
                busy={rowBusy}
                onClick={() => void runAction(task, control)}
              />
            ) : null}
            <RowActionsMenu
              label={`打开运行「${task.task_id}」的操作菜单`}
              groups={taskActions(task)}
              busy={rowBusy}
            />
          </div>
        );
      },
    },
  ];

  const table = useTablePreferences({
    tableKey: "agent-runs",
    columns,
    defaultDensity: "default",
    sort: tableSort,
    onSortChange: (next) =>
      updateParams({ sort: next?.key ?? "", order: next?.direction ?? "" }),
  });

  return (
    <div
      ref={listRef}
      tabIndex={-1}
      className={cn("space-y-4", selection.selectedCount > 0 && "pb-56 lg:pb-24")}
    >
      <PageHeader
        eyebrow="采集运行"
        title="Agent 运行记录"
        description="查看每一次采集运行；结果、验收反馈和导出都属于单次运行。"
        actions={
          <Button onClick={() => void refresh()} disabled={refreshing}>
            <RefreshCw
              className={refreshing ? "animate-spin" : undefined}
              size={14}
              aria-hidden="true"
            />
            刷新
          </Button>
        }
      />

      {error ? <ErrorNotice title="操作失败" message={error} compact /> : null}

      <MetricStrip
        items={[
          {
            label: "运行",
            value: query.isPending ? "—" : formatNumber(summary.total),
            hint: "当前筛选",
          },
          {
            label: "运行中",
            value: query.isPending ? "—" : formatNumber(summary.running),
            hint: "当前页含排队",
          },
          {
            label: "需关注",
            value: query.isPending ? "—" : formatNumber(summary.attention),
            hint: "失败、部分或质量异常",
          },
          {
            label: "已归档",
            value: query.isPending ? "—" : formatNumber(summary.archived),
            hint: "当前页",
          },
        ]}
        label="运行概览"
      />

      <section aria-label="运行筛选">
        <div className="flex flex-wrap items-center gap-2">
          <SearchInput
            className="w-full sm:w-64 lg:w-80"
            value={queryDraft}
            placeholder="搜索站点、运行或任务"
            aria-label="搜索站点、运行编号或任务"
            onChange={(event) => setQueryDraft(event.target.value)}
            onBlur={() => commitText("q", queryDraft.trim())}
            onKeyDown={(event) => {
              if (event.key === "Enter") commitText("q", queryDraft.trim());
            }}
            onClear={() => {
              setQueryDraft("");
              commitText("q", "");
            }}
            clearLabel="清除搜索"
          />

          <Select
            className="w-32"
            aria-label="按状态筛选"
            value={state}
            onChange={(event) => updateParams({ state: event.target.value })}
          >
            {TASK_STATE_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </Select>

          <Select
            className="w-32"
            aria-label="按类型筛选"
            value={taskType}
            onChange={(event) => updateParams({ type: event.target.value })}
          >
            {TASK_TYPE_OPTIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </Select>

          <SearchInput
            className="w-40"
            value={siteDraft}
            placeholder="站点 ID"
            aria-label="按站点 ID 筛选"
            onChange={(event) => setSiteDraft(event.target.value)}
            onBlur={() => commitText("site", siteDraft.trim())}
            onKeyDown={(event) => {
              if (event.key === "Enter") commitText("site", siteDraft.trim());
            }}
            onClear={() => {
              setSiteDraft("");
              commitText("site", "");
            }}
            clearLabel="清除站点 ID 筛选"
          />

          <div className="flex h-9 items-center gap-2">
            <Checkbox
              id="agent-runs-include-archived"
              checked={includeArchived}
              onChange={(event) =>
                updateParams({ archived: event.target.checked ? "1" : "" })
              }
            />
            <label className="text-sm text-ink-2" htmlFor="agent-runs-include-archived">
              包含归档
            </label>
          </div>

          <Button onClick={resetFilters} disabled={!hasFilters}>
            <RotateCcw size={14} aria-hidden="true" />
            重置
          </Button>

          <div className="ml-auto flex w-full items-center justify-end gap-2 sm:w-auto">
            <TableViewToggle
              value={table.density}
              options={densityViewOptions}
              onChange={table.setDensity}
            />
            <TableDisplayOptions
              columns={columns}
              visible={table.visible}
              onToggleColumn={table.toggleColumn}
              onResetWidths={() => resetWidthsRef.current?.()}
              widthsDefault={!widthsCustomized}
            />
          </div>
        </div>
      </section>

      {bulkReport ? (
        <InlineNotice
          tone={bulkReport.tone}
          title={bulkReport.title}
          onDismiss={() => setBulkReport(null)}
        >
          <p>{bulkReport.summary}</p>
          {bulkReport.details.length ? (
            <ul className="mt-1 list-disc space-y-0.5 pl-4 text-xs">
              {bulkReport.details.map((detail, index) => (
                <li key={`${index}-${detail}`}>{detail}</li>
              ))}
            </ul>
          ) : null}
        </InlineNotice>
      ) : null}

      {notice ? (
        <InlineNotice tone="success" onDismiss={() => setNotice("")}>
          {notice}
        </InlineNotice>
      ) : null}

      {query.isError ? (
        <ErrorNotice
          title="读取 Agent 运行记录失败"
          message={
            query.error instanceof Error
              ? query.error.message
              : "无法读取 Agent 运行记录。"
          }
          onRetry={refresh}
          compact={Boolean(query.data)}
        />
      ) : null}

      <section
        aria-label="Agent 运行记录"
        className="overflow-clip rounded-panel border border-line bg-surface"
      >
        <div className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 border-b border-line px-4 py-2 text-xs text-ink-3">
          <p role="status">
            {query.isPending
              ? "正在读取 Agent 运行记录…"
              : `共 ${formatNumber(total)} 个运行，当前页 ${formatNumber(
                  items.length,
                )} 个${showUpdating ? " · 更新中…" : ""}`}
          </p>
          {liveRefresh ? <p>运行中记录每 3 秒自动刷新</p> : null}
        </div>

        <DataTable
          caption="Agent 运行记录"
          columns={table.visibleColumns}
          rows={items}
          rowKey={(task) => task.task_id}
          selection={tableSelection}
          density={table.density}
          resizeKey="agent-runs"
          sort={table.sort}
          onSort={table.toggleSort}
          onSortChange={table.setSort}
          mobileCards
          cardTitleKey="task"
          cellPaddingClassName="px-3 py-1"
          rowClassName={(task) =>
            selection.isSelected(task) ? "bg-surface-muted" : ""
          }
          onResetWidthsReady={(reset) => {
            resetWidthsRef.current = reset;
          }}
          onWidthsCustomizedChange={setWidthsCustomized}
          loading={query.isPending}
          empty={
            <EmptyState
              title={hasFilters ? "没有符合条件的运行" : "还没有 Agent 运行记录"}
              description={
                hasFilters
                  ? "换一个筛选条件，或重置后查看全部运行。"
                  : "从任务工作台开始采集后，运行会出现在这里。"
              }
              action={
                hasFilters ? (
                  <Button onClick={resetFilters}>重置筛选</Button>
                ) : (
                  <Button asChild>
                    <Link to="/workbench">去任务工作台</Link>
                  </Button>
                )
              }
            />
          }
        />

        <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line px-4 py-2">
          <p className="text-xs text-ink-3">
            {total ? `第 ${page} / ${pageCount} 页` : "没有可翻页的数据"}
          </p>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              size="sm"
              disabled={offset === 0}
              onClick={() =>
                updateParams({ offset: String(Math.max(0, offset - PAGE_SIZE)) }, false)
              }
            >
              <ChevronLeft size={13} aria-hidden="true" />
              上一页
            </Button>
            <Button
              size="sm"
              disabled={page >= pageCount}
              onClick={() =>
                updateParams({ offset: String(offset + PAGE_SIZE) }, false)
              }
            >
              下一页
              <ChevronRight size={13} aria-hidden="true" />
            </Button>
          </div>
        </div>
      </section>

      <BulkActionBar
        count={selection.selectedCount}
        noun="个运行"
        actions={bulkActions}
        onClear={selection.clear}
        busy={Boolean(bulkBusy)}
        busyAction={bulkBusy || undefined}
      />

      {cleanupTarget ? (
        <WorkbenchCleanupDialog
          key={`runs:${cleanupTarget.kind === "runs" ? cleanupTarget.taskIds.join(",") : ""}`}
          open
          target={cleanupTarget}
          onOpenChange={(open) => {
            if (!open) setCleanupTarget(null);
          }}
          onExcludeBlocked={(ids) => selection.remove(ids)}
          onCompleted={(message) => {
            setNotice(message);
            selection.clear();
            setCleanupTarget(null);
            void refresh();
          }}
        />
      ) : null}

      <ConfirmActionDialog
        open={Boolean(confirmCancel)}
        title={confirmCancel?.title ?? ""}
        description={confirmCancel?.description ?? ""}
        consequence={confirmCancel?.consequence ?? ""}
        confirmLabel={
          confirmCancel && confirmCancel.ids.length > 1
            ? `确认取消 ${confirmCancel.ids.length} 个运行`
            : "确认取消运行"
        }
        tone="danger"
        busy={confirmBusy}
        error={confirmError}
        onOpenChange={(next) => {
          if (!next && !confirmBusy) setConfirmCancel(null);
        }}
        onConfirm={() => void confirmCancelTasks()}
      />
    </div>
  );
}
