import {
  lazy,
  Suspense,
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import {
  Link,
  useLocation,
  useNavigate,
  useParams,
  useSearchParams,
} from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Archive,
  ArrowLeft,
  Ban,
  Copy,
  Download,
  MoreHorizontal,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  Trash2,
  X,
} from "lucide-react";
import {
  ApiError,
  archiveTask,
  cancelTask,
  getBatch,
  getBuilds,
  getSystemInfo,
  getTask,
  pauseTask,
  restoreTask,
  resumeTask,
  rewriteBuild,
  startWorkbenchTask,
  taskExportUrl,
  type TaskSummary,
  type WorkbenchNode,
} from "../../lib/api";
import {
  coverageLabel,
  formatNumber,
  formatTime,
  outcomeLabel,
  stopDetailCodeLabel,
  stopReasonLabel,
  taskRecoveryLabel,
  taskStateLabel,
  taskStateTone,
} from "../../lib/format";
import { cn } from "../../lib/cn";
import { useManualRefresh } from "../../lib/liveRefresh";
import { readListReturn } from "../../lib/listReturn";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { RowActionsMenu, type RowActionItem } from "../../components/ui/DropdownMenu";
import { ConfirmBatchActionDialog } from "../batches/ConfirmBatchActionDialog";
import {
  WorkbenchCleanupDialog,
  type WorkbenchCleanupOutcome,
} from "../workbench/WorkbenchCleanupDialog";
import { WorkbenchRuleDrawer } from "../workbench/WorkbenchRuleDrawer";
import { TaskCsvPreview } from "../sites/TaskCsvPreview";
import { PagePreviewLink } from "../preview/PagePreviewProvider";
import { taskResultsUnavailable } from "./taskResults";
import { taskIsActive } from "../sites/site";
import { FeedbackPanel } from "./FeedbackPanel";
import { QualityExceptionsSection } from "./QualityExceptionsSection";
import { TaskItemsSection } from "./TaskItemsSection";
import { TaskRequestLogSection } from "./TaskRequestLogSection";
import { taskRuleIsStale, taskTypeLabel } from "./task";
import { useTaskStream } from "./useTaskStream";
import { TaskNextActions } from "./TaskNextActions";
import {
  isTerminalTaskState,
  StopRewriteTimeoutError,
  waitForTaskTerminal,
} from "./stopRewrite";

const RunAnalysisPanel = lazy(() =>
  import("./analysis/RunAnalysisPanel").then((module) => ({
    default: module.RunAnalysisPanel,
  })),
);

function Fact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[88px_minmax(0,1fr)] gap-3 px-4 py-2.5">
      <dt className="text-xs text-ink-3">{label}</dt>
      <dd className="min-w-0 text-xs leading-5 text-ink-2">{children}</dd>
    </div>
  );
}

function stopEvidenceText(task: TaskSummary): string {
  const parts: string[] = [];
  const evidence = task.stop_evidence;
  if (evidence) {
    if (evidence.engine) parts.push(`引擎 ${evidence.engine}`);
    if (typeof evidence.status === "number") {
      parts.push(`HTTP ${evidence.status}`);
    }
    if (evidence.attempts != null) parts.push(`尝试 ${evidence.attempts}`);
    if (evidence.retry_after != null) {
      parts.push(`Retry-After ${evidence.retry_after}s`);
    }
    if (evidence.consecutive_blocks != null) {
      parts.push(`连续被拦 ${evidence.consecutive_blocks}`);
    }
  }
  const check = task.language_check;
  if (check?.status === "mismatch") {
    parts.push(`预期 ${check.expected || "未知"} · 实际 ${check.actual || "未知"}`);
    if (check.source) parts.push(`来源 ${check.source}`);
    if (check.multilingual) parts.push("多语言站点");
    if (check.suggested_url) parts.push(`可用入口 ${check.suggested_url}`);
  }
  return parts.join(" · ");
}

function DetailSkeleton() {
  return (
    <div className="space-y-6" aria-busy="true">
      <span className="sr-only" role="status">
        正在读取运行详情…
      </span>
      <div className="rounded-panel border border-line bg-surface p-6">
        <div className="h-3 w-28 max-w-full animate-pulse rounded bg-surface-sunken" />
        <div className="mt-5 h-7 w-72 max-w-full animate-pulse rounded bg-surface-sunken" />
        <div className="mt-3 h-3 w-96 max-w-full animate-pulse rounded bg-surface-sunken" />
      </div>
      <div className="h-24 animate-pulse rounded-panel border border-line bg-surface" />
      <div className="grid grid-cols-1 items-start gap-6 xl:grid-cols-[minmax(0,8fr)_minmax(320px,4fr)]">
        <div className="h-[520px] animate-pulse rounded-panel border border-line bg-surface" />
        <div className="space-y-4">
          <div className="h-40 animate-pulse rounded-panel border border-line bg-surface" />
          <div className="h-56 animate-pulse rounded-panel border border-line bg-surface" />
        </div>
      </div>
    </div>
  );
}

const TASK_VIEWS = ["data", "quality", "analysis", "requests", "detail"] as const;
type TaskView = (typeof TASK_VIEWS)[number];

const TASK_GROUP_ORDER = ["result", "quality", "diagnosis"] as const;
type TaskGroup = (typeof TASK_GROUP_ORDER)[number];

const TASK_GROUP_LABELS: Record<TaskGroup, string> = {
  result: "结果",
  quality: "验收",
  diagnosis: "诊断",
};

const DIAGNOSIS_VIEWS = ["analysis", "requests", "detail"] as const;
type DiagnosisView = (typeof DIAGNOSIS_VIEWS)[number];

const DIAGNOSIS_LABELS: Record<DiagnosisView, string> = {
  analysis: "运行分析",
  requests: "请求日志",
  detail: "技术明细",
};

const TASK_VIEW_LABELS: Record<TaskView, string> = {
  data: "数据明细",
  quality: "质量与验收",
  analysis: "运行分析",
  requests: "请求日志",
  detail: "技术明细",
};

function parseTaskView(value: string | null): TaskView {
  // '' and the retired ?view=results both open the data view.
  if (value === "results") return "data";
  return TASK_VIEWS.find((item) => item === value) ?? "data";
}

function taskGroupForView(view: TaskView): TaskGroup {
  if (view === "data") return "result";
  if (view === "quality") return "quality";
  return "diagnosis";
}

function defaultViewForGroup(group: TaskGroup): TaskView {
  if (group === "result") return "data";
  if (group === "quality") return "quality";
  return "analysis";
}

function isDiagnosisView(view: TaskView): view is DiagnosisView {
  return view === "analysis" || view === "requests" || view === "detail";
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

function newStartRequestId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return `task-new-run-${crypto.randomUUID()}`;
  }
  return `task-new-run-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

const STOP_REWRITE_TASK_STATES = new Set([
  "QUEUED",
  "RUNNING",
  "PAUSING",
  "PAUSED",
  "CANCELLING",
]);

const ACTIVE_BUILD_STATES = new Set([
  "QUEUED",
  "CREATED",
  "RUNNING",
  "PAUSING",
  "PAUSED",
  "CANCELLING",
  "VALIDATING",
]);

function newStopRewriteRequestId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return `task-stop-rewrite-${crypto.randomUUID()}`;
  }
  return `task-stop-rewrite-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

