import { Download, MoreHorizontal, Pause, Play, RotateCcw, X } from "lucide-react";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import type { DataTableColumn } from "../../components/ui/DataTable";
import { RowActionsMenu, type RowActionItem } from "../../components/ui/DropdownMenu";
import { InfoHint } from "../../components/ui/InfoHint";
import {
  taskExportUrl,
  type WorkbenchNode,
  type WorkbenchRecentItem,
} from "../../lib/api";
import { cn } from "../../lib/cn";
import { formatNumber, formatTime, taskStatusTone } from "../../lib/format";
import { isManualRunType, manualRunStats } from "../../lib/runCounts";
import { formatRate } from "../tasks/analysis/analysis";
import { taskResultsUnavailable } from "../tasks/taskResults";
import {
  compactTime,
  definitionTag,
  elapsedLabel,
  LIVE_RUN_STATES,
  progressFor,
  recentProxyLabel,
  recentStatusHint,
  recentStatusLabel,
} from "./workbenchPageModel";
import { TREE_TONE_BG } from "./workbenchTreeStatus";

interface WorkbenchRecentColumnsOptions {
  allVisibleSelected: boolean;
  someVisibleSelected: boolean;
  toggleAllVisibleSelection: () => void;
  selectedTaskIds: Set<string>;
  toggleRunSelection: (taskId: string) => void;
  recentRowBusy: (item: WorkbenchRecentItem) => boolean;
  recentMenuGroups: (item: WorkbenchRecentItem) => RowActionItem[][];
  readOnly: boolean;
  controlTask: (
    task: { task_id: string },
    action: "pause" | "resume" | "cancel",
  ) => Promise<void>;
  controlPending: (taskId: string) => boolean;
  openRunConfig: (taskId: string) => void;
  nodes: WorkbenchNode[];
  runNode: (node: WorkbenchNode) => void;
}

