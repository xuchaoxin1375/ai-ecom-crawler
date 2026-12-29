import { useEffect, useMemo, useRef, useState, type ReactNode } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  Download,
  FileCode2,
  GitBranchPlus,
  Pencil,
  Play,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import {
  ApiError,
  continueBuild,
  pauseBuild,
  getBuild,
  getBuildMessages,
  getBuildsSummary,
  getSystemInfo,
  getTaskAnalysis,
  getWorkbenchTaskDetail,
  getWorkbenchTree,
  updateWorkbenchTask,
  workbenchTaskExportUrl,
  type BuildListItem,
  type BuildMessages,
  type WorkbenchRunKind,
  type WorkbenchStartResponse,
  type WorkbenchTaskDetail,
  type WorkbenchTaskRun,
  type WorkbenchTaskUpdateRequest,
} from "../../lib/api";
import {
  buildStateLabel,
  formatNumber,
  formatTime,
  outcomeLabel,
  taskStateLabel,
  taskStateTone,
} from "../../lib/format";
import { cn } from "../../lib/cn";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { InlineNotice } from "../../components/ui/InlineNotice";
import { Select } from "../../components/ui/Input";
import { PageHeader } from "../../components/ui/PageHeader";
import { Toast, useToast } from "../../components/ui/Toast";
import { AgentActivityTabs } from "../activity/AgentActivityTabs";
import { TaskRuntimeFacts } from "../tasks/analysis/TaskRuntimeFacts";
import { LazyAgentConversation } from "../activity/LazyAgentConversation";
import { RuleSourceDialog } from "../rules/RuleSourceDialog";
import { useBuildStream } from "../sites/useBuildStream";
import { taskTypeLabel } from "../tasks/task";
import { WorkbenchStartDialog } from "./WorkbenchStartDialogs";
import { WorkbenchTaskDataTab } from "./WorkbenchTaskDataTab";
import { WorkbenchTaskDialog } from "./WorkbenchTaskDialog";
import { WorkbenchTaskRulesTab } from "./WorkbenchTaskRulesTab";
import { taskUrlLockReason } from "./workbenchTaskEdit";
import { useWorkbenchState, WORKBENCH_STATE_KEY } from "./useWorkbenchState";
import { mergeWorkbenchTaskDetail, workbenchStateNode } from "./workbenchLive";
import { WORKBENCH_POLL, workbenchRuntimePollMs } from "./workbenchPolling";

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

function newConversationRequest(prefix: string): string {
  const random =
    typeof crypto !== "undefined" && "randomUUID" in crypto
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
  return `${prefix}-${random}`;
}

function Fact({
  label,
  children,
  title,
}: {
  label: string;
  children: ReactNode;
  title?: string;
}) {
  return (
    <div className="min-w-0">
      <dt className="text-[11px] text-ink-3">{label}</dt>
      <dd className="mt-0.5 truncate text-xs text-ink-2" title={title}>
        {children}
      </dd>
    </div>
  );
}

function Section({
  title,
  description,
  children,
}: {
  title: string;
  description?: string;
  children: ReactNode;
}) {
  return (
    <section className="rounded-panel border border-line bg-surface">
      <header className="border-b border-line px-4 py-3">
        <h2 className="text-sm font-semibold text-ink">{title}</h2>
        {description ? (
          <p className="mt-0.5 text-[11px] leading-5 text-ink-3">{description}</p>
        ) : null}
      </header>
      {children}
    </section>
  );
}

const RUN_KIND_LABEL: Record<WorkbenchRunKind, string> = {
  production: "生产",
  sample: "样本",
  rerun: "复跑",
};

const VALIDITY_LABEL: Record<string, string> = {
  CURRENT: "当前有效",
  STALE_RULE: "旧规则",
  PARTIAL: "部分结果",
  FAILED: "失败",
  PURGED: "已清理",
  CANCELLED: "已取消",
  PENDING: "未结束",
  UNKNOWN: "待确认",
};

function validityTone(value: string | null | undefined) {
  if (value === "CURRENT") return "success" as const;
  if (value === "STALE_RULE" || value === "PARTIAL") return "warning" as const;
  if (value === "FAILED") return "danger" as const;
  return "neutral" as const;
}

function defaultExportTitle(
  exportRunId: string | null,
  validity: string | null | undefined,
): string | undefined {
  if (exportRunId) return undefined;
  if (validity === "STALE_RULE") {
    return "当前数据来自旧规则；请到「数据」页签导出旧规则数据。";
  }
  if (validity === "PARTIAL") {
    return "当前没有可导出的完整正式数据；请到「数据」页签查看运行历史。";
  }
  return "当前没有可导出的完整正式数据；请先完成一次完整正式运行。";
}

function runDeliveryLabel(
  run: WorkbenchTaskRun,
  source: WorkbenchTaskDetail["actions"]["export_source"],
): string | null {
  if (!run.is_delivery) return null;
  return source === "latest_production" ? "默认导出" : null;
}

