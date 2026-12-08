import { useMemo, useRef, useState, type MouseEvent } from "react";
import { Link, useLocation, useNavigate, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Ban, Pause, Play, RefreshCw, Search, Square, Trash2 } from "lucide-react";
import {
  bulkControlBuilds,
  cancelBuild,
  getBuilds,
  pauseBuild,
  resumeBuild,
  stopBuild,
  type BuildDeleteResult,
  type BuildStatus,
  type BulkBuildControlAction,
  type BulkBuildControlResult,
} from "../../lib/api";
import {
  buildOutcomeLabel,
  buildStateLabel,
  buildTone,
  formatBytes,
  formatTime,
} from "../../lib/format";
import { buildIsActive } from "../sites/site";
import {
  buildCandidateBlocked,
  buildDisplayName,
  buildModeLabel,
} from "../sites/build";
import { useDelayedFlag, useManualRefresh } from "../../lib/liveRefresh";
import { rememberListReturn, useListReturnRestore } from "../../lib/listReturn";
import { cn } from "../../lib/cn";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { BulkActionBar, type BulkAction } from "../../components/ui/BulkActionBar";
import { ConfirmActionDialog } from "../../components/ui/ConfirmActionDialog";
import { DataTable, type DataTableColumn } from "../../components/ui/DataTable";
import { RowActionsMenu } from "../../components/ui/DropdownMenu";
import { InlineNotice, type InlineNoticeTone } from "../../components/ui/InlineNotice";
import { RowControlButton } from "../../components/ui/RowControlButton";
import { TableDisplayOptions } from "../../components/ui/TableDisplayOptions";
import { Toast, useToast } from "../../components/ui/Toast";
import {
  densityViewOptions,
  TableViewToggle,
} from "../../components/ui/TableViewToggle";
import { useRowSelection } from "../../components/ui/useRowSelection";
import { useTablePreferences } from "../../components/ui/tablePreferences";
import { EmptyState } from "../../components/ui/EmptyState";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { Select } from "../../components/ui/Input";
import { SearchInput } from "../../components/ui/SearchInput";
import { MetricStrip } from "../../components/ui/MetricStrip";
import { PageHeader } from "../../components/ui/PageHeader";
import { BuildDeleteDialog } from "./BuildDeleteDialog";

const LIMIT = 100;

function matchesQuery(build: BuildStatus, query: string): boolean {
  const text = query.trim().toLowerCase();
  if (!text) return true;
  return [
    build.build_id,
    build.site_key,
    build.rule?.rule_id,
    build.rule?.rule_version,
    build.error,
  ]
    .filter(Boolean)
    .some((value) => String(value).toLowerCase().includes(text));
}

const PAUSABLE_BUILD_STATES = new Set(["RUNNING"]);
const RESUMABLE_BUILD_STATES = new Set(["PAUSED"]);
const STOPPABLE_BUILD_STATES = new Set(["RUNNING", "PAUSING", "PAUSED"]);
const CANCELABLE_BUILD_STATES = new Set([
  "QUEUED",
  "CREATED",
  "RUNNING",
  "PAUSING",
  "PAUSED",
]);

type BuildControl = "pause" | "resume" | "cancel";

const BULK_ACTION_LABELS: Record<BulkBuildControlAction, string> = {
  pause: "暂停",
  resume: "继续",
  cancel: "取消",
  stop: "停止本轮",
};

/** Row primary control; mirrors the availability rules on the build detail page. */
export function buildPrimaryControl(state: string): BuildControl | null {
  if (state === "QUEUED" || state === "CREATED") return "cancel";
  if (PAUSABLE_BUILD_STATES.has(state)) return "pause";
  if (RESUMABLE_BUILD_STATES.has(state)) return "resume";
  return null;
}

interface BulkReport {
  tone: InlineNoticeTone;
  title: string;
  details: string[];
}

function bulkReportFor(result: BulkBuildControlResult): BulkReport {
  const label = BULK_ACTION_LABELS[result.action];
  const tone: InlineNoticeTone =
    result.failed > 0 ? "danger" : result.skipped > 0 ? "warning" : "success";
  const details = result.items
    .filter((item) => !item.ok)
    .slice(0, 3)
    .map((item) => `${item.build_id}：${item.message ?? item.code ?? "未执行"}`);
  const extra = result.items.filter((item) => !item.ok).length - details.length;
  if (extra > 0) details.push(`另有 ${extra} 项未执行，见逐项结果。`);
  return {
    tone,
    title:
      result.failed > 0 || result.skipped > 0
        ? `批量${label}部分完成`
        : `批量${label}已完成`,
    details: [
      `成功 ${result.succeeded} 个，跳过 ${result.skipped} 个，失败 ${result.failed} 个。`,
      ...details,
    ],
  };
}