export function createWorkbenchRecentColumns({
  allVisibleSelected,
  someVisibleSelected,
  toggleAllVisibleSelection,
  selectedTaskIds,
  toggleRunSelection,
  recentRowBusy,
  recentMenuGroups,
  readOnly,
  controlTask,
  controlPending,
  openRunConfig,
  nodes,
  runNode,
}: WorkbenchRecentColumnsOptions): {
  standardRecentColumns: DataTableColumn<WorkbenchRecentItem>[];
  fieldRecentColumns: DataTableColumn<WorkbenchRecentItem>[];
} {
  const standardRecentColumns: DataTableColumn<WorkbenchRecentItem>[] = [
    {
      key: "select",
      label: "选择",
      header: (
        <input
          type="checkbox"
          className="h-3.5 w-3.5 cursor-pointer accent-accent"
          checked={allVisibleSelected}
          aria-label="选择全部最近运行"
          onChange={toggleAllVisibleSelection}
          ref={(element) => {
            if (element) element.indeterminate = someVisibleSelected;
          }}
        />
      ),
      width: 48,
      resizable: false,
      sticky: "left",
      hideable: false,
      skeleton: false,
      headerClassName: "px-3",
      cellClassName: "px-3",
      cell: (item) => (
        <input
          type="checkbox"
          className="h-3.5 w-3.5 cursor-pointer accent-accent"
          checked={selectedTaskIds.has(item.task_id)}
          aria-label={`选择运行 ${item.task_id}`}
          onChange={() => toggleRunSelection(item.task_id)}
        />
      ),
    },
    {
      key: "status",
      header: "状态",
      label: "状态",
      width: 118,
      minWidth: 96,
      maxWidth: 220,
      hideable: true,
      sortable: true,
      sortValue: (item) => recentStatusLabel(item),
      cell: (item) => {
        if (controlPending(item.task_id)) {
          return (
            <div className="flex items-center gap-1">
              <Badge tone="info">提交中…</Badge>
            </div>
          );
        }
        const statusLabel = recentStatusLabel(item);
        const statusHint = recentStatusHint(item);
        return (
          <div className="flex items-center gap-1">
            <Badge tone={taskStatusTone(item.state, item.outcome)}>{statusLabel}</Badge>
            {statusHint ? (
              <InfoHint
                content={statusHint}
                label={`查看运行 ${item.task_id} 的${statusLabel}说明`}
              />
            ) : null}
          </div>
        );
      },
    },
    {
      key: "task",
      header: "任务 / 站点",
      compactHeader: "任务",
      label: "任务",
      width: 300,
      minWidth: 180,
      maxWidth: 720,
      hideable: false,
      sortable: true,
      sortValue: (item) =>
        (item.definition_name || item.site_key || item.task_id).toLocaleLowerCase(),
      cell: (item, { compact }) => {
        const title = item.definition_name || item.site_key || item.task_id;
        const location = item.path || (item.node_id ? "根目录" : "未加入任务树");
        return (
          <div className="min-w-0" title={`${title} · ${location} · ${item.task_id}`}>
            <div className="flex min-w-0 items-center gap-1.5">
              <span className="truncate font-semibold text-ink">{title}</span>
              <span className="shrink-0 rounded border border-line bg-surface-muted px-1 text-[10px] leading-4 text-ink-3">
                {definitionTag(item)}
              </span>
            </div>
            {compact ? null : (
              <p className="mt-0.5 truncate text-xs text-ink-3">
                {location} · {item.task_id}
              </p>
            )}
          </div>
        );
      },
    },
    {
      key: "proxy",
      header: "代理",
      compactHeader: "代理",
      label: "代理",
      width: 148,
      minWidth: 104,
      maxWidth: 260,
      hideable: true,
      sortable: true,
      sortValue: (item) => recentProxyLabel(item).toLocaleLowerCase(),
      cell: (item) => {
        const label = recentProxyLabel(item);
        const configured = Boolean(item.definition?.proxy);
        const title = configured
          ? `任务代理 ${label}`
          : item.definition
            ? "未配置代理，使用直连"
            : "运行未加入任务树，无法确定任务代理";
        return (
          <span
            className={cn(
              "block truncate text-xs",
              label === "直连" || label === "—" ? "text-ink-3" : "text-ink-2",
            )}
            title={title}
          >
            {label}
          </span>
        );
      },
    },
    {
      key: "progress",
      header: "进度",
      label: "进度",
      width: 150,
      minWidth: 120,
      maxWidth: 280,
      hideable: true,
      sortable: true,
      sortValue: (item) =>
        isManualRunType(item.task_type)
          ? manualRunStats(item.counts).records
          : progressFor(item).percent,
      cell: (item, { compact }) => {
        if (isManualRunType(item.task_type)) {
          if (taskResultsUnavailable(item)) {
            return (
              <span className="text-xs text-ink-3" title="采集结果已清理">
                已清理
              </span>
            );
          }
          const stats = manualRunStats(item.counts);
          const label = `已扫描 ${formatNumber(stats.pages)} 页，${formatNumber(stats.records)} 条记录`;
          if (compact) {
            return (
              <span
                className="text-xs tabular whitespace-nowrap text-ink-2"
                title={label}
              >
                {formatNumber(stats.records)} 条 · {formatNumber(stats.pages)} 页
              </span>
            );
          }
          return (
            <div title={label}>
              <p className="text-sm font-medium tabular text-ink">
                {formatNumber(stats.records)} 条记录
              </p>
              <p className="mt-1 text-xs tabular text-ink-3">
                已扫描 {formatNumber(stats.pages)} 页
              </p>
            </div>
          );
        }
        const progress = progressFor(item);
        const processed = formatNumber(progress.processed);
        const total = progress.total ? formatNumber(progress.total) : "—";
        // The bar carries the run's status colour so paused, failed and
        // finished runs read differently at a glance; the status badge
        // remains the text/icon source per the design system rules.
        const barTone = TREE_TONE_BG[taskStatusTone(item.state, item.outcome)];
        if (compact) {
          return (
            <div
              className="flex items-center gap-2"
              title={`进度 ${progress.percent}% · ${processed} / ${total}`}
            >
              <span className="h-1.5 min-w-0 flex-1 overflow-hidden rounded-full bg-surface-sunken">
                <span
                  className={cn("block h-full rounded-full", barTone)}
                  style={{ width: `${progress.percent}%` }}
                />
              </span>
              <span className="w-9 shrink-0 text-right text-xs tabular text-ink-3">
                {progress.percent}%
              </span>
            </div>
          );
        }
        return (
          <div>
            <div className="flex items-center gap-2">
              <span className="h-1.5 min-w-0 flex-1 overflow-hidden rounded-full bg-surface-sunken">
                <span
                  className={cn("block h-full rounded-full", barTone)}
                  style={{ width: `${progress.percent}%` }}
                />
              </span>
              <span className="w-9 shrink-0 text-right text-xs tabular text-ink-3">
                {progress.percent}%
              </span>
            </div>
            <p className="mt-1 text-xs tabular text-ink-3">
              {processed} / {total}
            </p>
          </div>
        );
      },
    },
    {
      key: "results",
      header: "结果",
      compactHeader: "结果",
      label: "结果",
      width: 124,
      minWidth: 96,
      maxWidth: 220,
      align: "right",
      hideable: true,
      sortable: true,
      sortValue: (item) =>
        isManualRunType(item.task_type)
          ? manualRunStats(item.counts).records
          : Number(item.counts?.valid_products || 0),
      cell: (item, { compact }) => {
        if (isManualRunType(item.task_type)) {
          if (taskResultsUnavailable(item)) {
            return (
              <span className="text-sm text-ink-3" title="采集结果已清理">
                已清理
              </span>
            );
          }
          const stats = manualRunStats(item.counts);
          const label = `通用记录 ${formatNumber(stats.records)} 条、失败 ${formatNumber(
            stats.failed,
          )}、重复 ${formatNumber(stats.duplicates)}、冲突 ${formatNumber(
            stats.conflicts,
          )}`;
          if (compact) {
            return (
              <span
                className="text-xs tabular whitespace-nowrap"
                title={label}
                aria-label={label}
              >
                <span className="font-medium text-ink">
                  {formatNumber(stats.records)}
                </span>
                <span className="text-ink-3"> 条记录</span>
              </span>
            );
          }
          return (
            <div title={label} aria-label={label}>
              <p className="text-sm font-medium tabular text-ink">
                {formatNumber(stats.records)}{" "}
                <span className="text-xs font-normal text-ink-3">条记录</span>
              </p>
              <p className="text-xs text-ink-3">
                重复 {formatNumber(stats.duplicates)} · 冲突{" "}
                {formatNumber(stats.conflicts)}
                {stats.failed > 0 ? ` · 失败 ${formatNumber(stats.failed)}` : ""}
              </p>
            </div>
          );
        }
        const valid = Number(item.counts?.valid_products || 0);
        const failed = Number(item.counts?.failed_products || 0);
        const label = `有效 ${formatNumber(valid)}、失败 ${formatNumber(failed)}`;
        if (compact) {
          return (
            <span
              className="text-xs tabular whitespace-nowrap"
              title={label}
              aria-label={label}
            >
              <span className="font-medium text-ink">{formatNumber(valid)}</span>
              <span className="text-ink-3"> / {formatNumber(failed)}</span>
            </span>
          );
        }
        return (
          <div title={label} aria-label={label}>
            <p className="text-sm font-medium tabular text-ink">
              {formatNumber(valid)}
            </p>
            <p className="text-xs text-ink-3">失败 {formatNumber(failed)}</p>
          </div>
        );
      },
    },
    {
      key: "requests",
      header: "请求",
      label: "请求",
      width: 96,
      minWidth: 76,
      maxWidth: 160,
      align: "right",
      hideable: true,
      sortable: true,
      sortValue: (item) => (item.requests?.available ? Number(item.requests.total) : 0),
      cell: (item, { compact }) => {
        const stats = item.requests;
        const total = stats?.available ? Number(stats.total) : null;
        const live = LIVE_RUN_STATES.has(item.state);
        const rate = live ? stats?.recent_per_minute : null;
        const title =
          total === null
            ? "旧运行没有请求记录"
            : `总请求 ${formatNumber(total)}${rate != null ? ` · 最近 ${formatRate(rate)} 请求/分钟` : ""}`;
        if (total === null) {
          return (
            <span className="text-xs text-ink-3" title={title}>
              —
            </span>
          );
        }
        if (compact) {
          return (
            <span
              className="text-xs tabular whitespace-nowrap text-ink-2"
              title={title}
            >
              {formatNumber(total)}
              {rate != null ? (
                <span className="text-ink-3"> · {formatRate(rate)}/分</span>
              ) : null}
            </span>
          );
        }
        return (
          <div title={title}>
            <p className="text-sm font-medium tabular text-ink">
              {formatNumber(total)}
            </p>
            <p className="text-xs tabular text-ink-3">
              {rate != null ? `${formatRate(rate)}/分` : "请求"}
            </p>
          </div>
        );
      },
    },
    {
      key: "started",
      header: "启动",
      label: "启动",
      width: 100,
      minWidth: 84,
      maxWidth: 180,
      hideable: true,
      sortable: true,
      sortValue: (item) => item.started_at || item.created_at,
      cell: (item, { compact }) => {
        const live =
          item.state === "RUNNING" ||
          item.state === "PAUSING" ||
          item.state === "CANCELLING";
        const startedAt = item.started_at || item.created_at;
        const started = compactTime(startedAt);
        const full = formatTime(startedAt);
        if (compact) {
          return (
            <span className="text-xs tabular whitespace-nowrap text-ink-2" title={full}>
              {started}
            </span>
          );
        }
        return (
          <div className="text-xs text-ink-3" title={full}>
            <p className="tabular text-ink-2">{started}</p>
            <p className="tabular">
              {elapsedLabel(
                startedAt,
                live ? null : item.finished_at || item.updated_at,
              )}
            </p>
          </div>
        );
      },
    },
    {
      key: "actions",
      label: "操作",
      header: <span className="sr-only">操作</span>,
      width: 104,
      resizable: false,
      sticky: "right",
      hideable: false,
      align: "right",
      headerClassName: "px-2",
      cellClassName: "px-2",
      skeleton: false,
      cell: (item) => {
        const busy = recentRowBusy(item);
        const rowMenuGroups = recentMenuGroups(item);
        return (
          <div className="flex items-center justify-end gap-0.5">
            {item.state === "RUNNING" ? (
              <Button
                size="sm"
                variant="ghost"
                className="h-7 w-7 px-0"
                aria-label={`暂停 ${item.task_id}`}
                title="暂停"
                disabled={readOnly || busy}
                onClick={() => void controlTask(item, "pause")}
              >
                <Pause size={14} aria-hidden="true" />
              </Button>
            ) : item.state === "PAUSED" ? (
              <Button
                size="sm"
                variant="ghost"
                className="h-7 w-7 px-0"
                aria-label={`继续 ${item.task_id}`}
                title="继续"
                disabled={readOnly || busy}
                onClick={() => void controlTask(item, "resume")}
              >
                <Play size={14} aria-hidden="true" />
              </Button>
            ) : item.state === "QUEUED" ? (
              <Button
                size="sm"
                variant="ghost"
                className="h-7 w-7 px-0"
                aria-label={`取消 ${item.task_id}`}
                title="取消运行"
                disabled={readOnly || busy}
                onClick={() => void controlTask(item, "cancel")}
              >
                <X size={14} aria-hidden="true" />
              </Button>
            ) : item.can_continue ? (
              <Button
                size="sm"
                variant="ghost"
                disabled={readOnly || busy}
                aria-label={`续采此运行 ${item.task_id}`}
                onClick={() => openRunConfig(item.task_id)}
              >
                <Play size={14} aria-hidden="true" />
                续采
              </Button>
            ) : item.outcome === "FAILED" && item.node_id ? (
              <Button
                size="sm"
                variant="ghost"
                className="h-7 w-7 px-0"
                aria-label={`再次采集 ${item.task_id}`}
                title="按任务新建一次运行"
                disabled={readOnly || busy}
                onClick={() => {
                  const node = nodes.find(
                    (candidate) => candidate.node_id === item.node_id,
                  );
                  if (node) void runNode(node);
                }}
              >
                <RotateCcw size={14} aria-hidden="true" />
              </Button>
            ) : (
              <a
                className="inline-flex h-7 w-7 items-center justify-center rounded-control text-ink-2 hover:bg-surface-muted"
                href={taskExportUrl(item.task_id)}
                aria-label={`导出 ${item.task_id}`}
                title="导出当前运行结果"
              >
                <Download size={14} aria-hidden="true" />
              </a>
            )}
            <RowActionsMenu
              label={`更多 ${item.task_id} 操作`}
              groups={rowMenuGroups}
              busy={busy}
              trigger={
                <button
                  type="button"
                  className="flex h-7 w-7 items-center justify-center rounded-control text-ink-3 transition-colors hover:bg-surface-muted hover:text-ink data-[state=open]:bg-surface-muted data-[state=open]:text-ink disabled:pointer-events-none disabled:opacity-40"
                  aria-label={`更多 ${item.task_id} 操作`}
                  title="更多操作"
                >
                  <MoreHorizontal size={15} aria-hidden="true" />
                </button>
              }
            />
          </div>
        );
      },
    },
  ];

  function recentColumn(key: string): DataTableColumn<WorkbenchRecentItem> {
    const column = standardRecentColumns.find((item) => item.key === key);
    if (!column) throw new Error(`unknown recent column: ${key}`);
    return column;
  }

  const fieldTaskColumn: DataTableColumn<WorkbenchRecentItem> = {
    key: "task",
    header: "任务",
    label: "任务",
    width: 220,
    minWidth: 140,
    maxWidth: 420,
    hideable: false,
    sortable: true,
    sortValue: (item) =>
      (item.definition_name || item.site_key || item.task_id).toLocaleLowerCase(),
    cell: (item) => {
      const title = item.definition_name || item.site_key || item.task_id;
      return (
        <span
          className="block truncate font-semibold text-ink"
          title={`${title} · ${item.task_id}`}
        >
          {title}
        </span>
      );
    },
  };
  const fieldModeColumn: DataTableColumn<WorkbenchRecentItem> = {
    key: "mode",
    header: "模式",
    label: "模式",
    width: 88,
    minWidth: 70,
    maxWidth: 140,
    hideable: true,
    sortable: true,
    sortValue: (item) => definitionTag(item),
    cell: (item) => (
      <span className="whitespace-nowrap text-xs text-ink-3">
        {definitionTag(item)}
      </span>
    ),
  };
  const fieldLocationColumn: DataTableColumn<WorkbenchRecentItem> = {
    key: "location",
    header: "目录",
    label: "目录",
    width: 160,
    minWidth: 100,
    maxWidth: 280,
    hideable: true,
    sortable: true,
    sortValue: (item) =>
      (item.path || (item.node_id ? "根目录" : "未加入任务树")).toLocaleLowerCase(),
    cell: (item) => {
      const location = item.path || (item.node_id ? "根目录" : "未加入任务树");
      return (
        <span className="block truncate text-xs text-ink-3" title={location}>
          {location}
        </span>
      );
    },
  };
  const fieldProxyColumn: DataTableColumn<WorkbenchRecentItem> = {
    key: "proxy",
    header: "代理",
    label: "代理",
    width: 148,
    minWidth: 104,
    maxWidth: 260,
    hideable: true,
    sortable: true,
    sortValue: (item) => recentProxyLabel(item).toLocaleLowerCase(),
    cell: (item) => {
      const label = recentProxyLabel(item);
      return (
        <span
          className={cn(
            "block truncate text-xs",
            label === "直连" || label === "—" ? "text-ink-3" : "text-ink-2",
          )}
          title={label}
        >
          {label}
        </span>
      );
    },
  };
  const fieldRunColumn: DataTableColumn<WorkbenchRecentItem> = {
    key: "run",
    header: "运行",
    label: "运行",
    width: 150,
    minWidth: 110,
    maxWidth: 240,
    hideable: true,
    sortable: true,
    sortValue: (item) => item.task_id,
    cell: (item) => (
      <span
        className="block truncate font-mono text-[11px] text-ink-3"
        title={item.task_id}
      >
        {item.task_id}
      </span>
    ),
  };
  const fieldProcessedColumn: DataTableColumn<WorkbenchRecentItem> = {
    key: "processed",
    header: "已处理",
    label: "已处理",
    width: 84,
    minWidth: 68,
    maxWidth: 160,
    align: "right",
    hideable: true,
    sortable: true,
    sortValue: (item) =>
      isManualRunType(item.task_type)
        ? manualRunStats(item.counts).records
        : progressFor(item).processed,
    cell: (item) => {
      if (isManualRunType(item.task_type)) {
        const records = manualRunStats(item.counts).records;
        return (
          <span
            className="text-sm tabular text-ink"
            title={`通用记录 ${formatNumber(records)} 条`}
          >
            {formatNumber(records)} 条
          </span>
        );
      }
      return (
        <span className="text-sm tabular text-ink">
          {formatNumber(progressFor(item).processed)}
        </span>
      );
    },
  };
  const fieldCandidatesColumn: DataTableColumn<WorkbenchRecentItem> = {
    key: "candidates",
    header: "候选",
    label: "候选",
    width: 84,
    minWidth: 68,
    maxWidth: 160,
    align: "right",
    hideable: true,
    sortable: true,
    sortValue: (item) =>
      isManualRunType(item.task_type)
        ? manualRunStats(item.counts).pages
        : progressFor(item).total,
    cell: (item) => {
      if (isManualRunType(item.task_type)) {
        const pages = manualRunStats(item.counts).pages;
        return (
          <span
            className="text-sm tabular text-ink-2"
            title={`已扫描 ${formatNumber(pages)} 页`}
          >
            {formatNumber(pages)} 页
          </span>
        );
      }
      const total = progressFor(item).total;
      return (
        <span className="text-sm tabular text-ink-2">
          {total ? formatNumber(total) : "—"}
        </span>
      );
    },
  };
  const fieldValidColumn: DataTableColumn<WorkbenchRecentItem> = {
    key: "valid",
    header: "有效",
    label: "有效",
    width: 76,
    minWidth: 60,
    maxWidth: 140,
    align: "right",
    hideable: true,
    sortable: true,
    sortValue: (item) =>
      isManualRunType(item.task_type)
        ? manualRunStats(item.counts).records
        : Number(item.counts?.valid_products || 0),
    cell: (item) => {
      if (taskResultsUnavailable(item)) {
        const manual = isManualRunType(item.task_type);
        const primary = manual
          ? manualRunStats(item.counts).records
          : Number(item.counts?.valid_products || 0);
        const failed = manual
          ? manualRunStats(item.counts).failed
          : Number(item.counts?.failed_products || 0);
        return (
          <span
            className="text-sm text-ink-3"
            title={`清理前：${manual ? "记录" : "有效"} ${formatNumber(primary)}，失败 ${formatNumber(failed)}`}
          >
            已清理
          </span>
        );
      }
      if (isManualRunType(item.task_type)) {
        const records = manualRunStats(item.counts).records;
        return (
          <span
            className="text-sm font-medium tabular text-ink"
            title={`通用记录 ${formatNumber(records)} 条`}
          >
            {formatNumber(records)} 条
          </span>
        );
      }
      const valid = Number(item.counts?.valid_products || 0);
      return (
        <span className="text-sm font-medium tabular text-ink">
          {formatNumber(valid)}
        </span>
      );
    },
  };
  const fieldFailedColumn: DataTableColumn<WorkbenchRecentItem> = {
    key: "failed",
    header: "失败",
    label: "失败",
    width: 76,
    minWidth: 60,
    maxWidth: 140,
    align: "right",
    hideable: true,
    sortable: true,
    sortValue: (item) =>
      isManualRunType(item.task_type)
        ? manualRunStats(item.counts).failed
        : Number(item.counts?.failed_products || 0),
    cell: (item) => {
      if (taskResultsUnavailable(item)) {
        return <span className="text-sm text-ink-3">—</span>;
      }
      const failed = isManualRunType(item.task_type)
        ? manualRunStats(item.counts).failed
        : Number(item.counts?.failed_products || 0);
      return (
        <span
          className={cn(
            "text-sm tabular",
            failed > 0 ? "font-medium text-warning" : "text-ink-3",
          )}
        >
          {formatNumber(failed)}
        </span>
      );
    },
  };
  const fieldRequestsColumn: DataTableColumn<WorkbenchRecentItem> = {
    key: "requests",
    header: "请求",
    label: "请求",
    width: 96,
    minWidth: 76,
    maxWidth: 160,
    align: "right",
    hideable: true,
    sortable: true,
    sortValue: (item) => (item.requests?.available ? Number(item.requests.total) : 0),
    cell: (item) => {
      const stats = item.requests;
      const total = stats?.available ? Number(stats.total) : null;
      const rate = LIVE_RUN_STATES.has(item.state) ? stats?.recent_per_minute : null;
      if (total === null) {
        return (
          <span className="text-sm text-ink-3" title="旧运行没有请求记录">
            —
          </span>
        );
      }
      return (
        <span
          className="text-sm tabular whitespace-nowrap text-ink-2"
          title={`总请求 ${formatNumber(total)}${rate != null ? ` · 最近 ${formatRate(rate)} 请求/分钟` : ""}`}
        >
          {formatNumber(total)}
          {rate != null ? (
            <span className="text-ink-3"> · {formatRate(rate)}/分</span>
          ) : null}
        </span>
      );
    },
  };
  const fieldElapsedColumn: DataTableColumn<WorkbenchRecentItem> = {
    key: "elapsed",
    header: "用时",
    label: "用时",
    width: 88,
    minWidth: 72,
    maxWidth: 160,
    align: "right",
    hideable: true,
    sortable: true,
    sortValue: (item) => {
      const start = item.started_at || item.created_at;
      if (!start) return 0;
      const startMs = Date.parse(start);
      const endMs = Date.parse(item.finished_at || item.updated_at || start);
      if (!Number.isFinite(startMs) || !Number.isFinite(endMs)) return 0;
      return Math.max(0, Math.floor((endMs - startMs) / 1000));
    },
    cell: (item) => {
      const live =
        item.state === "RUNNING" ||
        item.state === "PAUSING" ||
        item.state === "CANCELLING";
      return (
        <span className="text-xs tabular whitespace-nowrap text-ink-3">
          {elapsedLabel(
            item.started_at || item.created_at,
            live ? null : item.finished_at || item.updated_at,
          )}
        </span>
      );
    },
  };

  const fieldRecentColumns: DataTableColumn<WorkbenchRecentItem>[] = [
    recentColumn("select"),
    recentColumn("status"),
    fieldTaskColumn,
    fieldModeColumn,
    fieldLocationColumn,
    fieldProxyColumn,
    fieldRunColumn,
    recentColumn("progress"),
    fieldProcessedColumn,
    fieldCandidatesColumn,
    fieldValidColumn,
    fieldFailedColumn,
    fieldRequestsColumn,
    recentColumn("started"),
    fieldElapsedColumn,
    recentColumn("actions"),
  ];

  return { standardRecentColumns, fieldRecentColumns };
}