function RunRow({
  run,
  exportSource,
  isCurrent = false,
}: {
  run: WorkbenchTaskRun;
  exportSource: WorkbenchTaskDetail["actions"]["export_source"];
  isCurrent?: boolean;
}) {
  const delivery = runDeliveryLabel(run, exportSource);
  const counts = run.counts || {};
  const manualRun = run.task_type === "manual";
  return (
    <li className="border-t border-line first:border-t-0">
      <Link
        className="block px-4 py-3 transition-colors hover:bg-surface-muted focus-visible:bg-surface-muted focus-visible:outline-none"
        to={`/tasks/${encodeURIComponent(run.task_id)}`}
      >
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-mono text-xs font-medium text-ink">{run.task_id}</span>
          <Badge tone={run.run_kind === "sample" ? "info" : "neutral"}>
            {RUN_KIND_LABEL[run.run_kind]}
          </Badge>
          {isCurrent ? (
            <Badge tone="info" dot={false}>
              当前
            </Badge>
          ) : null}
          {delivery ? (
            <Badge tone="success" dot={false}>
              {delivery}
            </Badge>
          ) : null}
          <Badge tone={validityTone(run.result_validity)} dot={false}>
            {VALIDITY_LABEL[run.result_validity || "UNKNOWN"] || run.result_validity}
          </Badge>
          <span className="ml-auto text-[11px] text-ink-3">
            {taskStateLabel(run.state)}
            {run.outcome ? ` · ${outcomeLabel(run.outcome)}` : ""}
          </span>
        </div>
        <div className="mt-1.5 grid grid-cols-2 gap-x-4 gap-y-1 text-[11px] text-ink-3 sm:grid-cols-4">
          <span className="truncate" title={run.rule_id}>
            规则 {run.rule_version || "—"}
          </span>
          {manualRun ? (
            <span>
              记录 {formatNumber(Number(counts.records || 0))} · 页{" "}
              {formatNumber(Number(counts.pages || 0))}
            </span>
          ) : (
            <span>
              有效 {formatNumber(Number(counts.valid_products || 0))} · 失败{" "}
              {formatNumber(Number(counts.failed_products || 0))}
            </span>
          )}
          <span>开始 {formatTime(run.started_at)}</span>
          <span>结束 {formatTime(run.finished_at)}</span>
        </div>
        {run.stop_detail ? (
          <p className="mt-1 truncate text-[11px] text-ink-3" title={run.stop_detail}>
            {run.stop_detail}
          </p>
        ) : null}
      </Link>
    </li>
  );
}

function limitText(value: number | null | undefined, unit: string): string {
  return value == null ? "不限" : `${formatNumber(value)}${unit}`;
}

function ruleStatusLabel(value: string | null): string {
  const labels: Record<string, string> = {
    active: "任务当前",
    candidate: "候选",
    superseded: "已替换",
    rejected: "未通过",
    retired: "已停用",
  };
  return value ? labels[value] || value : "未登记";
}

const TERMINAL_BUILD_STATES = new Set(["FINISHED", "CANCELLED"]);

function buildRuleLabel(build: BuildListItem): string {
  const version =
    build.candidate_rule?.rule_version ||
    build.rule?.rule_version ||
    build.source_rule?.rule_version ||
    "";
  return version ? `规则 ${version}` : "未绑定规则";
}