export function BuildsPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const location = useLocation();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const listRef = useRef<HTMLDivElement>(null);
  const state = searchParams.get("state") ?? "";
  const mode = searchParams.get("mode") ?? "";
  const queryParam = searchParams.get("q") ?? "";
  const [queryDraft, setQueryDraft] = useState(queryParam);
  const resetWidthsRef = useRef<(() => void) | null>(null);
  const [widthsCustomized, setWidthsCustomized] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState<BulkReport | null>(null);
  const [busy, setBusy] = useState("");
  const [bulkBusy, setBulkBusy] = useState<BulkBuildControlAction | "">("");
  const [confirmCancel, setConfirmCancel] = useState<{
    ids: string[];
    title: string;
    description: string;
    consequence: string;
  } | null>(null);
  const [confirmBusy, setConfirmBusy] = useState(false);
  const [confirmError, setConfirmError] = useState("");
  const [deleteIds, setDeleteIds] = useState<string[] | null>(null);
  const { toast, showToast, dismissToast } = useToast();

  const query = useQuery({
    queryKey: ["builds", LIMIT],
    queryFn: ({ signal }) => getBuilds({ limit: LIMIT }, signal),
    refetchInterval: (current) =>
      bulkBusy || confirmBusy
        ? false
        : (current.state.data?.builds ?? []).some(buildIsActive)
          ? 5_000
          : 60_000,
    refetchIntervalInBackground: false,
  });

  const builds = useMemo(() => query.data?.builds ?? [], [query.data?.builds]);
  const { refreshing, runRefresh } = useManualRefresh();
  const showUpdating = useDelayedFlag(query.isFetching);
  const visible = useMemo(
    () =>
      builds.filter((build) => {
        if (state === "active" && !buildIsActive(build)) return false;
        if (state && state !== "active" && build.state !== state) return false;
        if (mode && build.mode !== mode) return false;
        return matchesQuery(build, queryParam);
      }),
    [builds, mode, queryParam, state],
  );
  const selectionResetKey = [state, mode, queryParam].join("|");
  const selection = useRowSelection(
    builds,
    (build) => build.build_id,
    selectionResetKey,
  );
  useListReturnRestore({
    ready: Boolean(query.data),
    locationKey: location.key,
    navigationState: location.state,
    containerRef: listRef,
  });

  const activeCount = builds.filter(buildIsActive).length;
  const queuedCount = builds.filter((build) => build.state === "QUEUED").length;
  const succeeded = builds.filter(
    (build) => build.outcome === "succeeded" && !buildCandidateBlocked(build),
  ).length;
  const blocked = builds.filter(buildCandidateBlocked).length;
  const failed = builds.filter((build) => build.outcome === "failed").length;
  const cancelled = builds.filter(
    (build) => build.outcome === "cancelled" || build.state === "CANCELLED",
  ).length;
  const hasFilters = Boolean(state || mode || queryParam);

  function updateParams(updates: Record<string, string>) {
    const next = new URLSearchParams(searchParams);
    for (const [key, value] of Object.entries(updates)) {
      if (value) next.set(key, value);
      else next.delete(key);
    }
    setSearchParams(next, { replace: true });
  }

  function submitSearch() {
    updateParams({ q: queryDraft.trim() });
  }

  function resetFilters() {
    setQueryDraft("");
    setSearchParams(new URLSearchParams(), { replace: true });
  }

  function openBuild(build: BuildStatus, event?: MouseEvent<HTMLAnchorElement>) {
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
    navigate(`/builds/${encodeURIComponent(build.build_id)}`, {
      state: rememberListReturn(location.key, {
        href: `${location.pathname}${location.search}`,
        label: "构建记录",
        scrollTop: window.scrollY,
        focusKey: build.build_id,
      }),
    });
  }

  function applyBuildPatch(buildId: string, patch: Partial<BuildStatus>) {
    queryClient.setQueriesData<{ builds: BuildStatus[] }>(
      { queryKey: ["builds"] },
      (data) => {
        if (!data) return data;
        let changed = false;
        const next = data.builds.map((build) => {
          if (build.build_id !== buildId) return build;
          changed = true;
          return { ...build, ...patch };
        });
        return changed ? { ...data, builds: next } : data;
      },
    );
  }

  function applyBulkResult(result: BulkBuildControlResult) {
    const patches = new Map(
      result.items.filter((item) => item.ok).map((item) => [item.build_id, item]),
    );
    if (patches.size === 0) return;
    queryClient.setQueriesData<{ builds: BuildStatus[] }>(
      { queryKey: ["builds"] },
      (data) => {
        if (!data) return data;
        let changed = false;
        const next = data.builds.map((build) => {
          const patch = patches.get(build.build_id);
          if (!patch) return build;
          changed = true;
          return {
            ...build,
            state: patch.state ?? build.state,
            outcome: patch.outcome === undefined ? build.outcome : patch.outcome,
            updated_at: patch.updated_at ?? build.updated_at,
          };
        });
        return changed ? { ...data, builds: next } : data;
      },
    );
  }

  async function executeBulkControl(
    action: BulkBuildControlAction,
    ids: string[],
  ): Promise<BulkBuildControlResult> {
    const result = await bulkControlBuilds(action, [...new Set(ids)]);
    applyBulkResult(result);
    selection.remove(
      result.items.filter((item) => item.ok).map((item) => item.build_id),
    );
    setNotice(bulkReportFor(result));
    return result;
  }

  async function runBulkControl(action: BulkBuildControlAction, ids: string[]) {
    if (!ids.length) return;
    setBulkBusy(action);
    setError("");
    setNotice(null);
    try {
      await executeBulkControl(action, ids);
      if (action === "cancel" || action === "stop") void query.refetch();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBulkBusy("");
    }
  }

  async function runBuildControl(
    build: BuildStatus,
    action: "pause" | "resume" | "stop",
  ) {
    const key = `${action}:${build.build_id}`;
    setBusy(key);
    setError("");
    setNotice(null);
    try {
      const response =
        action === "pause"
          ? await pauseBuild(build.build_id)
          : action === "resume"
            ? await resumeBuild(build.build_id)
            : await stopBuild(build.build_id);
      applyBuildPatch(build.build_id, {
        state: response.build.state,
        outcome: response.build.outcome,
        updated_at: response.build.updated_at,
      });
      setNotice({
        tone: "success",
        title:
          action === "pause"
            ? "暂停请求已受理"
            : action === "resume"
              ? "继续请求已受理"
              : "已停止本轮",
        details: [
          action === "stop"
            ? `${build.build_id}：会话已保留，可在构建详情继续`
            : build.build_id,
        ],
      });
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy("");
    }
  }

  function askCancel(build: BuildStatus) {
    setConfirmError("");
    setConfirmCancel({
      ids: [build.build_id],
      title: build.state === "QUEUED" ? "取消排队中的构建？" : "取消这次构建？",
      description: `构建 ${build.build_id} 会结束当前 OpenCode 会话，不能在该记录里继续输入。`,
      consequence: "取消构建不影响已有采集运行和结果；之后可以重新开始构建。",
    });
  }

  function askBulkCancel(ids: string[]) {
    setConfirmError("");
    setConfirmCancel({
      ids,
      title: `取消所选 ${ids.length} 个构建？`,
      description: "可取消的构建会结束当前 OpenCode 会话；排队中的构建会直接退出队列。",
      consequence:
        "取消构建不影响已有采集运行和结果；不可执行的构建会跳过并保留在选择中。",
    });
  }

  async function confirmCancelBuilds() {
    if (!confirmCancel) return;
    setConfirmBusy(true);
    setConfirmError("");
    setNotice(null);
    try {
      if (confirmCancel.ids.length === 1) {
        const response = await cancelBuild(confirmCancel.ids[0]);
        applyBuildPatch(response.build.build_id, {
          state: response.build.state,
          outcome: response.build.outcome,
          updated_at: response.build.updated_at,
        });
        selection.remove([response.build.build_id]);
        setNotice({
          tone: "success",
          title: "取消请求已受理",
          details: [response.build.build_id],
        });
      } else {
        await executeBulkControl("cancel", confirmCancel.ids);
      }
      setConfirmCancel(null);
      void query.refetch();
    } catch (exc) {
      setConfirmError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setConfirmBusy(false);
    }
  }

  function handleDeleted(result: BuildDeleteResult) {
    selection.clear();
    setDeleteIds(null);
    setError("");
    setNotice(null);
    showToast(
      "success",
      `已删除 ${result.deleted} 条构建记录${
        result.bytes > 0 ? `，释放 ${formatBytes(result.bytes)}` : ""
      }。`,
    );
    void query.refetch();
  }

  const columns: DataTableColumn<BuildStatus>[] = [
    {
      key: "build",
      header: "构建",
      label: "构建",
      sortable: true,
      sortValue: (build) => buildDisplayName(build),
      width: 270,
      minWidth: 190,
      maxWidth: 720,
      cell: (build, { compact }) => (
        <div className="min-w-0">
          <Link
            className="block truncate font-semibold text-ink hover:text-accent hover:underline"
            to={`/builds/${encodeURIComponent(build.build_id)}`}
            onClick={(event) => openBuild(build, event)}
            data-return-focus={build.build_id}
            title={
              compact ? `${buildDisplayName(build)} · ${build.build_id}` : undefined
            }
          >
            {buildDisplayName(build)}
          </Link>
          {compact ? null : (
            <>
              <span className="mt-0.5 block truncate font-mono text-[11px] text-ink-3">
                {build.build_id}
              </span>
              <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-0.5 text-[11px] text-ink-3">
                <Badge
                  tone={build.mode === "repair" ? "warning" : "neutral"}
                  dot={false}
                >
                  {buildModeLabel(build.mode)}
                </Badge>
                {build.origin_task ? (
                  <Link
                    className="text-accent hover:underline"
                    to={`/workbench/tasks/${encodeURIComponent(build.origin_task.node_id)}`}
                  >
                    来源任务
                  </Link>
                ) : null}
              </div>
            </>
          )}
        </div>
      ),
    },
    {
      key: "site",
      header: "站点／规则",
      compactHeader: "规则",
      label: "站点／规则",
      hideable: true,
      sortable: true,
      sortValue: (build) => build.site_key || "",
      width: 230,
      minWidth: 160,
      maxWidth: 400,
      cell: (build, { compact }) => {
        const ruleText = build.rule
          ? `${build.rule.rule_id}@${build.rule.rule_version}`
          : build.mode === "repair" && build.source_rule?.rule_version
            ? `源规则 @${build.source_rule.rule_version}`
            : "尚未安装规则";
        const siteText = build.site_key || "未关联站点";
        if (compact) {
          return (
            <span
              className="block truncate font-mono text-xs text-ink-2"
              title={`${siteText}：${ruleText}`}
            >
              {ruleText}
            </span>
          );
        }
        return (
          <div className="min-w-0">
            <span className="block truncate text-sm text-ink">{siteText}</span>
            <span className="mt-0.5 block truncate font-mono text-[11px] text-ink-3">
              {ruleText}
            </span>
          </div>
        );
      },
    },
    {
      key: "state",
      header: "状态／结果",
      label: "状态／结果",
      hideable: true,
      sortable: true,
      sortValue: (build) => build.state,
      width: 170,
      minWidth: 130,
      maxWidth: 300,
      cell: (build, { compact }) => (
        <div className={compact ? "flex flex-wrap items-center gap-1" : "space-y-1"}>
          <div className="flex flex-wrap items-center gap-1">
            <Badge tone={buildTone(build.state, build.outcome)} dot={false}>
              {buildStateLabel(build.state)}
            </Badge>
            {build.outcome ? (
              <Badge
                tone={
                  buildCandidateBlocked(build)
                    ? "warning"
                    : buildTone(null, build.outcome)
                }
                dot={false}
              >
                {buildCandidateBlocked(build)
                  ? "候选未通过"
                  : buildOutcomeLabel(build.outcome)}
              </Badge>
            ) : null}
          </div>
          {compact ? null : (
            <p className="text-xs text-ink-3">
              {build.state === "QUEUED" && build.queue_position
                ? `队列第 ${build.queue_position} 位`
                : build.repair_round
                  ? `自动修复 ${build.repair_round}/${build.repair_limit}`
                  : "未触发自动修复"}
              {build.state === "QUEUED"
                ? ""
                : build.validation?.status === "PASSED"
                  ? " · 验证通过"
                  : build.validation?.status === "FAILED"
                    ? " · 验证未通过"
                    : ""}
              {build.outcome === "interrupted" ? " · 可在详情继续" : ""}
            </p>
          )}
        </div>
      ),
    },
    {
      key: "time",
      header: "时间",
      label: "时间",
      hideable: true,
      sortable: true,
      sortValue: (build) => build.updated_at,
      width: 145,
      minWidth: 110,
      maxWidth: 260,
      cell: (build, { compact }) => {
        const updated = formatTime(build.updated_at);
        const duration =
          build.elapsed_seconds !== null
            ? `${Math.round(build.elapsed_seconds)} 秒`
            : build.finished_at
              ? "未启动"
              : build.state === "QUEUED"
                ? "等待开始"
                : "尚未结束";
        if (compact) {
          const short = updated === "-" ? "-" : updated.slice(5);
          return (
            <span
              className="text-xs whitespace-nowrap text-ink-3"
              title={`更新 ${updated} · 耗时 ${duration}`}
            >
              {short} · {duration}
            </span>
          );
        }
        return (
          <div className="text-xs text-ink-3">
            <p>更新 {updated}</p>
            <p className="mt-0.5">耗时 {duration}</p>
          </div>
        );
      },
    },
    {
      key: "actions",
      header: "操作",
      label: "操作",
      width: 210,
      minWidth: 184,
      maxWidth: 280,
      resizable: false,
      sticky: "right",
      hideable: false,
      align: "right",
      skeleton: false,
      cell: (build) => {
        const control = buildPrimaryControl(build.state);
        const controlKey = control ? `${control}:${build.build_id}` : "";
        return (
          <div className="flex items-center justify-end gap-1">
            {control === "cancel" ? (
              <RowControlButton
                label={build.state === "QUEUED" ? "取消排队" : "取消构建"}
                icon={<Ban size={15} aria-hidden="true" />}
                busy={busy === controlKey}
                onClick={() => askCancel(build)}
              />
            ) : control ? (
              <RowControlButton
                label={control === "pause" ? "暂停构建" : "继续构建"}
                icon={
                  control === "pause" ? (
                    <Pause size={15} aria-hidden="true" />
                  ) : (
                    <Play size={15} aria-hidden="true" />
                  )
                }
                busy={busy === controlKey}
                onClick={() => void runBuildControl(build, control)}
              />
            ) : null}
            <Button asChild size="sm">
              <Link
                to={`/builds/${encodeURIComponent(build.build_id)}`}
                onClick={(event) => openBuild(build, event)}
              >
                查看详情
              </Link>
            </Button>
            <RowActionsMenu
              label={`打开构建「${build.build_id}」的更多操作`}
              groups={[
                [
                  {
                    key: "delete",
                    label: "删除构建…",
                    icon: <Trash2 size={14} aria-hidden="true" />,
                    danger: true,
                    disabled: buildIsActive(build),
                    hint: buildIsActive(build) ? "进行中" : undefined,
                    onSelect: () => setDeleteIds([build.build_id]),
                  },
                ],
              ]}
            />
          </div>
        );
      },
    },
  ];

  const selectedBuilds = selection.selectedRows;
  const pauseIds = selectedBuilds
    .filter((build) => PAUSABLE_BUILD_STATES.has(build.state))
    .map((build) => build.build_id);
  const resumeIds = selectedBuilds
    .filter((build) => RESUMABLE_BUILD_STATES.has(build.state))
    .map((build) => build.build_id);
  const stopIds = selectedBuilds
    .filter((build) => STOPPABLE_BUILD_STATES.has(build.state))
    .map((build) => build.build_id);
  const cancelIds = selectedBuilds
    .filter((build) => CANCELABLE_BUILD_STATES.has(build.state))
    .map((build) => build.build_id);

  const bulkActions: BulkAction[] = [
    {
      key: "pause",
      label: pauseIds.length ? `暂停（${pauseIds.length}）` : "暂停",
      icon: <Pause size={14} aria-hidden="true" />,
      disabled: pauseIds.length === 0,
      hint:
        pauseIds.length === 0
          ? "所选构建中没有运行中项；排队构建只能取消。"
          : undefined,
      onClick: () => void runBulkControl("pause", pauseIds),
    },
    {
      key: "resume",
      label: resumeIds.length ? `继续（${resumeIds.length}）` : "继续",
      icon: <Play size={14} aria-hidden="true" />,
      disabled: resumeIds.length === 0,
      hint: resumeIds.length === 0 ? "所选构建中没有已暂停项。" : undefined,
      onClick: () => void runBulkControl("resume", resumeIds),
    },
    {
      key: "stop",
      label: stopIds.length ? `停止本轮（${stopIds.length}）` : "停止本轮",
      icon: <Square size={14} aria-hidden="true" />,
      disabled: stopIds.length === 0,
      hint:
        stopIds.length === 0
          ? "所选构建中没有在跑的回合；停止只在运行中或暂停时可用。"
          : "打断当前回合但保留会话，之后可在构建详情继续。",
      onClick: () => void runBulkControl("stop", stopIds),
    },
    {
      key: "cancel",
      label: cancelIds.length ? `取消（${cancelIds.length}）` : "取消",
      icon: <Ban size={14} aria-hidden="true" />,
      danger: true,
      disabled: cancelIds.length === 0,
      hint:
        cancelIds.length === 0
          ? "所选构建中没有可取消项；验证中或已结束的构建不能取消。"
          : undefined,
      onClick: () => askBulkCancel(cancelIds),
    },
    {
      key: "delete",
      label: "删除所选…",
      icon: <Trash2 size={14} aria-hidden="true" />,
      danger: true,
      hint: "永久删除构建记录、续话记录和工作区；活动或被引用的构建会在预检中阻断。",
      onClick: () =>
        setDeleteIds(selection.selectedRows.map((build) => build.build_id)),
    },
  ];

  const visibleIdSet = new Set(visible.map((build) => build.build_id));
  const hiddenSelected = selection.selectedRows.filter(
    (build) => !visibleIdSet.has(build.build_id),
  ).length;
  const tableSelection = {
    selection,
    selectAllLabel: "选择当前页全部构建",
    rowLabel: (build: BuildStatus) => `选择构建 ${build.build_id}`,
  };

  const table = useTablePreferences({
    tableKey: "builds",
    columns,
    defaultDensity: "default",
  });

  return (
    <div
      ref={listRef}
      tabIndex={-1}
      className={cn("space-y-6", selection.selectedCount > 0 && "pb-56 lg:pb-24")}
    >
      <PageHeader
        eyebrow="规则生产"
        title="构建记录"
        description="查看站点方案构建和规则修复的会话、自动修复轮次、主机验证与审批请求。构建与采集运行分开记录。"
        actions={
          <Button
            onClick={() => void runRefresh(() => query.refetch())}
            disabled={refreshing}
          >
            <RefreshCw
              className={refreshing ? "animate-spin" : undefined}
              size={14}
              aria-hidden="true"
            />
            刷新
          </Button>
        }
      />

      <MetricStrip
        label="构建概览"
        items={[
          {
            label: "构建总数",
            value: builds.length,
            hint: builds.length >= LIMIT ? `仅显示最近 ${LIMIT} 条` : "全部记录",
          },
          {
            label: "进行中",
            value: activeCount,
            hint: `排队 ${queuedCount} · 含暂停与审批`,
          },
          { label: "成功", value: succeeded, hint: "主机验证通过" },
          {
            label: "候选未通过",
            value: blocked,
            hint: "构建完成但验证未通过",
          },
          {
            label: "未成功",
            value: failed + cancelled,
            hint: "失败或主动取消",
          },
        ]}
      />

      {query.error ? (
        <ErrorNotice
          title="读取构建记录失败"
          message={
            query.error instanceof Error ? query.error.message : String(query.error)
          }
        />
      ) : null}

      {error ? <ErrorNotice title="操作失败" message={error} compact /> : null}

      {notice ? (
        <InlineNotice tone={notice.tone} title={notice.title}>
          {notice.details.map((detail) => (
            <p key={detail}>{detail}</p>
          ))}
          <button
            type="button"
            className="mt-1 text-xs font-medium underline underline-offset-2"
            onClick={() => setNotice(null)}
          >
            关闭提示
          </button>
        </InlineNotice>
      ) : null}

      <section className="rounded-panel border border-line bg-surface">
        <div className="flex flex-wrap items-end gap-3 border-b border-line px-5 py-3">
          <div className="flex min-w-[220px] flex-1 flex-col gap-1">
            <label className="text-xs font-medium text-ink-3" htmlFor="build-search">
              搜索
            </label>
            <SearchInput
              id="build-search"
              value={queryDraft}
              placeholder="构建 ID、站点或规则版本"
              onChange={(event) => setQueryDraft(event.target.value)}
              onKeyDown={(event) => {
                if (event.key === "Enter") submitSearch();
              }}
              onClear={() => {
                setQueryDraft("");
                updateParams({ q: "" });
              }}
              clearLabel="清除构建搜索"
            />
          </div>
          <label className="flex w-36 flex-col gap-1" htmlFor="build-state">
            <span className="text-xs font-medium text-ink-3">状态</span>
            <Select
              id="build-state"
              value={state}
              onChange={(event) => updateParams({ state: event.target.value })}
            >
              <option value="">全部状态</option>
              <option value="active">进行中</option>
              <option value="QUEUED">排队中</option>
              <option value="PAUSED">已暂停</option>
              <option value="FINISHED">已结束</option>
              <option value="CANCELLED">已取消</option>
            </Select>
          </label>
          <label className="flex w-36 flex-col gap-1" htmlFor="build-mode">
            <span className="text-xs font-medium text-ink-3">模式</span>
            <Select
              id="build-mode"
              value={mode}
              onChange={(event) => updateParams({ mode: event.target.value })}
            >
              <option value="">全部模式</option>
              <option value="build">方案构建</option>
              <option value="repair">规则修复</option>
            </Select>
          </label>
          <Button onClick={submitSearch}>
            <Search size={13} aria-hidden="true" />
            搜索
          </Button>
          {hasFilters ? (
            <Button variant="ghost" onClick={resetFilters}>
              重置
            </Button>
          ) : null}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-4 py-2.5 sm:px-5">
          <p className="text-xs text-ink-3" role="status">
            {query.isPending
              ? "正在读取构建记录…"
              : `显示 ${visible.length} / ${builds.length} 条${
                  showUpdating ? " · 更新中…" : ""
                }`}
          </p>
          <div className="flex flex-wrap items-center gap-2">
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

        <DataTable
          caption="构建记录"
          columns={table.visibleColumns}
          rows={table.sortRows(visible)}
          rowKey={(build) => build.build_id}
          selection={tableSelection}
          rowClassName={(build) =>
            selection.isSelected(build) ? "bg-surface-muted" : ""
          }
          density={table.density}
          resizeKey="builds"
          sort={table.sort}
          onSort={table.toggleSort}
          onSortChange={table.setSort}
          mobileCards
          onResetWidthsReady={(reset) => {
            resetWidthsRef.current = reset;
          }}
          onWidthsCustomizedChange={setWidthsCustomized}
          loading={query.isPending}
          empty={
            <EmptyState
              title={hasFilters ? "没有符合条件的构建" : "还没有构建记录"}
              description={
                hasFilters
                  ? "换一个筛选条件，或重置后查看全部构建。"
                  : "构建由任务发起；在任务详情或规则抽屉开始接入后，记录会出现在这里。"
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
      </section>

      <BulkActionBar
        count={selection.selectedCount}
        noun="个构建"
        hiddenCount={hiddenSelected}
        actions={bulkActions}
        onClear={selection.clear}
        busy={Boolean(bulkBusy) || confirmBusy}
        busyAction={bulkBusy || undefined}
      />

      <ConfirmActionDialog
        open={Boolean(confirmCancel)}
        title={confirmCancel?.title ?? ""}
        description={confirmCancel?.description ?? ""}
        consequence={confirmCancel?.consequence ?? ""}
        confirmLabel={
          confirmCancel && confirmCancel.ids.length > 1
            ? `确认取消 ${confirmCancel.ids.length} 个构建`
            : "确认取消构建"
        }
        tone="danger"
        busy={confirmBusy}
        error={confirmError}
        onOpenChange={(next) => {
          if (!next && !confirmBusy) setConfirmCancel(null);
        }}
        onConfirm={() => void confirmCancelBuilds()}
      />

      {deleteIds !== null ? (
        <BuildDeleteDialog
          open
          buildIds={deleteIds}
          onOpenChange={(next) => {
            if (!next) setDeleteIds(null);
          }}
          onCompleted={handleDeleted}
        />
      ) : null}

      <Toast toast={toast} onDismiss={dismissToast} />
    </div>
  );
}