export function TaskDetailPage() {
  const { taskId = "" } = useParams<{ taskId: string }>();
  const location = useLocation();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const activeView = parseTaskView(searchParams.get("view"));
  const activeGroup = taskGroupForView(activeView);
  const diagnosisView: DiagnosisView = isDiagnosisView(activeView)
    ? activeView
    : "analysis";
  const failedOnly = searchParams.get("items") === "failed";
  const newFeedback = searchParams.get("feedback") === "new";
  const returnTo = readListReturn(location.state);
  const backHref = returnTo?.href ?? "/tasks";
  const backLabel = returnTo?.label ?? "Agent 运行记录";
  const queryClient = useQueryClient();

  const [busy, setBusy] = useState("");
  const [cleanupOpen, setCleanupOpen] = useState(false);
  const [ruleDrawerTaskId, setRuleDrawerTaskId] = useState<string | null>(null);
  const [dialog, setDialog] = useState<"" | "cancel" | "new-run" | "stop-rewrite">("");
  const [confirmError, setConfirmError] = useState("");
  const [stopRewriteStep, setStopRewriteStep] = useState<
    "idle" | "cancelling" | "rewriting"
  >("idle");
  const [stopRewriteError, setStopRewriteError] = useState("");
  const [stopRewriteRequestId, setStopRewriteRequestId] = useState("");
  const stopRewriteToken = useRef(0);
  const [notice, setNotice] = useState<{
    tone: "success" | "warning";
    text: string;
  } | null>(null);
  const [error, setError] = useState("");

  const stream = useTaskStream(taskId, Boolean(taskId));
  const { refreshing, runRefresh } = useManualRefresh();

  const taskQuery = useQuery({
    queryKey: ["task", taskId],
    queryFn: ({ signal }) => getTask(taskId, signal),
    enabled: Boolean(taskId),
    refetchInterval: (current) => {
      const task = current.state.data;
      if (!task || !taskIsActive(task)) return false;
      // Reconcile counts even when SSE is connected; a quiet stream must not
      // leave the page showing an old progress snapshot indefinitely.
      return stream.connected ? 15_000 : 3000;
    },
  });
  const systemQuery = useQuery({
    queryKey: ["system"],
    queryFn: ({ signal }) => getSystemInfo(signal),
    staleTime: 30_000,
  });
  const readOnly = Boolean(systemQuery.data?.runtime.read_only);

  useEffect(() => {
    if (!stream.task || stream.task.task_id !== taskId) return;
    queryClient.setQueryData(["task", taskId], stream.task);
  }, [queryClient, stream.task, taskId]);

  useEffect(() => {
    if (!stream.revision) return;
    const timer = window.setTimeout(() => {
      void queryClient.invalidateQueries({ queryKey: ["task", taskId] });
    }, 600);
    return () => window.clearTimeout(timer);
  }, [queryClient, stream.revision, taskId]);

  useEffect(() => {
    if (!stream.ended) return;
    void queryClient.invalidateQueries({ queryKey: ["task", taskId] });
    void queryClient.invalidateQueries({ queryKey: ["tasks"] });
  }, [queryClient, stream.ended, taskId]);

  useEffect(() => {
    return () => {
      stopRewriteToken.current += 1;
    };
  }, []);

  useEffect(() => {
    const raw = searchParams.get("view");
    if (!raw || TASK_VIEWS.includes(raw as TaskView)) return;
    const params = new URLSearchParams(searchParams);
    params.delete("view");
    setSearchParams(params, { replace: true, state: location.state });
  }, [searchParams, setSearchParams, location.state]);

  const batchQuery = useQuery({
    queryKey: ["batch", taskQuery.data?.batch_id],
    queryFn: ({ signal }) => getBatch(taskQuery.data?.batch_id ?? "", signal),
    enabled: Boolean(taskQuery.data?.batch_id),
    staleTime: 30_000,
  });

  const task: TaskSummary | undefined = taskQuery.data;
  const active = taskIsActive(task);
  const siteLabel = task?.workbench?.name || task?.site_key || task?.plan_id || "";
  const detailsCleared = Boolean(task?.cleanup?.details_cleared_at);
  const resultsCleared = Boolean(task?.cleanup?.results_cleared_at);
  const quality = task?.quality_exceptions ?? [];
  const site = batchQuery.data?.sites.find((item) => item.site_key === task?.site_key);
  const siteRule = site?.rule ?? null;
  const stale = task ? (task.rule?.stale ?? taskRuleIsStale(task, siteRule)) : false;
  const evidenceText = task ? stopEvidenceText(task) : "";
  const stopDetailText =
    task?.stop_detail_code === "language_mismatch" ? "" : task?.stop_detail;
  const activeVersion = task?.rule?.active_version ?? siteRule?.rule_version;
  const exportTaskId = site?.export_task_id ?? null;
  const canStopRewrite = Boolean(task && STOP_REWRITE_TASK_STATES.has(task.state));
  const buildsQuery = useQuery({
    queryKey: ["builds", "site", task?.site_key],
    queryFn: ({ signal }) =>
      getBuilds({ siteKey: task?.site_key ?? "", limit: 20 }, signal),
    enabled: Boolean(task?.site_key),
    staleTime: 10_000,
  });
  const siteBuilds = buildsQuery.data?.builds ?? [];
  const activeSiteBuild = siteBuilds.find((build) =>
    ACTIVE_BUILD_STATES.has(build.state),
  );
  const finishedSiteBuilds = siteBuilds.filter((build) => build.state === "FINISHED");
  const rewriteSourceBuild =
    finishedSiteBuilds.find(
      (build) => Boolean(activeVersion) && build.rule?.rule_version === activeVersion,
    ) ??
    finishedSiteBuilds[0] ??
    null;
  const relatedBuild =
    finishedSiteBuilds.find(
      (build) =>
        Boolean(task?.rule?.rule_version) &&
        build.rule?.rule_version === task?.rule?.rule_version,
    ) ??
    finishedSiteBuilds[0] ??
    null;
  const relatedBuildMatchesRule = Boolean(
    relatedBuild &&
    task?.rule?.rule_version &&
    relatedBuild.rule?.rule_version === task.rule.rule_version,
  );
  const ruleNode: WorkbenchNode | null = (() => {
    const context = task?.workbench;
    if (!task || !context) return null;
    const activeRun = context.active_run;
    const viewedRun = !activeRun || activeRun.task_id === task.task_id;
    const runTaskId = activeRun?.task_id ?? task.task_id;
    return {
      node_id: context.node_id,
      node_type: "task",
      parent_id: null,
      name: context.name,
      sort_order: 0,
      created_at: task.created_at,
      updated_at: task.updated_at,
      definition: {
        ...context.definition,
        domain: context.name,
        batch_id: task.batch_id,
        country: null,
        language: null,
        market: task.market,
        category: null,
        proxy: null,
        note: null,
      },
      current_run: {
        task_id: runTaskId,
        state: activeRun?.state ?? task.state,
        outcome: viewedRun ? task.outcome : null,
        stop_reason: viewedRun ? task.stop_reason : null,
        counts: viewedRun ? task.counts : {},
        started_at: viewedRun ? task.started_at : null,
        updated_at: task.updated_at,
        sample_url: viewedRun ? (context.sample_url ?? null) : null,
        can_continue: viewedRun ? task.can_continue : undefined,
      },
      active_rule_version: activeVersion ?? null,
      needs_update: stale,
      result_stale: stale,
      build: relatedBuild
        ? {
            build_id: relatedBuild.build_id,
            state: relatedBuild.state,
            outcome: relatedBuild.outcome ?? null,
          }
        : null,
      path: null,
    };
  })();
  const ruleDrawerOpen = ruleDrawerTaskId === taskId && Boolean(ruleNode);
  const stopRewriteBlockedReason = !task?.site_key
    ? "缺少站点"
    : buildsQuery.isPending
      ? "读取构建…"
      : buildsQuery.isError
        ? "构建读取失败"
        : activeSiteBuild
          ? "站点构建中"
          : !rewriteSourceBuild
            ? "无已结束构建"
            : null;
  const currentDelivery = Boolean(
    task && exportTaskId && exportTaskId === task.task_id,
  );
  const supersededDelivery = Boolean(
    task && exportTaskId && exportTaskId !== task.task_id,
  );

  function applyTask(next: TaskSummary) {
    queryClient.setQueryData(["task", taskId], next);
    void queryClient.invalidateQueries({ queryKey: ["tasks"] });
    if (next.batch_id) {
      void queryClient.invalidateQueries({ queryKey: ["batch", next.batch_id] });
    }
  }

  function refresh() {
    void runRefresh(() => taskQuery.refetch());
  }

  function setView(next: TaskView) {
    const params = new URLSearchParams(searchParams);
    if (next === "data") params.delete("view");
    else params.set("view", next);
    setSearchParams(params, { replace: true, state: location.state });
  }

  function setGroup(next: TaskGroup) {
    if (next === "diagnosis" && isDiagnosisView(activeView)) {
      setView(activeView);
      return;
    }
    setView(defaultViewForGroup(next));
  }

  function openFeedback() {
    const params = new URLSearchParams(searchParams);
    params.set("view", "quality");
    params.set("feedback", "new");
    setSearchParams(params, { replace: true, state: location.state });
    window.requestAnimationFrame(() => {
      document.getElementById("feedback")?.scrollIntoView({ block: "start" });
    });
  }

  function handleGroupKey(event: KeyboardEvent<HTMLButtonElement>, current: TaskGroup) {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const index = TASK_GROUP_ORDER.indexOf(current);
    const next =
      event.key === "Home"
        ? TASK_GROUP_ORDER[0]
        : event.key === "End"
          ? TASK_GROUP_ORDER[TASK_GROUP_ORDER.length - 1]
          : TASK_GROUP_ORDER[
              (index +
                (event.key === "ArrowRight" ? 1 : -1) +
                TASK_GROUP_ORDER.length) %
                TASK_GROUP_ORDER.length
            ];
    const nextView =
      next === "diagnosis" && isDiagnosisView(activeView)
        ? activeView
        : defaultViewForGroup(next);
    setView(nextView);
    window.requestAnimationFrame(() => {
      document.getElementById(`task-tab-${next}`)?.focus();
    });
  }

  function handleDiagnosisKey(
    event: KeyboardEvent<HTMLButtonElement>,
    current: DiagnosisView,
  ) {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const index = DIAGNOSIS_VIEWS.indexOf(current);
    const next =
      event.key === "Home"
        ? DIAGNOSIS_VIEWS[0]
        : event.key === "End"
          ? DIAGNOSIS_VIEWS[DIAGNOSIS_VIEWS.length - 1]
          : DIAGNOSIS_VIEWS[
              (index + (event.key === "ArrowRight" ? 1 : -1) + DIAGNOSIS_VIEWS.length) %
                DIAGNOSIS_VIEWS.length
            ];
    setView(next);
    window.requestAnimationFrame(() => {
      document.getElementById(`task-subtab-${next}`)?.focus();
    });
  }

  function downloadTask() {
    if (!task) return;
    const link = document.createElement("a");
    link.href = taskExportUrl(task.task_id, active);
    link.download = "";
    document.body.appendChild(link);
    link.click();
    link.remove();
  }

  async function control(kind: "pause" | "resume" | "cancel") {
    if (!task) return;
    setBusy(kind);
    setError("");
    setConfirmError("");
    try {
      const next =
        kind === "pause"
          ? await pauseTask(task.task_id)
          : kind === "resume"
            ? await resumeTask(task.task_id)
            : await cancelTask(task.task_id);
      applyTask(next);
      setDialog("");
      setNotice({
        tone: "success",
        text:
          kind === "pause"
            ? "暂停请求已受理，运行状态会随后更新。"
            : kind === "resume"
              ? "继续请求已受理，运行会从暂停点恢复。"
              : "取消请求已受理，已产生的部分结果保留。",
      });
    } catch (exc) {
      const message = exc instanceof Error ? exc.message : String(exc);
      if (kind === "cancel") setConfirmError(message);
      else setError(message);
    } finally {
      setBusy("");
    }
  }

  function openNewRun() {
    if (!task?.workbench?.can_start) return;
    setConfirmError("");
    setDialog("new-run");
  }

  async function startNewRun() {
    const context = task?.workbench;
    if (!context?.can_start) {
      setConfirmError(context?.blocked_reason ?? "当前不能新建运行。");
      return;
    }
    setBusy("new-run");
    setConfirmError("");
    try {
      const response = await startWorkbenchTask(context.node_id, {
        request_id: newStartRequestId(),
      });
      if (response.task) {
        setDialog("");
        void queryClient.invalidateQueries({ queryKey: ["tasks"] });
        void queryClient.invalidateQueries({ queryKey: ["workbench"] });
        navigate(`/tasks/${encodeURIComponent(response.task.task_id)}`);
        return;
      }
      if (response.build?.build_id) {
        setDialog("");
        void queryClient.invalidateQueries({ queryKey: ["builds"] });
        void queryClient.invalidateQueries({ queryKey: ["workbench"] });
        navigate(`/builds/${encodeURIComponent(response.build.build_id)}`);
        return;
      }
      setConfirmError("没有创建新运行；请检查任务配置和构建服务。");
    } catch (exc) {
      setConfirmError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy("");
    }
  }

  function openStopRewrite() {
    if (!task || stopRewriteBlockedReason || !rewriteSourceBuild) return;
    setStopRewriteRequestId(newStopRewriteRequestId());
    setStopRewriteError("");
    setStopRewriteStep("idle");
    setDialog("stop-rewrite");
    void buildsQuery.refetch();
  }

  async function runStopRewrite() {
    if (!task || !rewriteSourceBuild) return;
    const requestId = stopRewriteRequestId;
    const token = ++stopRewriteToken.current;
    setStopRewriteError("");
    setStopRewriteStep("cancelling");
    try {
      let current = task;
      if (task.state !== "CANCELLING") {
        try {
          current = await cancelTask(task.task_id);
        } catch (exc) {
          if (exc instanceof ApiError && exc.status === 409) {
            current = await getTask(task.task_id);
            if (!isTerminalTaskState(current.state)) throw exc;
          } else {
            throw exc;
          }
        }
        if (token !== stopRewriteToken.current) return;
        applyTask(current);
      }
      if (!isTerminalTaskState(current.state)) {
        const final = await waitForTaskTerminal({
          getTask: () => getTask(task.task_id),
        });
        if (token !== stopRewriteToken.current) return;
        applyTask(final);
      }
      if (token !== stopRewriteToken.current) return;
      setStopRewriteStep("rewriting");
      const response = await rewriteBuild(rewriteSourceBuild.build_id, requestId);
      if (token !== stopRewriteToken.current) return;
      setDialog("");
      void queryClient.invalidateQueries({ queryKey: ["builds"] });
      void queryClient.invalidateQueries({ queryKey: ["tasks"] });
      void queryClient.invalidateQueries({ queryKey: ["workbench"] });
      if (task.batch_id) {
        void queryClient.invalidateQueries({
          queryKey: ["batch", task.batch_id],
        });
      }
      navigate(`/builds/${encodeURIComponent(response.build.build_id)}`);
    } catch (exc) {
      if (token !== stopRewriteToken.current) return;
      setStopRewriteError(
        exc instanceof StopRewriteTimeoutError
          ? `${exc.message}；请稍后在构建记录中手动重写。`
          : exc instanceof Error
            ? exc.message
            : String(exc),
      );
    } finally {
      if (token === stopRewriteToken.current) setStopRewriteStep("idle");
    }
  }

  async function toggleArchive() {
    if (!task) return;
    setBusy("archive");
    setError("");
    try {
      const next = task.archived_at
        ? await restoreTask(task.task_id)
        : await archiveTask(task.task_id);
      applyTask(next);
      setNotice({
        tone: "success",
        text: task.archived_at
          ? "运行已恢复，重新出现在默认运行列表中。"
          : "运行已归档；结果和导出文件保留。",
      });
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy("");
    }
  }

  async function copyId() {
    if (!task) return;
    try {
      await copyText(task.task_id);
      setNotice({ tone: "success", text: "运行编号已复制。" });
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    }
  }

  if (taskQuery.isPending) return <DetailSkeleton />;

  if (!task) {
    return (
      <div className="space-y-6">
        <Link
          className="inline-flex items-center gap-1.5 text-sm font-medium text-ink-2 hover:text-ink"
          to={backHref}
          state={returnTo ? { listReturn: returnTo } : undefined}
        >
          <ArrowLeft size={15} aria-hidden="true" />
          返回{backLabel}
        </Link>
        <ErrorNotice
          title="读取运行详情失败"
          message={
            taskQuery.error instanceof Error
              ? taskQuery.error.message
              : "运行不存在或服务暂时不可用。"
          }
          onRetry={refresh}
        />
      </div>
    );
  }

  const isDiscovery = task.task_type === "discovery";
  const resultCount = isDiscovery
    ? (task.counts.discovered_urls ?? 0)
    : (task.counts.valid_products ?? 0);
  const summaryLabel = isDiscovery ? "发现网址" : "有效商品";
  const resultsDataUnavailable = taskResultsUnavailable(task);
  const terminal = task.state === "FINISHED" || task.state === "CANCELLED";
  const canStartNewRun = Boolean(task.workbench?.can_start) && !task.can_continue;
  const zeroResult = task.outcome === "COMPLETED" && resultCount === 0;
  const preferNewRun =
    terminal && canStartNewRun && (task.outcome === "FAILED" || zeroResult);

  const summary = (
    <section
      aria-label="运行概览"
      className="rounded-panel border border-line bg-surface px-4 py-3"
    >
      <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm leading-5 xl:grid-cols-4">
        <div className="flex min-w-0 flex-wrap gap-x-2">
          <dt className="font-semibold text-ink">{summaryLabel}</dt>
          <dd className="min-w-0 text-ink-2">
            {formatNumber(resultCount)}
            {resultsDataUnavailable ? (
              <span className="ml-1 text-ink-3">（历史）</span>
            ) : null}
          </dd>
        </div>
        <div className="flex min-w-0 flex-wrap gap-x-2">
          <dt className="font-semibold text-ink">失败／排除</dt>
          <dd className="min-w-0 text-ink-2">
            {formatNumber(task.counts.failed_products ?? 0)} /{" "}
            {formatNumber(task.counts.excluded_products ?? 0)}
          </dd>
        </div>
        <div className="flex min-w-0 flex-wrap gap-x-2">
          <dt className="font-semibold text-ink">覆盖</dt>
          <dd className="min-w-0 text-ink-2">{coverageLabel(task.coverage?.status)}</dd>
        </div>
        <div className="flex min-w-0 flex-wrap gap-x-2">
          <dt className="font-semibold text-ink">质量异常</dt>
          <dd className="min-w-0 text-ink-2">{formatNumber(quality.length)}</dd>
        </div>
      </dl>
    </section>
  );

  const primary =
    task.state === "RUNNING" || task.state === "PAUSING"
      ? { kind: "pause" as const, label: "暂停运行" }
      : task.state === "PAUSED"
        ? { kind: "resume" as const, label: "继续运行" }
        : task.state === "DRAFT" || task.state === "QUEUED"
          ? { kind: "cancel" as const, label: "取消运行" }
          : terminal && preferNewRun
            ? { kind: "new-run" as const, label: "新建运行" }
            : terminal
              ? {
                  kind: "export" as const,
                  label: resultsCleared ? "下载运行摘要" : "导出 ZIP",
                }
              : null;

  const moreGroups: RowActionItem[][] = [];
  if (primary?.kind !== "export") {
    moreGroups.push([
      {
        key: "export",
        label: resultsCleared ? "下载运行摘要" : active ? "导出部分结果" : "导出 ZIP",
        icon: <Download size={14} />,
        onSelect: downloadTask,
      },
    ]);
  }
  if (terminal && task.workbench && !canStartNewRun && !task.can_continue) {
    moreGroups.push([
      {
        key: "new-run-blocked",
        label: "新建运行",
        hint: task.workbench.blocked_reason ?? undefined,
        icon: <RotateCcw size={14} />,
        disabled: true,
        onSelect: () => undefined,
      },
    ]);
  }
  const controlActions: RowActionItem[] = [];
  if (task.state === "QUEUED") {
    controlActions.push({
      key: "pause",
      label: "暂停运行",
      icon: <Pause size={14} />,
      onSelect: () => void control("pause"),
    });
  }
  if (canStopRewrite) {
    controlActions.push({
      key: "stop-rewrite",
      label: "停止并重写规则…",
      icon: <RefreshCw size={14} />,
      disabled:
        Boolean(stopRewriteBlockedReason) ||
        Boolean(busy) ||
        stopRewriteStep !== "idle",
      hint: stopRewriteBlockedReason ?? "先取消运行，再全量重写",
      onSelect: () => openStopRewrite(),
    });
  }
  if (active && primary?.kind !== "cancel") {
    controlActions.push({
      key: "cancel",
      label: "取消运行…",
      icon: <Ban size={14} />,
      danger: true,
      onSelect: () => {
        setConfirmError("");
        setDialog("cancel");
      },
    });
  }
  controlActions.push({
    key: "copy",
    label: "复制运行编号",
    icon: <Copy size={14} />,
    onSelect: () => void copyId(),
  });
  controlActions.push({
    key: "archive",
    label: task.archived_at ? "恢复运行" : "归档运行",
    icon: task.archived_at ? <RotateCcw size={14} /> : <Archive size={14} />,
    onSelect: () => void toggleArchive(),
    disabled: Boolean(busy) || active,
    hint: active ? "运行中不能归档" : undefined,
  });
  controlActions.push({
    key: "cleanup",
    label: "清理数据…",
    icon: <Trash2 size={14} />,
    danger: true,
    onSelect: () => setCleanupOpen(true),
  });
  moreGroups.push(controlActions);

  // The result tab previews the valid product rows; failed items have their
  // own counters and entry, so they must not inflate the tab badge.
  const dataTabCount = isDiscovery
    ? formatNumber(resultCount)
    : formatNumber(task.counts.valid_products ?? 0);
  const tabCounts: Record<TaskView, string> = {
    data: resultsDataUnavailable ? "" : dataTabCount,
    quality: formatNumber(quality.length + (task.feedback?.open ?? 0)),
    analysis: "",
    requests: "",
    detail: "",
  };

  const noticeItems: Array<{
    key: string;
    tone: "warning" | "info";
    content: ReactNode;
  }> = [];
  if (resultsCleared) {
    noticeItems.push({
      key: "results-cleared",
      tone: "warning",
      content: (
        <>
          采集结果已清理：相关结果文件已移除，只保留运行摘要；
          {resultsDataUnavailable ? "上方统计为清理前结果；" : ""}
          导出只包含摘要。
        </>
      ),
    });
  }
  if (detailsCleared) {
    noticeItems.push({
      key: "details-cleared",
      tone: "info",
      content: (
        <>
          过程数据已清理：运行日志、工作项和请求记录不可用，这次运行也不能续采；采集结果和运行摘要仍保留。
        </>
      ),
    });
  }
  if (stale && activeVersion) {
    noticeItems.push({
      key: "stale-rule",
      tone: "warning",
      content: (
        <>
          站点规则已更新到{" "}
          <code className="font-mono text-xs">
            {task.rule?.rule_id ?? task.plan_id}@{activeVersion}
          </code>
          ，当前结果仍基于{" "}
          <code className="font-mono text-xs">
            {task.plan_id}@{task.plan_version}
          </code>
          。需要复跑后再判断新规则是否改善。
          {task.workbench?.node_id ? (
            <div className="mt-2">
              <Button
                size="sm"
                variant="secondary"
                onClick={() => setRuleDrawerTaskId(taskId)}
              >
                查看规则版本
              </Button>
            </div>
          ) : null}
        </>
      ),
    });
  }
  if (supersededDelivery && exportTaskId) {
    noticeItems.push({
      key: "superseded-delivery",
      tone: "info",
      content: (
        <>
          分组当前交付已切换到{" "}
          <Link
            className="font-medium text-accent underline"
            to={`/tasks/${encodeURIComponent(exportTaskId)}`}
          >
            {exportTaskId}
          </Link>
          {site?.delivery_task ? (
            <>
              {" "}
              ·{" "}
              <code className="font-mono text-xs">
                {site.delivery_task.plan_id}@{site.delivery_task.plan_version}
              </code>
              <span className="text-ink-3">
                {" "}
                · 结束 {formatTime(site.delivery_task.finished_at)}
              </span>
            </>
          ) : null}
          。此页保留旧运行和证据，不影响历史回查。
        </>
      ),
    });
  }
  const primaryNotice = noticeItems[0] ?? null;
  const secondaryNotices = noticeItems.slice(1);

  const stopRewriteSourceLabel = rewriteSourceBuild
    ? `${rewriteSourceBuild.build_id} · ${rewriteSourceBuild.rule?.rule_version ?? "版本未知"}`
    : "未选择";
  const stopRewriteDescription =
    stopRewriteStep === "cancelling"
      ? `正在停止运行 ${task.task_id}；取消请求已受理后会保留已产生的部分结果，等运行结束后再创建重写构建。`
      : stopRewriteStep === "rewriting"
        ? "运行已停止，正在创建重写构建；完成后会打开新构建详情。"
        : task.state === "CANCELLING"
          ? `运行 ${task.task_id} 已在停止中；会等运行结束后，以站点生效规则 ${activeVersion ?? "（未知版本）"} 为基线新建一次全量重写构建。已产生的部分结果保留；旧运行、旧规则和旧构建不会被删除。`
          : `会先取消运行 ${task.task_id}，再以站点生效规则 ${activeVersion ?? "（未知版本）"} 为基线新建一次全量重写构建。取消是终态，已产生的部分结果保留；旧运行、旧规则和旧构建不会被删除。`;
  const stopRewriteConsequence =
    stopRewriteStep === "cancelling"
      ? "正在等待取消完成… 运行结束后才会创建重写构建。"
      : stopRewriteStep === "rewriting"
        ? "正在创建重写构建… 不会自动激活候选，也不会自动创建新运行。"
        : `源构建：${stopRewriteSourceLabel}。重写会重新分析站点入口，可能改变发现源和范围；市场和币种保持不变。会产生模型调用和费用；新候选仍需验证和激活，不会自动开始采集。`;

  const qualityContent = (
    <>
      <FeedbackPanel
        key={newFeedback ? "new" : "list"}
        task={task}
        deliveryTaskId={site?.delivery_task_id ?? null}
        initialOpen={newFeedback}
      />
      {isDiscovery ? (
        <section className="rounded-panel border border-line bg-surface px-4 py-4 sm:px-5">
          <p className="text-xs leading-5 text-ink-3">
            网址发现运行不产生商品质量异常；如果发现问题，请在结果验收中记录访问或范围问题。
          </p>
        </section>
      ) : (
        <QualityExceptionsSection exceptions={quality} taskId={task.task_id} />
      )}
    </>
  );

  const dataContent = (
    <>
      {!isDiscovery && !failedOnly ? (
        <TaskCsvPreview
          taskId={task.task_id}
          live={active}
          cleared={resultsDataUnavailable}
        />
      ) : null}
      {failedOnly ? (
        <Link className="text-sm text-accent underline" to="?view=data">
          返回数据明细
        </Link>
      ) : null}
      {isDiscovery || failedOnly ? (
        <TaskItemsSection
          key={String(failedOnly)}
          taskId={task.task_id}
          taskActive={active}
          failedOnly={failedOnly}
        />
      ) : null}
    </>
  );

  const detailContent = (
    <>
      <section className="rounded-panel border border-line bg-surface">
        <div className="border-b border-line px-4 py-4 sm:px-5">
          <h2 className="text-[17px] leading-6 font-semibold text-ink">技术明细</h2>
          <p className="mt-0.5 text-xs leading-5 text-ink-3">
            状态、规则、构建来源和站点；低频技术信息不占结果首屏。
          </p>
        </div>
        <dl className="grid grid-cols-1 gap-x-6 px-4 py-2 sm:grid-cols-2 sm:px-5">
          <Fact label="运行编号">
            <code className="break-all font-mono text-[11px]">{task.task_id}</code>
          </Fact>
          <Fact label="类型">{taskTypeLabel(task.task_type)}</Fact>
          <Fact label="结果规则">
            <code className="font-mono text-[11px]">
              {task.plan_id}@{task.plan_version}
            </code>
          </Fact>
          <Fact label="站点当前规则">
            {activeVersion ? (
              <span>
                <code className="font-mono text-[11px]">
                  {task.rule?.rule_id ?? task.plan_id}@{activeVersion}
                </code>
                <span className="ml-1 text-ink-3">
                  {stale ? "（新于结果）" : "（与结果一致）"}
                </span>
              </span>
            ) : (
              "—"
            )}
          </Fact>
          <Fact label="构建来源">
            {relatedBuild ? (
              <span>
                <Link
                  className="font-medium text-accent hover:underline"
                  to={`/builds/${encodeURIComponent(relatedBuild.build_id)}?view=logs`}
                >
                  {relatedBuild.build_id}
                </Link>
                <span className="ml-1 text-ink-3">
                  {relatedBuildMatchesRule ? "（与结果规则一致）" : "（站点最近构建）"}
                </span>
              </span>
            ) : buildsQuery.isPending ? (
              "读取中…"
            ) : (
              "未找到关联构建"
            )}
          </Fact>
          <Fact label="市场">{task.market || "—"}</Fact>
          <Fact label="站点">{task.site_key || "—"}</Fact>
          <Fact label="停止原因">{stopReasonLabel(task.stop_reason)}</Fact>
          <Fact label="更新方式">
            {active ? (stream.connected ? "实时更新" : "轮询更新") : "已结束"}
          </Fact>
          <Fact label="创建">
            <span className="tabular">{formatTime(task.created_at)}</span>
          </Fact>
          <Fact label="开始">
            <span className="tabular">{formatTime(task.started_at)}</span>
          </Fact>
          <Fact label="结束">
            <span className="tabular">{formatTime(task.finished_at)}</span>
          </Fact>
          <Fact label="更新">
            <span className="tabular">{formatTime(task.updated_at)}</span>
          </Fact>
        </dl>
      </section>

      {task.content_audit &&
      ((task.content_audit.products_checked ?? 0) > 0 ||
        (task.content_audit.description_gaps ?? 0) > 0) ? (
        <section className="rounded-panel border border-line bg-surface">
          <div className="border-b border-line px-4 py-4 sm:px-5">
            <h2 className="text-[17px] leading-6 font-semibold text-ink">内容完整度</h2>
            <p className="mt-0.5 text-xs leading-5 text-ink-3">
              主机按样本检查描述缺口；品牌等可空字段不计入质量异常。
            </p>
          </div>
          <dl className="grid grid-cols-1 gap-x-6 px-4 py-2 sm:grid-cols-2 sm:px-5">
            <Fact label="检查商品">
              <span className="tabular">
                {formatNumber(task.content_audit.products_checked ?? 0)}
              </span>
            </Fact>
            <Fact label="描述缺口">
              <span className="tabular">
                {formatNumber(task.content_audit.description_gaps ?? 0)}
              </span>
            </Fact>
            {task.content_audit.samples?.length ? (
              <Fact label="缺口样本">
                <ul className="space-y-1">
                  {task.content_audit.samples.slice(0, 5).map((sample) => (
                    <li key={sample.source_url} className="break-all">
                      <PagePreviewLink
                        className="text-accent hover:underline"
                        href={sample.source_url}
                        taskId={task.task_id}
                      >
                        {sample.source_url}
                      </PagePreviewLink>
                      <span className="text-ink-3">
                        {" "}
                        · {sample.missing_blocks.join("、")}
                      </span>
                    </li>
                  ))}
                </ul>
              </Fact>
            ) : null}
          </dl>
        </section>
      ) : null}
    </>
  );

  const analysisContent = (
    <Suspense
      fallback={
        <div
          className="h-[420px] animate-pulse rounded-panel border border-line bg-surface"
          aria-busy="true"
        >
          <span className="sr-only" role="status">
            正在加载运行分析…
          </span>
        </div>
      }
    >
      <RunAnalysisPanel task={task} />
    </Suspense>
  );

  const requestsContent = (
    <TaskRequestLogSection taskId={task.task_id} taskState={task.state} />
  );

  return (
    <div className="space-y-6">
      <header className="rounded-panel border border-line bg-surface px-4 py-5 sm:px-6">
        <div className="flex items-center justify-between gap-4">
          <Link
            className="inline-flex items-center gap-1.5 text-sm font-medium text-ink-2 hover:text-ink"
            to={backHref}
            state={returnTo ? { listReturn: returnTo } : undefined}
          >
            <ArrowLeft size={15} aria-hidden="true" />
            返回{backLabel}
          </Link>
          <span className="min-w-0 truncate font-mono text-[11px] text-ink-3">
            {task.task_id}
          </span>
        </div>

        <div className="mt-3 flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between lg:gap-8">
          <div className="min-w-0 flex-1">
            <p className="mb-1 text-xs font-medium tracking-[0.04em] text-ink-3">
              运行详情
            </p>
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-[24px] leading-8 font-semibold tracking-[-0.02em] break-words text-ink sm:text-[28px] sm:leading-9">
                {siteLabel}
              </h1>
              <Badge tone={taskStateTone(task.state)} dot={false}>
                {taskStateLabel(task.state)}
              </Badge>
              {task.outcome ? (
                <Badge
                  tone={
                    task.outcome === "COMPLETED"
                      ? "success"
                      : task.outcome === "CANCELLED"
                        ? "neutral"
                        : "warning"
                  }
                  dot={false}
                >
                  {outcomeLabel(task.outcome)}
                </Badge>
              ) : null}
              {task.stop_detail_code ? (
                <span title={task.stop_detail_code}>
                  <Badge
                    tone={
                      task.stop_detail_code === "language_mismatch"
                        ? "warning"
                        : "danger"
                    }
                    dot={false}
                  >
                    {stopDetailCodeLabel(task.stop_detail_code)}
                  </Badge>
                </span>
              ) : null}
              <Badge tone="neutral" dot={false}>
                {taskTypeLabel(task.task_type)}
              </Badge>
              {task.archived_at ? (
                <Badge tone="neutral" dot={false}>
                  已归档
                </Badge>
              ) : null}
              {currentDelivery ? (
                <Badge tone="success" dot={false}>
                  当前交付
                </Badge>
              ) : null}
              {supersededDelivery ? (
                <Badge tone="neutral" dot={false}>
                  非当前交付
                </Badge>
              ) : null}
              {stale && activeVersion ? (
                <span
                  title={`站点当前规则 ${task.rule?.rule_id ?? task.plan_id}@${activeVersion}`}
                >
                  <Badge tone="warning" dot={false}>
                    结果基于旧规则
                  </Badge>
                </span>
              ) : null}
            </div>
            <p className="mt-1 max-w-3xl text-sm leading-6 text-ink-2">
              {task.stop_detail_code ? null : `${stopReasonLabel(task.stop_reason)} · `}
              规则版本{" "}
              <code className="font-mono text-[11px]">{task.plan_version}</code>
            </p>
            {stopDetailText || task.recovery_state || evidenceText ? (
              <p className="mt-1 text-xs text-ink-3">
                {[taskRecoveryLabel(task.recovery_state), stopDetailText, evidenceText]
                  .filter(Boolean)
                  .join(" · ")}
              </p>
            ) : null}
            <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-3">
              <span>更新 {formatTime(task.updated_at)}</span>
              {active ? (
                <span title={stream.error || undefined}>
                  {stream.connected ? "实时更新" : "轮询更新"}
                </span>
              ) : null}
            </div>
            {task.workbench?.node_id ? (
              <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
                <Link
                  className="font-medium text-accent hover:underline"
                  to={`/workbench/tasks/${encodeURIComponent(task.workbench.node_id)}`}
                >
                  任务详情
                </Link>
                <span className="text-line-strong" aria-hidden="true">
                  ·
                </span>
                <button
                  type="button"
                  className="font-medium text-accent hover:underline"
                  onClick={() => setRuleDrawerTaskId(taskId)}
                >
                  规则版本
                </button>
              </div>
            ) : null}
          </div>

          <div className="flex w-full flex-wrap items-center gap-2 lg:w-auto lg:shrink-0 lg:justify-end">
            {terminal && canStartNewRun && primary?.kind !== "new-run" ? (
              <Button onClick={openNewRun} disabled={Boolean(busy)}>
                <RotateCcw size={14} aria-hidden="true" />
                新建运行
              </Button>
            ) : null}
            {primary ? (
              <Button
                variant={
                  primary.kind === "cancel"
                    ? "danger"
                    : task.can_continue || task.outcome === "PARTIAL"
                      ? "secondary"
                      : "primary"
                }
                onClick={
                  primary.kind === "export"
                    ? downloadTask
                    : primary.kind === "cancel"
                      ? () => {
                          setConfirmError("");
                          setDialog("cancel");
                        }
                      : primary.kind === "new-run"
                        ? openNewRun
                        : () => void control(primary.kind)
                }
                disabled={
                  Boolean(busy) ||
                  (primary.kind === "export" &&
                    task.recovery_state === "EXPORT_PENDING")
                }
              >
                {primary.kind === "pause" ? (
                  <Pause size={14} aria-hidden="true" />
                ) : primary.kind === "resume" ? (
                  <Play size={14} aria-hidden="true" />
                ) : primary.kind === "cancel" ? (
                  <Ban size={14} aria-hidden="true" />
                ) : primary.kind === "new-run" ? (
                  <RotateCcw size={14} aria-hidden="true" />
                ) : (
                  <Download size={14} aria-hidden="true" />
                )}
                {busy && primary.kind !== "export" ? "处理中…" : primary.label}
              </Button>
            ) : null}
            <RowActionsMenu
              label="更多运行操作"
              groups={moreGroups}
              busy={busy === "archive"}
              trigger={
                <Button aria-label="更多运行操作">
                  <MoreHorizontal size={16} aria-hidden="true" />
                  更多
                </Button>
              }
            />
            <Button onClick={refresh} disabled={refreshing}>
              <RefreshCw
                className={refreshing ? "animate-spin" : undefined}
                size={14}
                aria-hidden="true"
              />
              刷新
            </Button>
          </div>
        </div>
      </header>

      {primaryNotice ? (
        <div
          className={cn(
            "rounded-panel border px-4 py-3 text-sm leading-6",
            primaryNotice.tone === "warning"
              ? "border-warning/25 bg-warning-soft text-warning"
              : "border-line bg-surface-muted text-ink-2",
          )}
          role="status"
        >
          {primaryNotice.content}
        </div>
      ) : null}

      {secondaryNotices.length ? (
        <details className="rounded-panel border border-line bg-surface px-4 py-3 text-sm leading-6 text-ink-2">
          <summary className="cursor-pointer text-xs font-medium text-ink-2">
            其他提示（{secondaryNotices.length}）
          </summary>
          <div className="mt-2 space-y-2">
            {secondaryNotices.map((item) => (
              <div
                key={item.key}
                className={cn(
                  "rounded-control border px-3 py-2",
                  item.tone === "warning"
                    ? "border-warning/20 bg-warning-soft text-warning"
                    : "border-line bg-surface-muted text-ink-2",
                )}
              >
                {item.content}
              </div>
            ))}
          </div>
        </details>
      ) : null}

      {summary}

      <TaskNextActions task={task} onRecordIssue={openFeedback} />

      {notice ? (
        <div
          className={cn(
            "flex items-start justify-between gap-4 rounded-panel border px-4 py-3",
            notice.tone === "success"
              ? "border-success/25 bg-success-soft"
              : "border-warning/25 bg-warning-soft",
          )}
          role="status"
        >
          <p
            className={cn(
              "text-sm leading-6",
              notice.tone === "success" ? "text-success" : "text-warning",
            )}
          >
            {notice.text}
          </p>
          <button
            type="button"
            className="flex h-6 w-6 shrink-0 items-center justify-center rounded-control text-ink-3 hover:bg-surface/60 hover:text-ink"
            aria-label="关闭提示"
            onClick={() => setNotice(null)}
          >
            <X size={14} aria-hidden="true" />
          </button>
        </div>
      ) : null}

      {error ? <ErrorNotice title="操作失败" message={error} compact /> : null}

      <div className="sm:hidden">
        <label className="sr-only" htmlFor="task-view-select">
          切换运行视图
        </label>
        <select
          id="task-view-select"
          className="h-9 w-full rounded-control border border-line-strong bg-surface px-3 text-sm text-ink"
          value={activeView}
          onChange={(event) => setView(event.target.value as TaskView)}
        >
          <optgroup label="结果">
            <option value="data">
              {TASK_VIEW_LABELS.data}
              {resultsDataUnavailable
                ? "（已清理）"
                : tabCounts.data && tabCounts.data !== "0"
                  ? `（${tabCounts.data}）`
                  : ""}
            </option>
          </optgroup>
          <optgroup label="验收">
            <option value="quality">
              {TASK_VIEW_LABELS.quality}
              {tabCounts.quality && tabCounts.quality !== "0"
                ? `（${tabCounts.quality}）`
                : ""}
            </option>
          </optgroup>
          <optgroup label="诊断">
            {DIAGNOSIS_VIEWS.map((view) => (
              <option key={view} value={view}>
                {DIAGNOSIS_LABELS[view]}
              </option>
            ))}
          </optgroup>
        </select>
      </div>

      <div
        className="hidden gap-1 overflow-x-auto border-b border-line sm:flex"
        role="tablist"
        aria-label="运行视图"
      >
        {TASK_GROUP_ORDER.map((group) => {
          const selected = activeGroup === group;
          const count =
            group === "result"
              ? tabCounts.data
              : group === "quality"
                ? tabCounts.quality
                : "";
          const clearedBadge = group === "result" && resultsDataUnavailable;
          return (
            <button
              key={group}
              id={`task-tab-${group}`}
              type="button"
              role="tab"
              aria-selected={selected}
              aria-controls={`task-panel-${group}`}
              tabIndex={selected ? 0 : -1}
              className={cn(
                "flex shrink-0 items-center gap-1.5 border-b-2 px-3 py-2 text-sm font-semibold transition-colors",
                selected
                  ? "border-accent text-accent"
                  : "border-transparent text-ink-2 hover:text-ink",
              )}
              onClick={() => setGroup(group)}
              onKeyDown={(event) => handleGroupKey(event, group)}
            >
              {TASK_GROUP_LABELS[group]}
              {clearedBadge ? (
                <span className="rounded-full bg-surface-sunken px-1.5 text-[10px] leading-[18px] text-ink-3">
                  已清理
                </span>
              ) : count && count !== "0" ? (
                <span className="rounded-full bg-surface-sunken px-1.5 text-[10px] leading-[18px] text-ink-3">
                  {count}
                </span>
              ) : null}
            </button>
          );
        })}
      </div>

      <section
        id={`task-panel-${activeGroup}`}
        role="tabpanel"
        aria-labelledby={`task-tab-${activeGroup}`}
        tabIndex={0}
        className="space-y-5"
      >
        {activeGroup === "result" ? dataContent : null}
        {activeGroup === "quality" ? qualityContent : null}
        {activeGroup === "diagnosis" ? (
          <>
            <div
              className="hidden gap-1 overflow-x-auto border-b border-line sm:flex"
              role="tablist"
              aria-label="诊断视图"
            >
              {DIAGNOSIS_VIEWS.map((view) => {
                const selected = diagnosisView === view;
                return (
                  <button
                    key={view}
                    id={`task-subtab-${view}`}
                    type="button"
                    role="tab"
                    aria-selected={selected}
                    aria-controls={`task-subpanel-${view}`}
                    tabIndex={selected ? 0 : -1}
                    className={cn(
                      "flex shrink-0 items-center gap-1.5 border-b-2 px-3 py-2 text-xs font-semibold transition-colors",
                      selected
                        ? "border-accent text-accent"
                        : "border-transparent text-ink-2 hover:text-ink",
                    )}
                    onClick={() => setView(view)}
                    onKeyDown={(event) => handleDiagnosisKey(event, view)}
                  >
                    {DIAGNOSIS_LABELS[view]}
                  </button>
                );
              })}
            </div>
            <section
              id={`task-subpanel-${diagnosisView}`}
              role="tabpanel"
              aria-labelledby={`task-subtab-${diagnosisView}`}
              tabIndex={0}
              className="space-y-5"
            >
              {diagnosisView === "analysis" ? analysisContent : null}
              {diagnosisView === "requests" ? requestsContent : null}
              {diagnosisView === "detail" ? detailContent : null}
            </section>
          </>
        ) : null}
      </section>

      <ConfirmBatchActionDialog
        open={dialog === "new-run"}
        title="按任务配置再次采集？"
        description={
          task.workbench
            ? `将使用任务「${task.workbench.name}」的当前规则 ${task.workbench.definition.rule_id}@${task.workbench.definition.rule_version} 新建一次采集。旧运行和结果保留。`
            : "将按任务配置再次采集；旧运行和结果保留。"
        }
        consequence={
          task.workbench?.sample_url
            ? "新运行是完整运行，不会沿用这次样本 URL；使用任务的当前配置和默认预算，完成后可在任务树和最近运行中查看。"
            : "新运行使用任务的当前配置和默认预算；规则版本或限额与本次运行不同时，以任务当前值为准。"
        }
        confirmLabel="新建运行"
        tone="warning"
        busy={busy === "new-run"}
        error={confirmError}
        onOpenChange={(next) => {
          if (!next && busy !== "new-run") setDialog("");
        }}
        onConfirm={() => void startNewRun()}
      />

      <ConfirmBatchActionDialog
        open={dialog === "stop-rewrite"}
        title="停止运行并重写规则？"
        description={stopRewriteDescription}
        consequence={stopRewriteConsequence}
        confirmLabel="停止并重写"
        tone="warning"
        busy={stopRewriteStep !== "idle"}
        error={stopRewriteError}
        onOpenChange={(next) => {
          if (!next && stopRewriteStep === "idle") {
            stopRewriteToken.current += 1;
            setStopRewriteError("");
            setDialog("");
          }
        }}
        onConfirm={() => void runStopRewrite()}
      />

      <ConfirmBatchActionDialog
        open={dialog === "cancel"}
        title="取消这次运行？"
        description="取消是终态：排队或正在进行的运行会停止，已产生的部分结果保留，可继续导出。暂停不是取消，暂停后仍然不能启动规则修复。"
        consequence="取消后可以记录意见并发起修复；新规则激活后需要创建新的运行，旧运行保留为历史结果。"
        confirmLabel="确认取消运行"
        tone="danger"
        busy={busy === "cancel"}
        error={confirmError}
        onOpenChange={(next) => {
          if (!next) setDialog("");
        }}
        onConfirm={() => void control("cancel")}
      />

      {cleanupOpen ? (
        <WorkbenchCleanupDialog
          key={task?.task_id ?? "cleanup"}
          open
          target={
            task
              ? {
                  kind: "run",
                  taskId: task.task_id,
                  name: task.workbench?.name ?? task.site_key ?? task.task_id,
                }
              : null
          }
          onOpenChange={setCleanupOpen}
          onCompleted={(message: string, outcome: WorkbenchCleanupOutcome) => {
            if (outcome.deleted) {
              navigate("/workbench");
              return;
            }
            setNotice({ tone: "success", text: message });
            void queryClient.invalidateQueries({ queryKey: ["task", taskId] });
            void queryClient.invalidateQueries({ queryKey: ["tasks"] });
            void queryClient.invalidateQueries({ queryKey: ["workbench"] });
            void queryClient.invalidateQueries({ queryKey: ["feedback"] });
            void queryClient.invalidateQueries({ queryKey: ["task-csv", taskId] });
            void queryClient.invalidateQueries({ queryKey: ["task-items", taskId] });
            void queryClient.invalidateQueries({
              queryKey: ["task-requests", taskId],
            });
            void queryClient.invalidateQueries({
              queryKey: ["task-analysis", taskId],
            });
            void queryClient.invalidateQueries({
              queryKey: ["task-feedback", taskId],
            });
          }}
        />
      ) : null}

      <WorkbenchRuleDrawer
        key={`${taskId}:${ruleNode?.node_id ?? "none"}`}
        open={ruleDrawerOpen}
        node={ruleNode}
        readOnly={readOnly}
        onClose={() => setRuleDrawerTaskId(null)}
        onChanged={() => {
          void queryClient.invalidateQueries({ queryKey: ["task", taskId] });
          void queryClient.invalidateQueries({ queryKey: ["tasks"] });
          void queryClient.invalidateQueries({ queryKey: ["builds"] });
        }}
      />
    </div>
  );
}