function BuildActivityTab({
  siteKey,
  canStart,
  hasRule,
  ruleKind,
  busy,
  readOnly,
  onStart,
  onOpenRules,
}: {
  siteKey: string;
  canStart: boolean;
  hasRule: boolean;
  ruleKind?: "manual" | "build" | null;
  busy: boolean;
  readOnly: boolean;
  onStart: () => void;
  onOpenRules: () => void;
}) {
  const buildsQuery = useQuery({
    queryKey: ["workbench-task-builds", siteKey],
    queryFn: ({ signal }) => getBuildsSummary({ siteKey, limit: 50 }, signal),
    enabled: Boolean(siteKey),
    refetchInterval: (query) =>
      (query.state.data?.builds ?? []).some(
        (build) => !TERMINAL_BUILD_STATES.has(build.state),
      )
        ? 2_000
        : 30_000,
    refetchIntervalInBackground: false,
  });
  const builds = buildsQuery.data?.builds ?? [];
  const [selectedBuildId, setSelectedBuildId] = useState("");
  const selectedSummary =
    builds.find((build) => build.build_id === selectedBuildId) ?? builds[0] ?? null;
  const selectedId = selectedSummary?.build_id ?? "";
  const active = Boolean(
    selectedSummary && !TERMINAL_BUILD_STATES.has(selectedSummary.state),
  );
  const selectedBuildQuery = useQuery({
    queryKey: ["build", selectedId],
    queryFn: ({ signal }) => getBuild(selectedId, signal),
    enabled: Boolean(selectedId),
    refetchInterval: active ? 2_000 : false,
    refetchIntervalInBackground: false,
  });
  const selected = selectedBuildQuery.data?.build ?? null;
  const selectedInfo: BuildListItem | null = selected ?? selectedSummary;
  const selectedState = selectedInfo?.state ?? "";
  const stream = useBuildStream(selectedId, active);
  const messagesQuery = useQuery({
    queryKey: ["build-messages", selectedId],
    queryFn: ({ signal }) => getBuildMessages(selectedId, signal),
    enabled: Boolean(selectedId),
    refetchInterval: active && !stream.connected && !stream.ended ? 3_000 : false,
  });
  const messages: BuildMessages | null = stream.messages ?? messagesQuery.data ?? null;
  const queryClient = useQueryClient();
  const [continueDraft, setContinueDraft] = useState("");
  const [continueBusy, setContinueBusy] = useState(false);
  const [continueError, setContinueError] = useState("");
  const [continueNotice, setContinueNotice] = useState("");
  const [stopBusy, setStopBusy] = useState(false);
  const wasActiveRef = useRef(false);

  const composerBlockReason = readOnly
    ? "只读模式不能发送补充指令。"
    : selectedState === "VALIDATING"
      ? "Agent 已完成，主机验证中；结束后可继续。"
      : active
        ? "构建进行中；结束后可在同一会话继续。"
        : selectedState === "CANCELLED"
          ? "这次构建已取消，原 OpenCode 会话已结束，不能继续输入；请从构建详情重新构建。"
          : !selectedInfo || selectedState !== "FINISHED"
            ? "当前构建还没有结束，暂时不能继续。"
            : !selectedInfo.session_id || !selectedInfo.workspace
              ? "原会话或工作区不可用；请从构建详情重新构建。"
              : "";

  async function runContinue() {
    if (!selectedId || !continueDraft.trim() || composerBlockReason) return;
    setContinueBusy(true);
    setContinueError("");
    setContinueNotice("");
    try {
      await continueBuild(selectedId, {
        request_id: newConversationRequest("build-continue"),
        message: continueDraft.trim(),
      });
      setContinueDraft("");
      setContinueNotice("已继续当前会话；新的模型轮次、验证和候选规则会写回本次构建。");
      await Promise.all([
        buildsQuery.refetch(),
        selectedBuildQuery.refetch(),
        queryClient.invalidateQueries({
          queryKey: ["build-messages", selectedId],
        }),
      ]);
    } catch (error) {
      setContinueError(errorText(error));
    } finally {
      setContinueBusy(false);
    }
  }

  async function stopTurn() {
    if (!selectedId) return;
    setStopBusy(true);
    setContinueError("");
    try {
      await pauseBuild(selectedId);
      setContinueNotice("已暂停当前模型轮次；会话和工作区保留，可继续。");
      await Promise.all([
        buildsQuery.refetch(),
        selectedBuildQuery.refetch(),
        queryClient.invalidateQueries({
          queryKey: ["build-messages", selectedId],
        }),
      ]);
    } catch (error) {
      setContinueError(errorText(error));
    } finally {
      setStopBusy(false);
    }
  }

  useEffect(() => {
    if (active) {
      wasActiveRef.current = true;
      return;
    }
    if (!wasActiveRef.current || !selectedId) return;
    wasActiveRef.current = false;
    void messagesQuery.refetch();
    void selectedBuildQuery.refetch();
    // The build list flips `active` to false when the build finishes; load the
    // retained trace and full build once so the header does not stay stale.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [active, selectedId, messagesQuery.refetch, selectedBuildQuery.refetch]);

  useEffect(() => {
    if (!stream.ended || !selectedId) return;
    void buildsQuery.refetch();
    void selectedBuildQuery.refetch();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [stream.ended, selectedId, buildsQuery.refetch, selectedBuildQuery.refetch]);

  if (buildsQuery.isPending && siteKey) {
    return (
      <Section title="Agent 活动" description="正在读取构建版本…">
        <p className="px-4 py-5 text-xs text-ink-3" role="status">
          正在读取构建记录…
        </p>
      </Section>
    );
  }

  if (builds.length === 0) {
    const manualRule = ruleKind === "manual";
    return (
      <Section
        title="Agent 活动"
        description={
          manualRule
            ? "当前任务使用通用采集规则，由通用采集编辑器和 manual 运行产生结果，不经过构建 Agent。"
            : hasRule
              ? "任务已有生效规则，但没有可查看的构建记录。"
              : "任务还没有构建记录；接入后会在这里显示模型思考、工具调用和输出。"
        }
      >
        {manualRule ? (
          <div className="flex flex-wrap items-center gap-3 px-4 py-5">
            <p className="text-xs leading-5 text-ink-3">
              通用采集规则没有构建 Agent
              活动；可在「规则」页签查看草稿与规则版本，在「数据」页签查看采集结果。
            </p>
            <Button variant="secondary" onClick={onOpenRules}>
              查看通用采集规则
            </Button>
          </div>
        ) : hasRule ? (
          <p className="px-4 py-5 text-xs leading-5 text-ink-3">
            当前规则不是由本任务的构建记录生成，或构建记录已清理；可在「规则」页签查看当前规则。
          </p>
        ) : (
          <div className="flex flex-wrap items-center gap-3 px-4 py-5">
            <p className="text-xs leading-5 text-ink-3">
              {canStart
                ? "点击“接入并生成规则”开始第一次构建。"
                : "当前没有可启动的构建。"}
            </p>
            {canStart ? (
              <Button onClick={onStart} disabled={busy || readOnly}>
                <GitBranchPlus size={14} aria-hidden="true" />
                {busy ? "处理中…" : "接入并生成规则"}
              </Button>
            ) : null}
          </div>
        )}
      </Section>
    );
  }

  return (
    <div className="space-y-4">
      <Section
        title="Agent 活动"
        description="按构建版本查看模型思考、工具调用和输出；切换版本不会改变任务绑定。"
      >
        <div className="flex flex-col gap-3 px-4 py-4 sm:flex-row sm:items-end">
          <div className="min-w-0 flex-1">
            <label
              className="mb-1 block text-xs font-medium text-ink-3"
              htmlFor="workbench-task-build-select"
            >
              构建版本
            </label>
            <Select
              id="workbench-task-build-select"
              value={selectedId}
              onChange={(event) => setSelectedBuildId(event.target.value)}
            >
              {builds.map((build) => (
                <option key={build.build_id} value={build.build_id}>
                  {build.build_id} · {buildRuleLabel(build)} ·{" "}
                  {buildStateLabel(build.state)}
                  {build.outcome ? ` / ${build.outcome}` : ""}
                </option>
              ))}
            </Select>
          </div>
          {selectedInfo ? (
            <Button asChild variant="secondary">
              <Link to={`/builds/${encodeURIComponent(selectedInfo.build_id)}`}>
                <GitBranchPlus size={14} aria-hidden="true" />
                构建详情
              </Link>
            </Button>
          ) : null}
        </div>
        <div className="border-t border-line px-4 py-3 text-[11px] leading-5 text-ink-3">
          <p>
            {selectedInfo
              ? `${buildRuleLabel(selectedInfo)} · ${buildStateLabel(selectedInfo.state)}${
                  selectedInfo.outcome ? ` / ${selectedInfo.outcome}` : ""
                } · 开始 ${formatTime(selectedInfo.started_at || selectedInfo.created_at)}`
              : "—"}
          </p>
          {selectedInfo && !selectedInfo.reasoning_capture_enabled ? (
            <p className="mt-1 text-warning">
              本次构建入队时未开启思考捕获；历史思考可在 OpenCode 会话
              {selectedInfo.session_id ? ` ${selectedInfo.session_id}` : ""} 查看。
            </p>
          ) : null}
        </div>
      </Section>
      {selectedState === "CANCELLED" ? (
        <InlineNotice tone="warning" title="构建已取消，不能继续输入">
          <p>
            取消会结束原 OpenCode
            会话，这条构建记录不能追加指令。请从构建详情重新构建，旧记录和证据保留。
          </p>
        </InlineNotice>
      ) : null}
      {selected ? (
        <AgentActivityTabs
          timeline={
            <LazyAgentConversation
              build={selected}
              messages={messages}
              live={active}
              connected={stream.connected}
              streamError={stream.error}
              ended={stream.ended}
              autoFollow={false}
              heading="Agent 对话"
              composer={{
                value: continueDraft,
                onChange: setContinueDraft,
                onSend: () => void runContinue(),
                busy: continueBusy,
                disabled: Boolean(composerBlockReason),
                disabledReason: composerBlockReason || undefined,
                onStop: selectedState === "RUNNING" ? () => void stopTurn() : undefined,
                stopBusy,
                stopLabel: "停止本轮",
                stopReason: "暂停当前模型轮次；会话和工作区保留，可继续。",
                placeholder:
                  "例如：把描述改成只保留 specifications 区块；其他字段和已确认的选择器不变。",
                hint: "沿用当前构建的会话和工作区；主机重新验证后写回本次构建，不创建新 build。",
              }}
            />
          }
          attributeAudit={messages?.attribute_audit}
          visualEvidence={messages?.visual_evidence}
        />
      ) : selectedSummary ? (
        <Section title="Agent 活动" description="正在读取构建详情…">
          <p className="px-4 py-5 text-xs text-ink-3" role="status">
            正在读取构建详情…
          </p>
        </Section>
      ) : null}
      {continueError ? (
        <p
          className="rounded-panel border border-danger/25 bg-danger-soft px-4 py-2 text-xs text-danger"
          role="alert"
        >
          {continueError}
        </p>
      ) : null}
      {continueNotice ? (
        <p
          className="rounded-panel border border-success/25 bg-success-soft px-4 py-2 text-xs text-success"
          role="status"
        >
          {continueNotice}
        </p>
      ) : null}
    </div>
  );
}

export function WorkbenchTaskDetailPage() {
  const { nodeId = "" } = useParams();
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const viewParam = searchParams.get("view");
  const focusRuleVersion = searchParams.get("rule_version");
  const startRequested = searchParams.get("start") === "1";
  const activeView: "overview" | "rules" | "data" | "agent" =
    viewParam === "agent" || viewParam === "data" || viewParam === "rules"
      ? viewParam
      : "overview";
  const { toast, showToast, dismissToast } = useToast();
  const [busy, setBusy] = useState(false);
  const [startOpen, setStartOpen] = useState(false);
  const [startRuleVersion, setStartRuleVersion] = useState<string | null>(null);
  const [editOpen, setEditOpen] = useState(false);
  const [editBusy, setEditBusy] = useState(false);
  const [editError, setEditError] = useState("");
  const [ruleSourceOpen, setRuleSourceOpen] = useState(false);

  function selectView(view: "overview" | "rules" | "data" | "agent") {
    const next = new URLSearchParams(searchParams);
    if (view === "overview") next.delete("view");
    else next.set("view", view);
    next.delete("focus");
    if (view !== "rules") next.delete("rule_version");
    setSearchParams(next, { replace: true });
  }
  const liveStateQuery = useWorkbenchState(nodeId, Boolean(nodeId));
  const liveNode = workbenchStateNode(
    liveStateQuery.isError ? undefined : liveStateQuery.data,
    nodeId,
  );
  const detailQuery = useQuery({
    queryKey: ["workbench-task-detail", nodeId],
    queryFn: ({ signal }) => getWorkbenchTaskDetail(nodeId, signal),
    enabled: Boolean(nodeId),
    refetchInterval: WORKBENCH_POLL.detailCalibrationMs,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: "always",
    refetchOnReconnect: "always",
  });
  const refetchDetail = detailQuery.refetch;
  const treeQuery = useQuery({
    queryKey: ["workbench-tree"],
    queryFn: ({ signal }) => getWorkbenchTree(signal),
  });
  const systemQuery = useQuery({
    queryKey: ["system-info"],
    queryFn: ({ signal }) => getSystemInfo(signal),
    staleTime: 60_000,
  });
  const readOnly = Boolean(systemQuery.data?.runtime.read_only);
  const merged = useMemo(
    () =>
      detailQuery.data && liveNode
        ? mergeWorkbenchTaskDetail(detailQuery.data, liveNode)
        : null,
    [detailQuery.data, liveNode],
  );
  const detail = merged?.detail ?? detailQuery.data;
  const liveRunKey = merged?.runKey ?? "";
  const liveBuildKey = merged?.buildKey ?? "";
  const definition = detail?.definition;
  const productionRuns = detail?.runs.filter((run) => run.run_kind !== "sample") ?? [];
  const sampleRuns = detail?.runs.filter((run) => run.run_kind === "sample") ?? [];
  const samples =
    sampleRuns.length > 0
      ? sampleRuns
      : detail?.latest_sample_run
        ? [detail.latest_sample_run]
        : [];
  const hasRule = Boolean(definition?.rule_version);
  const latestProduction = detail?.latest_production_run ?? null;
  const currentRun =
    detail?.current_run ?? latestProduction ?? productionRuns[0] ?? null;
  const currentRunId = currentRun?.task_id ?? null;
  const runtimeFailuresRef = useRef(0);
  const runtimeActive = Boolean(
    currentRun && ["RUNNING", "PAUSING", "CANCELLING"].includes(currentRun.state),
  );
  useEffect(() => {
    runtimeFailuresRef.current = 0;
  }, [currentRunId]);
  const runtimeQuery = useQuery({
    queryKey: ["task-analysis", currentRunId, "runtime"],
    queryFn: async ({ signal }) => {
      try {
        const data = await getTaskAnalysis(currentRunId!, {}, signal);
        if (!signal.aborted) runtimeFailuresRef.current = 0;
        return data;
      } catch (error) {
        if (!signal.aborted) runtimeFailuresRef.current += 1;
        throw error;
      }
    },
    enabled: Boolean(currentRunId),
    retry: false,
    refetchInterval: () =>
      workbenchRuntimePollMs({
        failures: runtimeFailuresRef.current,
        active: runtimeActive,
      }),
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: "always",
    refetchOnReconnect: "always",
  });

  useEffect(() => {
    if (liveRunKey || liveBuildKey) void refetchDetail();
  }, [liveRunKey, liveBuildKey, nodeId, refetchDetail]);

  useEffect(() => {
    if (!liveBuildKey) return;
    void queryClient.invalidateQueries({ queryKey: ["workbench-task-rules", nodeId] });
    if (definition?.site_key) {
      void queryClient.invalidateQueries({
        queryKey: ["workbench-task-builds", definition.site_key],
      });
    }
  }, [liveBuildKey, queryClient, nodeId, definition?.site_key]);
  const exportRunId = detail?.actions.export_run_id ?? null;
  const currentResultId = exportRunId;
  const historyRuns = productionRuns.filter((run) => run.task_id !== currentRunId);
  const treeNode =
    treeQuery.data?.nodes.find((node) => node.node_id === nodeId) ?? null;
  const editUrlLock = taskUrlLockReason(
    definition,
    detail?.build ?? treeNode?.build,
    treeNode?.url_lock_reason,
  );

  async function openEditTask() {
    if (!definition || readOnly) return;
    setEditError("");
    if (!treeQuery.data) {
      const result = await treeQuery.refetch();
      if (result.error || !result.data) {
        showToast("error", "无法加载任务目录，暂时不能编辑任务。");
        return;
      }
    }
    setEditOpen(true);
  }

  async function submitTaskEdit(values: WorkbenchTaskUpdateRequest) {
    if (!nodeId || readOnly || !detail) return;
    setEditBusy(true);
    setEditError("");
    try {
      const response = await updateWorkbenchTask(nodeId, values);
      const savedName = values.name?.trim() || detail.node.name;
      setEditOpen(false);
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: WORKBENCH_STATE_KEY }),
        detailQuery.refetch(),
        queryClient.invalidateQueries({ queryKey: ["workbench-tree"] }),
        queryClient.invalidateQueries({ queryKey: ["workbench-recent"] }),
      ]);
      const parts = [`任务「${savedName}」已保存`];
      if (response.url_changed) parts.push("后续接入使用新 URL");
      showToast("success", `${parts.join("；")}。`);
    } catch (error) {
      setEditError(errorText(error));
    } finally {
      setEditBusy(false);
    }
  }

  async function handleStarted(response: WorkbenchStartResponse) {
    void queryClient.invalidateQueries({ queryKey: WORKBENCH_STATE_KEY });
    if (response.build?.build_id) {
      showToast("success", `已启动接入构建 ${response.build.build_id}。`);
      navigate(`/builds/${encodeURIComponent(response.build.build_id)}`);
      return;
    }
    if (response.task?.task_id) {
      showToast("success", "已创建新运行。");
      navigate(`/tasks/${encodeURIComponent(response.task.task_id)}`);
      return;
    }
    showToast("info", "已提交启动请求。");
    await detailQuery.refetch();
  }

  async function exportTaskResult() {
    if (!detail?.actions.export_run_id) {
      showToast(
        "info",
        defaultExportTitle(null, detail?.data?.validity) ??
          "当前没有可导出的完整正式数据。",
      );
      return;
    }
    setBusy(true);
    try {
      const response = await fetch(workbenchTaskExportUrl(nodeId));
      if (!response.ok) {
        const payload = await response.json().catch(() => null);
        throw new Error(
          payload?.error?.message || `导出失败（HTTP ${response.status}）`,
        );
      }
      const blob = await response.blob();
      const disposition = response.headers.get("Content-Disposition") ?? "";
      const match = /filename="?([^";]+)"?/i.exec(disposition);
      const filename = match?.[1] || "task-export.zip";
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      showToast("success", "任务结果已开始下载。");
    } catch (error) {
      showToast("error", `导出任务结果失败：${errorText(error)}`);
    } finally {
      setBusy(false);
    }
  }

  if (!nodeId) {
    return <ErrorNotice title="任务不存在" message="缺少任务节点编号。" compact />;
  }
  if (detailQuery.isPending) {
    return (
      <p className="py-6 text-sm text-ink-2" role="status">
        正在加载任务详情…
      </p>
    );
  }
  if (
    !detail ||
    (detailQuery.error instanceof ApiError && detailQuery.error.status === 404)
  ) {
    return (
      <div className="space-y-4">
        <ErrorNotice
          title="无法打开任务详情"
          message={errorText(detailQuery.error)}
          onRetry={() => void detailQuery.refetch()}
        />
        <Button asChild variant="secondary">
          <Link to="/workbench">返回任务工作台</Link>
        </Button>
      </div>
    );
  }

  const startLabel = !hasRule ? "接入并生成规则" : currentRun ? "新建运行" : "开始采集";
  const startDisabled = busy || readOnly || !detail.actions.can_start;
  const startTitle = readOnly
    ? "只读服务不能开始采集"
    : detail.actions.blocked_reason || undefined;

  return (
    <div className="space-y-6">
      <Link
        className="inline-flex items-center gap-1.5 text-xs font-medium text-ink-3 hover:text-accent"
        to={`/workbench?node=${encodeURIComponent(nodeId)}`}
      >
        <ArrowLeft size={14} aria-hidden="true" />
        返回任务工作台
      </Link>

      <PageHeader
        eyebrow="任务详情"
        title={detail.node.name}
        description={
          definition
            ? `${
                detail.node.path ? `${detail.node.path} · ` : `${definition.domain} · `
              }${taskTypeLabel(definition.task_type)} · ${
                definition.collection_mode === "sample" ? "试采" : "正式"
              }`
            : detail.node.path || undefined
        }
        actions={
          <>
            <Button
              onClick={() => {
                setStartRuleVersion(null);
                setStartOpen(true);
              }}
              disabled={startDisabled}
              title={startTitle}
            >
              <Play size={14} aria-hidden="true" />
              {busy ? "处理中…" : startLabel}
            </Button>
            <Button
              variant="secondary"
              onClick={() => void openEditTask()}
              disabled={readOnly || !definition || editBusy || !nodeId}
              title={
                readOnly
                  ? "只读服务不能编辑任务"
                  : !definition
                    ? "任务配置不完整，暂时不能编辑"
                    : "编辑任务基本信息"
              }
            >
              <Pencil size={14} aria-hidden="true" />
              编辑任务
            </Button>
            <Button variant="secondary" onClick={() => selectView("rules")}>
              <ShieldCheck size={14} aria-hidden="true" />
              规则与修复
            </Button>
            <Button
              variant="secondary"
              onClick={() => void exportTaskResult()}
              disabled={busy || !detail.actions.export_run_id}
              title={defaultExportTitle(
                detail.actions.export_run_id,
                detail.data?.validity,
              )}
            >
              <Download size={14} aria-hidden="true" />
              导出任务结果
            </Button>
            <Button
              variant="ghost"
              onClick={() => void detailQuery.refetch()}
              disabled={detailQuery.isFetching}
              aria-label="刷新任务详情"
            >
              <RefreshCw
                size={14}
                className={cn(detailQuery.isFetching && "animate-spin")}
                aria-hidden="true"
              />
            </Button>
          </>
        }
      />

      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={definition?.collection_mode === "sample" ? "info" : "success"}>
          {definition?.collection_mode === "sample" ? "试采" : "正式采集"}
        </Badge>
        <Badge tone="neutral" dot={false}>
          当前规则 {detail.rule.active_version || "待接入"}
        </Badge>
        {detail.rule.rule_kind === "manual" ? (
          <Badge tone="info" dot={false}>
            通用采集规则
          </Badge>
        ) : null}
        {detail.rule.needs_update ? <Badge tone="warning">规则更新待确认</Badge> : null}
        {detail.rule.result_stale ? (
          <Badge tone="warning">当前数据基于旧规则</Badge>
        ) : null}
        {currentRun ? (
          <Badge tone={taskStateTone(currentRun.state)}>
            {taskStateLabel(currentRun.state)}
            {currentRun.outcome ? ` · ${outcomeLabel(currentRun.outcome)}` : ""}
          </Badge>
        ) : (
          <Badge tone="neutral">未开始采集</Badge>
        )}
        {currentResultId && currentResultId !== currentRunId ? (
          <Badge tone="neutral" dot={false}>
            导出结果 {currentResultId}
          </Badge>
        ) : null}
      </div>

      <div
        className="flex gap-1 border-b border-line"
        role="tablist"
        aria-label="任务详情视图"
      >
        <button
          type="button"
          role="tab"
          aria-selected={activeView === "overview"}
          className={cn(
            "border-b-2 px-3 py-2 text-xs font-medium transition-colors",
            activeView === "overview"
              ? "border-accent text-ink"
              : "border-transparent text-ink-3 hover:text-ink",
          )}
          onClick={() => selectView("overview")}
        >
          概览
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeView === "rules"}
          className={cn(
            "border-b-2 px-3 py-2 text-xs font-medium transition-colors",
            activeView === "rules"
              ? "border-accent text-ink"
              : "border-transparent text-ink-3 hover:text-ink",
          )}
          onClick={() => selectView("rules")}
        >
          规则
          {detail.rule.needs_update ? (
            <span
              className="ml-1.5 inline-block h-1.5 w-1.5 rounded-full bg-warning"
              aria-label="有规则更新待确认"
            />
          ) : null}
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeView === "data"}
          className={cn(
            "border-b-2 px-3 py-2 text-xs font-medium transition-colors",
            activeView === "data"
              ? "border-accent text-ink"
              : "border-transparent text-ink-3 hover:text-ink",
          )}
          onClick={() => selectView("data")}
        >
          数据
        </button>
        <button
          type="button"
          role="tab"
          aria-selected={activeView === "agent"}
          className={cn(
            "border-b-2 px-3 py-2 text-xs font-medium transition-colors",
            activeView === "agent"
              ? "border-accent text-ink"
              : "border-transparent text-ink-3 hover:text-ink",
          )}
          onClick={() => selectView("agent")}
        >
          Agent 活动
        </button>
      </div>

      {!detail.actions.can_start &&
      activeView !== "rules" &&
      detail.actions.blocked_reason ? (
        <div className="rounded-panel border border-warning/30 bg-warning-soft px-4 py-3 text-xs leading-5 text-warning">
          {detail.actions.blocked_reason}
        </div>
      ) : null}

      {readOnly ? (
        <div className="rounded-panel border border-line bg-surface-muted px-4 py-3 text-xs leading-5 text-ink-2">
          当前是只读服务：可以查看任务、运行历史和导出结果，不能开始采集。
        </div>
      ) : null}

      {activeView === "agent" ? (
        <BuildActivityTab
          siteKey={definition?.site_key ?? ""}
          canStart={detail.actions.can_start}
          hasRule={hasRule}
          ruleKind={detail.rule.rule_kind}
          busy={busy}
          readOnly={readOnly}
          onStart={() => {
            setStartRuleVersion(null);
            setStartOpen(true);
          }}
          onOpenRules={() => selectView("rules")}
        />
      ) : activeView === "rules" ? (
        <WorkbenchTaskRulesTab
          nodeId={nodeId}
          readOnly={readOnly}
          focusVersion={focusRuleVersion}
          blockedReason={
            detail.actions.can_start ? null : detail.actions.blocked_reason
          }
          onChanged={() => {
            void detailQuery.refetch();
          }}
          onRunVersion={(version) => {
            setStartRuleVersion(version);
            setStartOpen(true);
          }}
        />
      ) : activeView === "data" ? (
        <WorkbenchTaskDataTab
          nodeId={nodeId}
          detail={detail}
          readOnly={readOnly}
          onChanged={() => {
            void detailQuery.refetch();
            void queryClient.invalidateQueries({ queryKey: ["workbench-tree"] });
          }}
        />
      ) : (
        <>
          <Section
            title="任务配置"
            description="每个任务拥有自己的规则、数据和限额；同站其他任务互不影响。"
          >
            <dl className="grid gap-x-6 gap-y-3 px-4 py-4 sm:grid-cols-2 lg:grid-cols-3">
              <Fact label="站点" title={definition?.domain}>
                {definition?.domain || "—"}
              </Fact>
              <Fact label="入口" title={definition?.input_url}>
                {definition?.input_url || "—"}
              </Fact>
              <Fact label="任务类型">{taskTypeLabel(definition?.task_type)}</Fact>
              <Fact label="国家 / 市场 / 语言">
                {[definition?.country, definition?.market, definition?.language]
                  .filter(Boolean)
                  .join(" · ") || "—"}
              </Fact>
              <Fact label="品类">{definition?.category || "—"}</Fact>
              <Fact label="当前规则">
                {definition?.rule_id
                  ? `${definition.rule_id}${definition.rule_version ? " · 已就绪" : "（待接入）"}`
                  : "未绑定规则"}
              </Fact>
              <Fact label="规则状态">{ruleStatusLabel(detail.rule.task_status)}</Fact>
              <Fact label="规则更新">{detail.rule.needs_update ? "待确认" : "无"}</Fact>
              <Fact label="最大 URL">
                {limitText(definition?.limits.max_urls, " 条")}
              </Fact>
              <Fact label="最大商品">
                {limitText(definition?.limits.max_products, " 件")}
              </Fact>
              <Fact label="最大时长">
                {limitText(definition?.limits.max_seconds, " 秒")}
              </Fact>
              <Fact label="最大尝试">{definition?.limits.max_attempts ?? "—"}</Fact>
              <Fact label="代理" title={definition?.proxy ?? undefined}>
                {definition?.proxy || "未配置"}
              </Fact>
              <Fact label="备注">{definition?.note || "—"}</Fact>
            </dl>
          </Section>

          <Section
            title={hasRule ? "当前规则" : "空采集任务模板"}
            description="源码在弹窗中查看，避免长 YAML 撑长页面。"
          >
            <div className="flex flex-wrap items-center gap-2 px-4 py-3">
              <Button
                variant="secondary"
                size="sm"
                onClick={() => setRuleSourceOpen(true)}
              >
                <FileCode2 size={13} aria-hidden="true" />
                {hasRule ? "查看当前规则源码" : "查看空模板"}
              </Button>
              {detail.rule.rule_kind === "manual" ? (
                <Button
                  variant="secondary"
                  size="sm"
                  onClick={() => selectView("rules")}
                >
                  <ShieldCheck size={13} aria-hidden="true" />
                  管理通用采集草稿
                </Button>
              ) : null}
              {definition?.rule_id ? (
                <span className="font-mono text-[11px] text-ink-3">
                  {definition.rule_id}
                  {definition.rule_version ? `@${definition.rule_version}` : ""}
                </span>
              ) : null}
            </div>
          </Section>

          <Section
            title="当前运行"
            description="任务最近一次生产运行；它是当前主状态，不自动等于当前有效结果。"
          >
            {currentRun ? (
              <ul>
                <RunRow
                  run={currentRun}
                  exportSource={detail.actions.export_source}
                  isCurrent
                />
              </ul>
            ) : (
              <p className="px-4 py-5 text-xs text-ink-3">
                还没有生产运行。点击上方“{startLabel}”创建第一次运行。
              </p>
            )}
            {currentResultId && currentResultId !== currentRunId ? (
              <p className="border-t border-line px-4 py-2 text-[11px] text-ink-3">
                当前导出结果来自{" "}
                <Link
                  className="font-medium text-accent hover:underline"
                  to={`/tasks/${encodeURIComponent(currentResultId)}`}
                >
                  {currentResultId}
                </Link>
                ；当前运行还没有可导出的结果。
              </p>
            ) : null}
          </Section>

          {currentRun ? (
            <TaskRuntimeFacts
              analysis={runtimeQuery.data}
              fallbackProxy={definition?.proxy}
            />
          ) : null}

          <Section
            title="历史运行"
            description={
              detail.production_run_total > productionRuns.length
                ? `共 ${detail.production_run_total} 次生产运行，显示最近 ${productionRuns.length} 次；历史只读。`
                : `共 ${detail.production_run_total} 次生产运行；历史只读。`
            }
          >
            {historyRuns.length === 0 ? (
              <p className="px-4 py-5 text-xs text-ink-3">还没有历史运行。</p>
            ) : (
              <ul>
                {historyRuns.map((run) => (
                  <RunRow
                    key={run.task_id}
                    run={run}
                    exportSource={detail.actions.export_source}
                  />
                ))}
              </ul>
            )}
          </Section>

          <Section
            title="最近样本"
            description="样本只验证单个商品页，不进入生产运行列表，也不改变当前交付。"
          >
            {samples.length === 0 ? (
              <p className="px-4 py-5 text-xs text-ink-3">
                还没有样本运行。可在“规则与修复”抽屉里跑一件样本。
              </p>
            ) : (
              <ul>
                {samples.map((run) => (
                  <li
                    key={run.task_id}
                    className="border-t border-line px-4 py-3 first:border-t-0"
                  >
                    <div className="flex flex-wrap items-center gap-2">
                      <Link
                        className="font-mono text-xs font-medium text-accent hover:underline"
                        to={`/tasks/${encodeURIComponent(run.task_id)}`}
                      >
                        {run.task_id}
                      </Link>
                      <Badge tone="info" dot={false}>
                        样本
                      </Badge>
                      <Badge tone={validityTone(run.result_validity)} dot={false}>
                        {VALIDITY_LABEL[run.result_validity || "UNKNOWN"] ||
                          run.result_validity}
                      </Badge>
                      <span className="ml-auto text-[11px] text-ink-3">
                        {taskStateLabel(run.state)}
                        {run.outcome ? ` · ${outcomeLabel(run.outcome)}` : ""}
                      </span>
                    </div>
                    <div className="mt-1.5 grid grid-cols-2 gap-x-4 gap-y-1 text-[11px] text-ink-3 sm:grid-cols-3">
                      <span className="truncate" title={run.sample_url || undefined}>
                        {run.sample_url || "—"}
                      </span>
                      <span>规则 {run.rule_version || "—"}</span>
                      <span>开始 {formatTime(run.started_at)}</span>
                    </div>
                    {run.sample_baseline_task_id ? (
                      <p className="mt-1 text-[11px] text-ink-3">
                        对比基线{" "}
                        <Link
                          className="text-accent hover:underline"
                          to={`/tasks/${encodeURIComponent(run.sample_baseline_task_id)}`}
                        >
                          {run.sample_baseline_task_id}
                        </Link>
                      </p>
                    ) : null}
                  </li>
                ))}
              </ul>
            )}
          </Section>

          <p className="text-xs text-ink-3">
            任务配置可在页头「编辑任务」修改；双击任务树打开任务概览，Agent
            活动可在页签中查看，运行行进入运行详情。
          </p>
        </>
      )}

      {definition ? (
        <WorkbenchTaskDialog
          key={`edit-${nodeId}`}
          open={editOpen}
          mode="edit"
          definition={definition}
          activeRuns={[detail.current_run, detail.latest_sample_run].filter(
            (run): run is WorkbenchTaskRun => Boolean(run),
          )}
          nodes={treeQuery.data?.nodes ?? []}
          nodeName={detail.node.name}
          initialParentId={detail.node.parent_id}
          nodeParentId={detail.node.parent_id}
          urlLockedReason={editUrlLock}
          busy={editBusy}
          error={editError}
          onOpenChange={(open) => {
            setEditOpen(open);
            if (!open) setEditError("");
          }}
          onSubmit={() => undefined}
          onSubmitUpdate={(values) => void submitTaskEdit(values)}
        />
      ) : null}

      <RuleSourceDialog
        open={ruleSourceOpen}
        onOpenChange={setRuleSourceOpen}
        nodeId={nodeId}
        title={hasRule ? "当前规则源码" : "空采集任务模板"}
      />

      <WorkbenchStartDialog
        open={(startOpen || startRequested) && !readOnly}
        nodeId={nodeId || null}
        ruleVersion={startRuleVersion}
        readOnly={readOnly}
        onOpenChange={(open) => {
          setStartOpen(open);
          if (!open) {
            setStartRuleVersion(null);
            if (searchParams.get("start")) {
              const next = new URLSearchParams(searchParams);
              next.delete("start");
              setSearchParams(next, { replace: true });
            }
          }
        }}
        onStarted={handleStarted}
      />
      <Toast toast={toast} onDismiss={dismissToast} />
    </div>
  );
}
