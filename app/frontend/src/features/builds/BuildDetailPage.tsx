import { useEffect, useState, type KeyboardEvent, type ReactNode } from "react";
import {
  Link,
  useLocation,
  useNavigate,
  useParams,
  useSearchParams,
} from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  Copy,
  Download,
  ExternalLink,
  FileText,
  MoreHorizontal,
  Pause,
  Play,
  RefreshCw,
  RotateCcw,
  Send,
  ShieldAlert,
  Square,
} from "lucide-react";
import {
  cancelBuild,
  continueBuild,
  getBuild,
  getBuildConfig,
  getBuildMessages,
  getBuildSessionLink,
  interjectBuild,
  pauseBuild,
  replyBuildDependency,
  replyBuildPermission,
  resumeBuild,
  rerunFeedback,
  rebuildBuild,
  stopBuild,
  repairCandidateBuild,
  rewriteBuild,
  buildHarnessLogUrl,
  buildTraceUrl,
  diagnosticsUrl,
  type BuildMessages,
  type BuildRepair,
  type BuildResponse,
  type BuildStatus,
} from "../../lib/api";
import {
  buildStateLabel,
  buildTone,
  buildOutcomeLabel,
  formatNumber,
  formatTime,
} from "../../lib/format";
import { cn } from "../../lib/cn";
import { useManualRefresh } from "../../lib/liveRefresh";
import { readListReturn } from "../../lib/listReturn";
import {
  buildIsActive,
  buildServiceBlockReason,
  validationActivationBlockedReason,
} from "../sites/site";
import {
  buildDisplayName,
  buildEventText,
  buildEventTone,
  buildModeLabel,
  buildModelLabel,
  formatBytes,
  permissionItems,
  visibleBuildEvents,
} from "../sites/build";
import { AgentActivityTabs } from "../activity/AgentActivityTabs";
import { LazyAgentConversation } from "../activity/LazyAgentConversation";
import { useBuildStream } from "../sites/useBuildStream";
import { BuildEfficiencyCard } from "./BuildEfficiencyCard";
import { RuleCandidateCard } from "../rules/RuleCandidateCard";
import { RuleEvidence } from "../rules/RuleEvidence";
import { RuleSourceViewer } from "../rules/RuleSourceViewer";
import { feedbackStatusLabel, feedbackStatusTone } from "../tasks/task";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { InlineNotice } from "../../components/ui/InlineNotice";

import { RowActionsMenu, type RowActionItem } from "../../components/ui/DropdownMenu";
import { ConfirmActionDialog } from "../../components/ui/ConfirmActionDialog";

const INTERRUPTED_CONTINUE_MESSAGE =
  "服务重启后继续：请先检查工作区和已有产物，从中断处完成剩余工作；不要重复已完成的抓取或覆盖已写好的规则。";

function rerunRequestId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return `fb-rerun-${crypto.randomUUID()}`;
  }
  return `fb-rerun-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function rebuildRequestId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return `build-rebuild-${crypto.randomUUID()}`;
  }
  return `build-rebuild-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function rewriteRequestId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return `build-rewrite-${crypto.randomUUID()}`;
  }
  return `build-rewrite-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function candidateRepairRequestId(): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return `build-candidate-repair-${crypto.randomUUID()}`;
  }
  return `build-candidate-repair-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

const BUILD_VIEWS = ["status", "evidence", "repairs", "logs"] as const;
type BuildView = (typeof BUILD_VIEWS)[number];

const BUILD_VIEW_LABELS: Record<BuildView, string> = {
  status: "构建状态",
  evidence: "验证证据",
  repairs: "修复轮次",
  logs: "Agent 活动",
};

function parseBuildView(value: string | null): BuildView {
  return BUILD_VIEWS.find((item) => item === value) ?? "status";
}

function validationLabel(build: BuildStatus): string {
  if (build.validation?.status === "PASSED") return "通过";
  if (build.validation?.status === "FAILED") return "失败";
  if (build.validation?.status === "INCOMPLETE") return "证据不完整";
  if (build.state === "VALIDATING") return "验证中";
  if (buildIsActive(build)) return "等待中";
  return "—";
}

function BuildFact({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[88px_minmax(0,1fr)] gap-3 px-4 py-2.5">
      <dt className="text-xs text-ink-3">{label}</dt>
      <dd className="min-w-0 text-xs leading-5 text-ink-2 [overflow-wrap:anywhere]">
        {children}
      </dd>
    </div>
  );
}

function newBuildRequest(prefix: string): string {
  const random =
    typeof crypto !== "undefined" && "randomUUID" in crypto
      ? crypto.randomUUID()
      : `${Date.now()}-${Math.random().toString(16).slice(2)}`;
  return `${prefix}-${random}`;
}

function repairTime(repair: BuildRepair): string {
  const started = repair.started_at ? formatTime(repair.started_at) : "";
  const finished = repair.finished_at ? formatTime(repair.finished_at) : "";
  if (started && finished) return `${started} → ${finished}`;
  return started || finished || "时间未知";
}

function repairValidationSummary(repair: BuildRepair): string {
  const validation =
    repair.validation && typeof repair.validation === "object"
      ? (repair.validation as Record<string, unknown>)
      : null;
  if (!validation) return "";
  const parts: string[] = [];
  const valid = Number(validation.valid_products ?? 0);
  const failed = Number(validation.failed_products ?? 0);
  if (valid) parts.push(`有效 ${valid}`);
  if (failed) parts.push(`失败 ${failed}`);
  const detail = String(validation.stop_detail || "").trim();
  if (detail) parts.push(detail);
  return parts.join(" · ");
}

function RepairHistory({ repairs }: { repairs: BuildRepair[] }) {
  if (!repairs.length) {
    return (
      <p className="text-xs leading-5 text-ink-3">
        本次会话没有触发自动修复；主机验证失败后才会出现修复轮次。
      </p>
    );
  }
  return (
    <ol className="space-y-2">
      {[...repairs].reverse().map((repair, index) => {
        const resolved = Boolean(repair.resolved);
        const running = !repair.finished_at;
        const summary = repairValidationSummary(repair);
        return (
          <li
            key={`${repair.round}-${index}`}
            className="rounded-control border border-line bg-surface-muted px-3 py-2.5"
          >
            <div className="flex flex-wrap items-center gap-2">
              <span className="text-sm font-semibold text-ink">
                第 {repair.round} 轮
              </span>
              <Badge
                tone={running ? "warning" : resolved ? "success" : "neutral"}
                dot={false}
              >
                {running ? "进行中" : resolved ? "已解决" : "未解决"}
              </Badge>
              <span className="text-[11px] text-ink-3">{repairTime(repair)}</span>
            </div>
            {repair.error ? (
              <p className="mt-1 text-xs leading-5 text-ink-2">{repair.error}</p>
            ) : null}
            {summary ? (
              <p className="mt-1 font-mono text-[11px] leading-5 text-ink-3">
                {summary}
              </p>
            ) : null}
            {typeof repair.start_error === "string" && repair.start_error ? (
              <p className="mt-1 text-xs leading-5 text-danger">
                继续会话失败：{repair.start_error}
              </p>
            ) : null}
          </li>
        );
      })}
    </ol>
  );
}

interface LinkedFeedbackCardProps {
  build: BuildStatus;
  busy: boolean;
  error: string;
  notice: string;
  onRerun: () => void;
}

function LinkedFeedbackCard({
  build,
  busy,
  error,
  notice,
  onRerun,
}: LinkedFeedbackCardProps) {
  const feedbacks = build.feedbacks ?? [];
  if (!feedbacks.length) return null;
  const awaiting = feedbacks.filter((item) => item.status === "AWAITING_RERUN");
  const rerunTaskId =
    feedbacks.find((item) => item.rerun_task_id)?.rerun_task_id ?? null;
  const closed = feedbacks.every((item) =>
    ["RESOLVED", "WONTFIX"].includes(item.status),
  );
  return (
    <section className="rounded-panel border border-line bg-surface">
      <div className="border-b border-line px-4 py-4 sm:px-5">
        <h2 className="text-[17px] leading-6 font-semibold text-ink">关联反馈</h2>
        <p className="mt-0.5 text-xs leading-5 text-ink-3">
          本次构建关联 {feedbacks.length} 条反馈；激活后创建一次复跑，结果用于逐条验收。
        </p>
      </div>
      <ul className="divide-y divide-line">
        {feedbacks.map((item) => (
          <li key={item.feedback_id} className="space-y-1.5 px-4 py-3 sm:px-5">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={feedbackStatusTone(item.status)} dot={false}>
                {feedbackStatusLabel(item.status)}
              </Badge>
              <Link
                className="text-sm font-medium text-accent hover:underline"
                to={`/tasks/${encodeURIComponent(
                  item.task_id,
                )}?view=quality&feedback=${encodeURIComponent(item.feedback_id)}`}
              >
                查看原反馈
              </Link>
              <span className="font-mono text-[11px] text-ink-3">
                {item.feedback_id} · {item.task_id}
              </span>
            </div>
            <p className="text-sm leading-6 text-ink">{item.expectation}</p>
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap items-center gap-2 border-t border-line px-4 py-3 sm:px-5">
        {awaiting.length ? (
          <Button size="sm" variant="primary" onClick={onRerun} disabled={busy}>
            {busy ? "创建中…" : `创建复跑（覆盖 ${awaiting.length} 条反馈）`}
          </Button>
        ) : rerunTaskId ? (
          <Link
            className="text-sm font-medium text-accent underline"
            to={`/tasks/${encodeURIComponent(rerunTaskId)}`}
          >
            查看复跑运行
          </Link>
        ) : (
          <span className="text-xs text-ink-3">
            {closed ? "本次关联反馈已关闭。" : "激活候选后可以创建复跑。"}
          </span>
        )}
        {awaiting.length ? (
          <span className="text-xs leading-5 text-ink-3">
            会创建一个新运行，使用当前生效规则；旧运行和结果保留。
          </span>
        ) : rerunTaskId ? (
          <span className="text-xs leading-5 text-ink-3">
            复跑完成后，可在各反馈卡逐条采用结果。
          </span>
        ) : null}
      </div>
      {error ? (
        <div className="px-4 pb-3 sm:px-5">
          <ErrorNotice title="创建复跑失败" message={error} compact />
        </div>
      ) : null}
      {notice ? (
        <p className="mx-4 mb-3 rounded-control border border-success/20 bg-success-soft px-3 py-2 text-xs leading-5 text-success">
          {notice}
        </p>
      ) : null}
    </section>
  );
}

export function BuildDetailPage() {
  const { buildId = "" } = useParams<{ buildId: string }>();
  const location = useLocation();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const activeView = parseBuildView(searchParams.get("view"));
  const returnTo = readListReturn(location.state);
  const backHref = returnTo?.href ?? "/builds";
  const backLabel = returnTo?.label ?? "构建记录";
  const backLink = (
    <Link
      className="inline-flex items-center gap-1.5 text-sm font-medium text-ink-2 hover:text-ink"
      to={backHref}
      state={returnTo ? { listReturn: returnTo } : undefined}
    >
      <ArrowLeft size={15} aria-hidden="true" />
      返回{backLabel}
    </Link>
  );
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [confirmCancel, setConfirmCancel] = useState(false);
  const [confirmError, setConfirmError] = useState("");
  const [confirmStop, setConfirmStop] = useState(false);
  const [confirmStopError, setConfirmStopError] = useState("");
  const [confirmRebuild, setConfirmRebuild] = useState(false);
  const [rebuildBusy, setRebuildBusy] = useState(false);
  const [rebuildError, setRebuildError] = useState("");
  const [confirmRewrite, setConfirmRewrite] = useState(false);
  const [rewriteBusy, setRewriteBusy] = useState(false);
  const [rewriteError, setRewriteError] = useState("");
  const [confirmCandidateRepair, setConfirmCandidateRepair] = useState(false);
  const [candidateRepairBusy, setCandidateRepairBusy] = useState(false);
  const [candidateRepairError, setCandidateRepairError] = useState("");
  const [confirmForkRepair, setConfirmForkRepair] = useState(false);
  const [forkRepairBusy, setForkRepairBusy] = useState(false);
  const [forkRepairError, setForkRepairError] = useState("");
  const [continueDraft, setContinueDraft] = useState("");
  const [continueBusy, setContinueBusy] = useState(false);
  const [confirmRerun, setConfirmRerun] = useState(false);
  const [rerunBusy, setRerunBusy] = useState(false);
  const [rerunError, setRerunError] = useState("");
  const [rerunNotice, setRerunNotice] = useState("");
  const { refreshing, runRefresh } = useManualRefresh();

  const buildQuery = useQuery({
    queryKey: ["build", buildId],
    queryFn: ({ signal }) => getBuild(buildId, signal),
    enabled: Boolean(buildId),
    refetchInterval: (current) => {
      const data = current.state.data?.build;
      return data && buildIsActive(data) ? 2000 : false;
    },
  });
  const build: BuildStatus | null = buildQuery.data?.build ?? null;
  const harnessLabel = build?.harness?.label || "Agent Harness";
  const sessionLinkQuery = useQuery({
    queryKey: ["build-session-link", buildId, build?.session_id],
    queryFn: ({ signal }) => getBuildSessionLink(buildId, signal),
    enabled: Boolean(build?.session_id),
    staleTime: 60_000,
    retry: false,
  });
  const sessionLink = sessionLinkQuery.data ?? null;
  const awaitingFeedbackCount =
    build?.feedbacks?.filter((item) => item.status === "AWAITING_RERUN").length ?? 0;

  const configQuery = useQuery({
    queryKey: ["build-config"],
    queryFn: ({ signal }) => getBuildConfig(signal),
    staleTime: 60_000,
    retry: false,
  });
  const buildConfig = configQuery.data ?? null;
  const configBlockReason = buildServiceBlockReason(buildConfig, {
    loading: configQuery.isPending,
    error: configQuery.isError,
  });
  const rebuildBlockedReason = build
    ? buildIsActive(build)
      ? "构建仍在进行；结束后才能重新构建。"
      : configBlockReason
    : null;
  const hasInstalledRule = Boolean(
    build &&
    (build.rule ||
      build.source_rule ||
      build.mode === "repair" ||
      build.mode === "rebuild"),
  );
  const rewriteBlockedReason = build
    ? buildIsActive(build)
      ? "构建仍在进行；结束后才能全量重写。"
      : configBlockReason
        ? configBlockReason
        : !hasInstalledRule
          ? "站点还没有可重写的生效规则；先完成一次构建。"
          : null
    : null;
  const candidateRepairBlockedReason = build
    ? buildIsActive(build)
      ? "构建仍在进行；结束后才能基于候选继续修复。"
      : configBlockReason
        ? configBlockReason
        : !build.rule
          ? "这次构建没有可继续修复的候选版本。"
          : build.validation?.status === "PASSED"
            ? "候选验证已通过；请直接激活或放弃，不要继续修复。"
            : build.validation?.status !== "FAILED" &&
                build.validation?.status !== "INCOMPLETE"
              ? "候选缺少可继续修复的验证状态。"
              : null
    : null;
  const forkBlockedReason = candidateRepairBlockedReason
    ? candidateRepairBlockedReason
    : !build?.session_id
      ? "源构建没有可复用的模型会话；只能使用回放。"
      : !build?.workspace
        ? "源构建工作区不可用；只能使用回放。"
        : null;

  const stream = useBuildStream(
    buildId,
    Boolean(buildId && build && build.state !== "QUEUED"),
    build ? (buildIsActive(build) ? "active" : build.state) : "",
  );
  const streamHealthy = stream.connected || stream.ended;
  const messagesQuery = useQuery({
    queryKey: ["build-messages", buildId],
    queryFn: ({ signal }) => getBuildMessages(buildId, signal),
    enabled: Boolean(buildId),
    refetchInterval: streamHealthy
      ? false
      : build && build.state !== "QUEUED" && buildIsActive(build)
        ? 2000
        : false,
  });
  const messages: BuildMessages | null = stream.messages ?? messagesQuery.data ?? null;

  useEffect(() => {
    if (!build || buildIsActive(build)) return;
    void queryClient.invalidateQueries({ queryKey: ["builds"] });
  }, [build, queryClient]);

  useEffect(() => {
    if (!stream.ended) return;
    void queryClient.invalidateQueries({ queryKey: ["build", buildId] });
    void queryClient.invalidateQueries({ queryKey: ["builds"] });
  }, [stream.ended, buildId, queryClient]);

  useEffect(() => {
    const raw = searchParams.get("view");
    if (!raw || BUILD_VIEWS.includes(raw as BuildView)) return;
    const params = new URLSearchParams(searchParams);
    params.delete("view");
    setSearchParams(params, { replace: true, state: location.state });
  }, [searchParams, setSearchParams, location.state]);

  function setView(next: BuildView) {
    const params = new URLSearchParams(searchParams);
    if (next === "status") params.delete("view");
    else params.set("view", next);
    params.delete("focus");
    setSearchParams(params, { replace: true, state: location.state });
  }

  function handleViewKey(event: KeyboardEvent<HTMLButtonElement>, current: BuildView) {
    if (!["ArrowLeft", "ArrowRight", "Home", "End"].includes(event.key)) return;
    event.preventDefault();
    const index = BUILD_VIEWS.indexOf(current);
    const next =
      event.key === "Home"
        ? BUILD_VIEWS[0]
        : event.key === "End"
          ? BUILD_VIEWS[BUILD_VIEWS.length - 1]
          : BUILD_VIEWS[
              (index + (event.key === "ArrowRight" ? 1 : -1) + BUILD_VIEWS.length) %
                BUILD_VIEWS.length
            ];
    setView(next);
    window.requestAnimationFrame(() => {
      document.getElementById(`build-tab-${next}`)?.focus();
    });
  }

  function apply(response: BuildResponse) {
    queryClient.setQueryData(["build", response.build.build_id], response);
    void queryClient.invalidateQueries({
      queryKey: ["build-messages", response.build.build_id],
    });
    void queryClient.invalidateQueries({ queryKey: ["builds"] });
  }

  async function runControl(kind: "pause" | "resume" | "cancel" | "stop") {
    if (!build) return;
    setBusy(kind);
    setError("");
    setConfirmError("");
    try {
      const response =
        kind === "pause"
          ? await pauseBuild(build.build_id)
          : kind === "resume"
            ? await resumeBuild(build.build_id)
            : kind === "stop"
              ? await stopBuild(build.build_id)
              : await cancelBuild(build.build_id);
      apply(response);
      setConfirmCancel(false);
      setConfirmStop(false);
      setNotice(
        kind === "pause"
          ? "构建暂停请求已受理。"
          : kind === "resume"
            ? "构建继续请求已受理。"
            : kind === "stop"
              ? "已停止本轮；会话已保留，可在下方继续对话。"
              : "构建取消请求已受理。",
      );
    } catch (exc) {
      const message = exc instanceof Error ? exc.message : String(exc);
      if (kind === "cancel") setConfirmError(message);
      else if (kind === "stop") setConfirmStopError(message);
      else setError(message);
    } finally {
      setBusy("");
    }
  }

  function openRebuild() {
    if (!build || rebuildBlockedReason) return;
    setRebuildError("");
    setConfirmRebuild(true);
  }

  async function runRebuild() {
    if (!build) return;
    setRebuildBusy(true);
    setRebuildError("");
    try {
      const response = await rebuildBuild(build.build_id, rebuildRequestId());
      setConfirmRebuild(false);
      void queryClient.invalidateQueries({ queryKey: ["builds"] });
      void queryClient.invalidateQueries({ queryKey: ["workbench"] });
      setRebuildBusy(false);
      navigate(`/builds/${encodeURIComponent(response.build.build_id)}`);
    } catch (exc) {
      setRebuildError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setRebuildBusy(false);
    }
  }

  function openRewrite() {
    if (!build || rewriteBlockedReason) return;
    setRewriteError("");
    setConfirmRewrite(true);
  }

  async function runRewrite() {
    if (!build) return;
    setRewriteBusy(true);
    setRewriteError("");
    try {
      const response = await rewriteBuild(build.build_id, rewriteRequestId());
      setConfirmRewrite(false);
      void queryClient.invalidateQueries({ queryKey: ["builds"] });
      void queryClient.invalidateQueries({ queryKey: ["workbench"] });
      navigate(`/builds/${encodeURIComponent(response.build.build_id)}`);
    } catch (exc) {
      setRewriteError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setRewriteBusy(false);
    }
  }

  function openCandidateRepair() {
    if (!build || candidateRepairBlockedReason) return;
    setCandidateRepairError("");
    setConfirmCandidateRepair(true);
  }

  async function runCandidateRepair() {
    if (!build) return;
    setCandidateRepairBusy(true);
    setCandidateRepairError("");
    try {
      const response = await repairCandidateBuild(
        build.build_id,
        candidateRepairRequestId(),
      );
      setConfirmCandidateRepair(false);
      void queryClient.invalidateQueries({ queryKey: ["builds"] });
      void queryClient.invalidateQueries({ queryKey: ["workbench"] });
      navigate(`/builds/${encodeURIComponent(response.build.build_id)}`);
    } catch (exc) {
      setCandidateRepairError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setCandidateRepairBusy(false);
    }
  }

  function openForkRepair() {
    if (!build || forkBlockedReason) return;
    setForkRepairError("");
    setConfirmForkRepair(true);
  }

  async function runForkRepair() {
    if (!build) return;
    setForkRepairBusy(true);
    setForkRepairError("");
    try {
      const response = await repairCandidateBuild(
        build.build_id,
        candidateRepairRequestId(),
        "fork",
      );
      setConfirmForkRepair(false);
      void queryClient.invalidateQueries({ queryKey: ["builds"] });
      void queryClient.invalidateQueries({ queryKey: ["workbench"] });
      navigate(`/builds/${encodeURIComponent(response.build.build_id)}`);
    } catch (exc) {
      setForkRepairError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setForkRepairBusy(false);
    }
  }

  async function rerunBuildFeedback() {
    if (!build) return;
    const awaiting = (build.feedbacks ?? []).filter(
      (item) => item.status === "AWAITING_RERUN",
    );
    if (!awaiting.length) return;
    setRerunBusy(true);
    setRerunError("");
    setRerunNotice("");
    try {
      const response = await rerunFeedback(awaiting[0].feedback_id, {
        request_id: rerunRequestId(),
      });
      const count = response.feedbacks?.length ?? awaiting.length;
      setConfirmRerun(false);
      setRerunNotice(
        `复跑运行已创建：${response.task.task_id}（覆盖 ${count} 条反馈）。`,
      );
      await buildQuery.refetch();
      void queryClient.invalidateQueries({ queryKey: ["tasks"] });
      void queryClient.invalidateQueries({ queryKey: ["workbench-recent"] });
    } catch (exc) {
      setRerunError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setRerunBusy(false);
    }
  }

  async function replyDependency(requestId: string, decision: "once" | "reject") {
    if (!build) return;
    setBusy(`dep-${requestId}`);
    setError("");
    try {
      apply(await replyBuildDependency(build.build_id, requestId, decision));
      setNotice("依赖请求已回复。");
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy("");
    }
  }

  async function replyPermission(
    requestId: string,
    decision: "once" | "always" | "reject",
  ) {
    if (!build) return;
    setBusy(`perm-${requestId}`);
    setError("");
    try {
      apply(await replyBuildPermission(build.build_id, requestId, decision));
      setNotice("权限请求已回复。");
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy("");
    }
  }

  async function runContinue() {
    if (!build) return;
    const message =
      continueDraft.trim() ||
      (build.outcome === "interrupted" ? INTERRUPTED_CONTINUE_MESSAGE : "");
    if (!message) {
      setError("继续会话需要一条具体指令。");
      return;
    }
    setContinueBusy(true);
    setError("");
    try {
      const response = await continueBuild(build.build_id, {
        request_id: newBuildRequest("build-continue"),
        message,
      });
      apply(response);
      setContinueDraft("");
      setNotice(
        build.outcome === "interrupted"
          ? "已继续中断会话；后台会重新加载同一会话，模型响应和主机验证会写回本次构建。"
          : build.outcome === "failed"
            ? "已继续失败会话；模型响应和主机验证会写回本次构建。"
            : "已继续当前会话；新的模型轮次、验证和候选规则会写回本次构建。",
      );
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setContinueBusy(false);
    }
  }

  async function runInterject() {
    if (!build) return;
    const message = continueDraft.trim();
    if (!message) {
      setError("插话需要一条具体指令。");
      return;
    }
    setContinueBusy(true);
    setError("");
    try {
      const response = await interjectBuild(build.build_id, { message });
      apply(response);
      setContinueDraft("");
      setNotice("插话已发送，构建已恢复。");
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setContinueBusy(false);
    }
  }

  const active = build ? buildIsActive(build) : false;
  const queued = build?.state === "QUEUED";
  const interrupted = build?.outcome === "interrupted";
  const canContinue =
    build?.state === "FINISHED" &&
    Boolean(build.session_id) &&
    Boolean(build.workspace);
  const cancelled = build?.state === "CANCELLED";
  const continueDisabled = continueBusy || Boolean(configBlockReason);
  const permissions = permissionItems(build);
  const pendingApprovals =
    permissions.length +
    (build?.pending_dependencies?.length ?? 0) +
    (build?.pending_dependency_requests?.length ?? 0);
  const pausedForInterject = build?.state === "PAUSING" || build?.state === "PAUSED";
  const composerBlockReason =
    configBlockReason ??
    (!build
      ? "正在读取构建…"
      : pausedForInterject
        ? pendingApprovals > 0
          ? "请先处理待审批权限或依赖请求，再发送插话。"
          : ""
        : build.state === "VALIDATING"
          ? "Agent 已完成，主机验证中；结束后可继续。"
          : buildIsActive(build)
            ? "构建进行中；可先点「暂停本轮」，再发送插话。"
            : build.state === "CANCELLED"
              ? "这次构建已取消，原 OpenCode 会话已结束，不能继续输入；请重新构建。"
              : !build.session_id || !build.workspace
                ? "原会话或工作区不可用；请重新构建。"
                : "");
  const canPause = build?.state === "RUNNING";
  const canResume = pausedForInterject;
  // "Stop this turn" only makes sense while the agent still owns a live turn.
  const canStop =
    Boolean(build?.session_id) &&
    Boolean(build?.workspace) &&
    (build?.state === "RUNNING" || pausedForInterject);
  const dependencyDetails = new Map(
    (build?.pending_dependency_requests ?? []).map((item) => [item.request_id, item]),
  );
  const dependencyInstallerConfigured =
    build?.dependency_installer_configured !== false;
  const hasEvidence =
    Array.isArray(build?.change_summary?.changed_fields) ||
    build?.validation?.status === "PASSED" ||
    build?.validation?.status === "FAILED";

  if (buildQuery.isError) {
    return (
      <div className="space-y-4">
        {backLink}
        <ErrorNotice
          title="读取构建失败"
          message={
            buildQuery.error instanceof Error
              ? buildQuery.error.message
              : String(buildQuery.error)
          }
        />
      </div>
    );
  }

  if (!build) {
    return (
      <div className="space-y-4" role="status">
        {backLink}
        <p className="text-sm text-ink-3">正在读取构建 {buildId}…</p>
      </div>
    );
  }

  const canCancel = ["QUEUED", "CREATED", "RUNNING", "PAUSING", "PAUSED"].includes(
    build.state,
  );
  const events = visibleBuildEvents(build).slice(-4);
  const candidateVersion =
    build.candidate_rule?.rule_version ??
    (build.state === "FINISHED" && build.outcome === "succeeded"
      ? build.rule?.rule_version
      : null) ??
    null;
  const candidateRuleId = build.rule?.rule_id ?? build.change_summary?.rule_id ?? null;
  const candidateSourceVersion =
    build.source_rule?.rule_version ?? build.change_summary?.parent_version ?? null;
  const candidateBlockedReason =
    candidateVersion && build.validation
      ? validationActivationBlockedReason(build.validation)
      : null;
  const rebuildModelHint = buildConfig?.default_model
    ? `模型按当前模型池重新选择（当前默认 ${buildConfig.default_model}）`
    : "模型按当前模型池重新选择";

  const primary =
    build.state === "QUEUED" || build.state === "CREATED"
      ? {
          kind: "cancel" as const,
          label: build.state === "QUEUED" ? "取消排队" : "取消构建",
        }
      : canPause
        ? { kind: "pause" as const, label: "暂停构建" }
        : canResume
          ? { kind: "resume" as const, label: "继续构建" }
          : canContinue
            ? { kind: "continue" as const, label: "继续对话" }
            : null;

  function focusContinue() {
    if (activeView !== "logs") setView("logs");
    window.setTimeout(() => {
      const input = document.getElementById("build-conversation-input");
      input?.focus();
      input?.scrollIntoView({ block: "center" });
    }, 0);
  }

  function downloadTrace(format: "md" | "json") {
    if (!build) return;
    const link = document.createElement("a");
    link.href = buildTraceUrl(build.build_id, format);
    link.download = "";
    document.body.appendChild(link);
    link.click();
    link.remove();
  }

  function downloadHarnessLog() {
    if (!build) return;
    const link = document.createElement("a");
    link.href = buildHarnessLogUrl(build.build_id);
    link.download = "";
    document.body.appendChild(link);
    link.click();
    link.remove();
  }

  function downloadBuildDiagnostics() {
    if (!build) return;
    const link = document.createElement("a");
    link.href = diagnosticsUrl({ buildId: build.build_id });
    link.download = "";
    document.body.appendChild(link);
    link.click();
    link.remove();
  }

  const summary = (
    <section
      aria-label="构建概览"
      className="rounded-panel border border-line bg-surface px-4 py-3"
    >
      <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm leading-5 xl:grid-cols-4">
        <div className="flex min-w-0 flex-wrap gap-x-2">
          <dt className="font-semibold text-ink">状态</dt>
          <dd className="min-w-0 text-ink-2">
            {buildStateLabel(build.state)}
            {build.outcome
              ? ` · ${
                  candidateBlockedReason
                    ? "候选未通过"
                    : buildOutcomeLabel(build.outcome)
                }`
              : ""}
          </dd>
        </div>
        <div className="flex min-w-0 flex-wrap gap-x-2">
          <dt className="font-semibold text-ink">自动修复</dt>
          <dd className="min-w-0 text-ink-2">
            {build.repair_round ? `${build.repair_round}/${build.repair_limit}` : "0"}
          </dd>
        </div>
        <div className="flex min-w-0 flex-wrap gap-x-2">
          <dt className="font-semibold text-ink">
            {build.continuations.length ? "本轮耗时" : "耗时"}
          </dt>
          <dd className="min-w-0 text-ink-2">
            {build.turn_elapsed_seconds != null
              ? `${Math.round(build.turn_elapsed_seconds)} 秒`
              : build.elapsed_seconds !== null
                ? `${Math.round(build.elapsed_seconds)} 秒`
                : "—"}
          </dd>
        </div>
        <div className="flex min-w-0 flex-wrap gap-x-2">
          <dt className="font-semibold text-ink">验证</dt>
          <dd className="min-w-0 text-ink-2">{validationLabel(build)}</dd>
        </div>
      </dl>
      {build.onboarding_budget || build.token_usage ? (
        <dl className="mt-3 grid gap-x-6 gap-y-2 border-t border-line pt-3 text-sm sm:grid-cols-3">
          {build.onboarding_budget?.max_seconds ? (
            <BuildFact label="模型会话时限">
              {formatNumber(build.onboarding_budget.max_seconds)} 秒
            </BuildFact>
          ) : null}
          <BuildFact label="输入 tokens">
            {build.token_usage?.input === undefined
              ? "—"
              : formatNumber(build.token_usage.input)}
            {build.onboarding_budget?.max_input_tokens
              ? ` / ${formatNumber(build.onboarding_budget.max_input_tokens)}`
              : ""}
          </BuildFact>
          <BuildFact label="输出 tokens（含推理）">
            {build.token_usage
              ? formatNumber(
                  (build.token_usage.output ?? 0) + (build.token_usage.reasoning ?? 0),
                )
              : "—"}
            {build.onboarding_budget?.max_output_tokens
              ? ` / ${formatNumber(build.onboarding_budget.max_output_tokens)}`
              : ""}
          </BuildFact>
        </dl>
      ) : null}
    </section>
  );

  const moreGroups: RowActionItem[][] = [];
  const primaryActions: RowActionItem[] = [];
  if (canStop) {
    primaryActions.push({
      key: "stop",
      label: "停止本轮…",
      icon: <Square size={14} />,
      hint: "打断当前回合但保留会话；之后可在下方继续对话",
      onSelect: () => {
        setConfirmStopError("");
        setConfirmStop(true);
      },
    });
  }
  if (canCancel && primary?.kind !== "cancel") {
    primaryActions.push({
      key: "cancel",
      label: "取消构建…",
      icon: <ShieldAlert size={14} />,
      danger: true,
      onSelect: () => {
        setConfirmError("");
        setConfirmCancel(true);
      },
    });
  }
  if (primaryActions.length) moreGroups.push(primaryActions);
  if (!buildIsActive(build)) {
    moreGroups.push([
      {
        key: "rebuild",
        label: "重新构建…",
        hint: rebuildBlockedReason ?? "新建构建记录；旧记录保留",
        icon: <RotateCcw size={14} />,
        disabled: Boolean(rebuildBlockedReason) || rebuildBusy,
        onSelect: openRebuild,
      },
      {
        key: "rewrite",
        label: "全量重写规则…",
        hint: rewriteBlockedReason ?? "从零重写规则；旧规则继续生效",
        icon: <RefreshCw size={14} />,
        disabled: Boolean(rewriteBlockedReason) || rewriteBusy,
        onSelect: openRewrite,
      },
      {
        key: "repair-candidate",
        label: "基于本次候选继续修复…",
        hint: candidateRepairBlockedReason ?? "以失败候选为起点；回归基线为生效规则",
        icon: <RefreshCw size={14} />,
        disabled: Boolean(candidateRepairBlockedReason) || candidateRepairBusy,
        onSelect: openCandidateRepair,
      },
    ]);
  }

  const utilityActions: RowActionItem[] = [
    {
      key: "copy",
      label: "复制构建 ID",
      icon: <FileText size={14} />,
      onSelect: () => void copyId(),
    },
    {
      key: "diagnostics",
      label: "下载诊断包（ZIP）",
      icon: <FileText size={14} />,
      onSelect: () => downloadBuildDiagnostics(),
    },
  ];
  if (build.trace_available) {
    utilityActions.push(
      {
        key: "trace-md",
        label: "下载构建过程",
        icon: <FileText size={14} />,
        onSelect: () => downloadTrace("md"),
      },
      {
        key: "trace-json",
        label: "下载 trace.json",
        icon: <Download size={14} />,
        onSelect: () => downloadTrace("json"),
      },
    );
  }
  if (build.harness_log_available) {
    utilityActions.push({
      key: "harness-log",
      label: "下载 Harness 日志",
      icon: <FileText size={14} />,
      onSelect: () => downloadHarnessLog(),
    });
  }
  moreGroups.push(utilityActions);

  const conversationPanel =
    canContinue || cancelled || configBlockReason ? (
      <section
        aria-label={cancelled ? "构建已取消" : "继续对话"}
        className={
          cancelled
            ? "rounded-panel border border-warning/25 bg-warning-soft px-4 py-4 sm:px-5"
            : "rounded-panel border border-line bg-surface px-4 py-4 sm:px-5"
        }
      >
        {cancelled ? (
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <h2 className="text-[17px] leading-6 font-semibold text-warning">
                构建已取消，不能继续输入
              </h2>
              <p className="mt-1 max-w-3xl text-xs leading-5 text-ink-2">
                取消构建会结束原 OpenCode 会话，不能在这条构建记录里追加指令。
                需要继续调整时，请重新构建并输入新的构建简报；旧记录和证据会保留。
              </p>
            </div>
            {!rebuildBlockedReason ? (
              <Button size="sm" onClick={openRebuild} disabled={rebuildBusy}>
                <RotateCcw size={14} aria-hidden="true" />
                重新构建…
              </Button>
            ) : null}
          </div>
        ) : canContinue ? (
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <h2 className="text-[17px] leading-6 font-semibold text-ink">继续对话</h2>
              <p className="mt-1 max-w-3xl text-xs leading-5 text-ink-2">
                在「Agent
                活动」里沿用当前构建记录、会话和工作区继续对话；主机重新验证后写回本次构建，不创建新的
                build。
              </p>
            </div>
            <Button size="sm" variant="primary" onClick={focusContinue}>
              <Send size={14} aria-hidden="true" />
              继续对话
            </Button>
          </div>
        ) : null}
        {configBlockReason ? (
          <div className="mt-3 flex flex-wrap items-center gap-2 rounded-control border border-warning/25 bg-warning-soft px-3 py-2 text-xs leading-5 text-warning">
            <p>{configBlockReason}</p>
            {configQuery.isError ? (
              <Button
                size="sm"
                variant="ghost"
                onClick={() => void configQuery.refetch()}
              >
                重试读取配置
              </Button>
            ) : null}
          </div>
        ) : null}
      </section>
    ) : null;

  async function copySessionId() {
    if (!build?.session_id) return;
    try {
      if (!navigator.clipboard?.writeText) {
        throw new Error("浏览器不支持复制操作");
      }
      await navigator.clipboard.writeText(build.session_id);
      setNotice(`${harnessLabel} 会话 ID 已复制。`);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    }
  }

  const factsPanel = (
    <section className="rounded-panel border border-line bg-surface">
      <div className="border-b border-line px-4 py-4 sm:px-5">
        <h2 className="text-[17px] leading-6 font-semibold text-ink">构建事实</h2>
        <p className="mt-0.5 text-xs leading-5 text-ink-3">
          模型、出口、会话和规则；不包含规则正文。
        </p>
      </div>
      <dl className="grid grid-cols-1 gap-x-6 px-4 py-2 sm:grid-cols-2 sm:px-5">
        <BuildFact label="模型">{buildModelLabel(build) || "—"}</BuildFact>
        <BuildFact label="出口">
          {build.proxy ? build.proxy : "服务默认／直连"}
        </BuildFact>
        <BuildFact label="开始">
          {build.started_at ? formatTime(build.started_at) : "—"}
        </BuildFact>
        <BuildFact label="会话">
          {build.session_id ? (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="font-mono text-[11px]">{build.session_id}</span>
              <Button
                size="sm"
                variant="ghost"
                className="h-7 w-7 px-0"
                title={`复制 ${harnessLabel} 会话 ID`}
                aria-label={`复制 ${harnessLabel} 会话 ID`}
                onClick={() => void copySessionId()}
              >
                <Copy size={13} aria-hidden="true" />
              </Button>
              {sessionLink?.available && sessionLink.url ? (
                <a
                  className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
                  href={sessionLink.url}
                  target="_blank"
                  rel="noreferrer"
                >
                  <ExternalLink size={13} aria-hidden="true" />在 {harnessLabel} 中打开
                </a>
              ) : sessionLink?.reason === "WEB_UNAVAILABLE" ? (
                <span className="text-[11px] text-ink-3">
                  {harnessLabel} 会话不可用
                </span>
              ) : null}
            </div>
          ) : (
            "—"
          )}
        </BuildFact>
        <BuildFact label="来源规则">{build.source_rule?.rule_version || "—"}</BuildFact>
        <BuildFact label="目标规则">
          {build.candidate_rule?.rule_version || build.rule?.rule_version || "—"}
        </BuildFact>
        <BuildFact label="工作区">
          <span className="break-all font-mono text-[11px]">
            {build.workspace || "—"}
          </span>
        </BuildFact>
        <BuildFact label="样例存档">
          {build.archive_stats
            ? `${build.archive_stats.pages} 页 / ${formatBytes(
                build.archive_stats.bytes,
              )}`
            : "—"}
        </BuildFact>
        <BuildFact label="目录">
          {build.catalog?.catalog_scope === "full"
            ? `全量目标 ${build.catalog.catalog_products ?? "—"}`
            : build.catalog?.catalog_scope === "catalog"
              ? "目标范围"
              : "样例"}
        </BuildFact>
        <BuildFact label="思考">
          {!build.reasoning_capture_enabled
            ? "服务端未开启"
            : build.reasoning_retained
              ? "实时 + trace"
              : build.reasoning_live
                ? "实时，不写 trace"
                : "已开启，等待输出"}
        </BuildFact>
        <BuildFact label="更新">
          <span className="tabular">{formatTime(build.updated_at)}</span>
        </BuildFact>
        <BuildFact label="队列">
          {queued && build.queue_position ? `第 ${build.queue_position} 位` : "—"}
        </BuildFact>
      </dl>
    </section>
  );

  const eventsPanel = (
    <section className="rounded-panel border border-line bg-surface">
      <div className="border-b border-line px-4 py-4 sm:px-5">
        <h2 className="text-[17px] leading-6 font-semibold text-ink">构建阶段</h2>
        <p className="mt-0.5 text-xs leading-5 text-ink-3">
          最近构建事件；完整构建 Agent 活动在「Agent 活动」。
        </p>
      </div>
      <div className="px-4 py-3 sm:px-5">
        {events.length ? (
          <ol className="space-y-1.5" aria-label="构建事件">
            {events.map((event, index) => (
              <li
                key={`${event.created_at}-${index}`}
                className="flex flex-wrap items-center gap-2 text-xs"
              >
                <Badge tone={buildEventTone(event)} dot={false}>
                  {buildEventText(event)}
                </Badge>
                <span className="text-ink-3">{formatTime(event.created_at)}</span>
              </li>
            ))}
          </ol>
        ) : (
          <p className="text-xs leading-5 text-ink-3">
            {queued
              ? "排队中的构建尚未创建会话；开始后会在这里显示构建阶段。"
              : "还没有可显示的事件。"}
          </p>
        )}
      </div>
    </section>
  );

  const statusContent = (
    <>
      {conversationPanel}
      {!candidateRepairBlockedReason && candidateVersion ? (
        <section
          aria-label="基于候选继续修复"
          className="rounded-panel border border-warning/25 bg-warning-soft px-4 py-4 sm:px-5"
        >
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="min-w-0">
              <h2 className="text-[17px] leading-6 font-semibold text-warning">
                候选未通过，可以继续修复
              </h2>
              <p className="mt-1 max-w-3xl text-xs leading-5 text-ink-2">
                以这次构建的失败候选为起点新建一次修复构建；回归基线仍是任务当前规则。旧构建、候选、会话和运行保留，新候选激活前旧规则继续生效。
              </p>
            </div>
            <div className="flex max-w-full flex-col items-start gap-2 sm:items-end">
              <div className="flex flex-wrap gap-2">
                <Button
                  size="sm"
                  variant="primary"
                  onClick={openCandidateRepair}
                  disabled={candidateRepairBusy}
                >
                  <RefreshCw size={14} aria-hidden="true" />
                  基于本次候选继续修复…
                </Button>
                <Button
                  size="sm"
                  variant="secondary"
                  onClick={openForkRepair}
                  disabled={Boolean(forkBlockedReason) || forkRepairBusy}
                >
                  <RefreshCw size={14} aria-hidden="true" />
                  沿用旧模型会话…
                </Button>
              </div>
              <p className="max-w-md text-[11px] leading-5 text-ink-3 sm:text-right">
                {forkBlockedReason ??
                  "回放使用候选规则和脱敏摘要；沿用旧会话会在新工作区继续旧模型会话。"}
              </p>
            </div>
          </div>
        </section>
      ) : null}
      {candidateVersion ? (
        <RuleCandidateCard
          siteKey={build.site_key}
          ruleId={candidateRuleId}
          ruleVersion={candidateVersion}
          originTaskId={build.origin_task_id ?? null}
          originTaskName={build.origin_task?.name ?? null}
          validation={build.validation}
          change={build.change_summary}
          sourceVersion={candidateSourceVersion}
          feedbackId={build.feedback_id ?? null}
          disabled={active}
          onChanged={() => {
            void buildQuery.refetch();
            void queryClient.invalidateQueries({ queryKey: ["builds"] });
          }}
        />
      ) : null}
      {build.state !== "FINISHED" ? (
        <InlineNotice tone="info" title="规则源码">
          构建结束后可查看本次候选规则源码。
        </InlineNotice>
      ) : candidateVersion && candidateRuleId ? (
        <RuleSourceViewer
          ruleId={candidateRuleId}
          ruleVersion={candidateVersion}
          title="本次规则源码"
        />
      ) : (
        <InlineNotice tone="info" title="没有可查看的候选规则">
          本次构建没有生成候选规则；已安装规则可在任务详情查看。
        </InlineNotice>
      )}
      <LinkedFeedbackCard
        build={build}
        busy={rerunBusy}
        error={rerunError}
        notice={rerunNotice}
        onRerun={() => {
          setRerunError("");
          setRerunNotice("");
          setConfirmRerun(true);
        }}
      />
      {factsPanel}
      <BuildEfficiencyCard
        buildId={build.build_id}
        traceAvailable={build.trace_available}
      />
      {eventsPanel}
      {build.state === "FINISHED" && build.outcome === "succeeded" ? (
        <p className="flex items-start gap-2 rounded-panel border border-success/25 bg-success-soft px-4 py-3 text-xs leading-5 text-success">
          <FileText className="mt-0.5 shrink-0" size={14} aria-hidden="true" />
          {candidateVersion
            ? candidateBlockedReason
              ? `构建完成，${build.origin_task_id ? "规则更新" : "候选规则"}已安装；${candidateBlockedReason}。`
              : `构建完成，${build.origin_task_id ? "规则更新" : "候选规则"}已安装；可在下方核对当前状态和验证证据。`
            : "构建完成。"}
        </p>
      ) : null}
    </>
  );

  const evidenceContent = (
    <>
      <section className="rounded-panel border border-line bg-surface">
        <div className="border-b border-line px-4 py-4 sm:px-5">
          <h2 className="text-[17px] leading-6 font-semibold text-ink">验证证据</h2>
          <p className="mt-0.5 text-xs leading-5 text-ink-3">
            主机变更、候选冒烟和同页回归；证据不足时保留阻断理由。
          </p>
        </div>
        <div className="px-4 py-4 sm:px-5">
          {hasEvidence ? (
            <RuleEvidence change={build.change_summary} validation={build.validation} />
          ) : (
            <p className="text-xs leading-5 text-ink-3">
              该构建没有记录主机验证摘要。旧构建、取消或未进入{` `}
              {build.origin_task_id ? "规则更新" : "候选"}安装的会话不会伪造验证结果。
            </p>
          )}
        </div>
      </section>
      <section className="rounded-panel border border-line bg-surface px-4 py-4 sm:px-5">
        <h2 className="text-[17px] leading-6 font-semibold text-ink">样例存档</h2>
        <p className="mt-1 text-xs leading-5 text-ink-3">
          {build.archive_stats
            ? `${build.archive_stats.pages} 页，${formatBytes(
                build.archive_stats.bytes,
              )}；按样例验证范围保存。`
            : "本次构建没有样例存档。"}
        </p>
      </section>
    </>
  );

  const repairsContent = (
    <section className="rounded-panel border border-line bg-surface">
      <div className="border-b border-line px-4 py-4 sm:px-5">
        <h2 className="text-[17px] leading-6 font-semibold text-ink">自动修复轮次</h2>
        <p className="mt-0.5 text-xs leading-5 text-ink-3">
          每轮由主机验证失败触发，使用同一构建会话继续；轮次上限由服务配置。
        </p>
      </div>
      <div className="px-4 py-4 sm:px-5">
        <RepairHistory repairs={build.repairs} />
      </div>
    </section>
  );

  const logsContent = (
    <>
      <section className="rounded-panel border border-line bg-surface px-4 py-4 sm:px-5">
        <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <div>
            <h2 className="text-[17px] leading-6 font-semibold text-ink">构建 Trace</h2>
            <p className="mt-1 text-xs leading-5 text-ink-3">
              完整过程可下载；Agent 活动时间线有界滚动。trace
              可能包含页面或提示内容，按证据文件管理。
            </p>
          </div>
          <div className="flex flex-wrap gap-2">
            {build.trace_available ? (
              <>
                <Button size="sm" onClick={() => downloadTrace("md")}>
                  <FileText size={13} aria-hidden="true" />
                  下载构建过程
                </Button>
                <Button size="sm" onClick={() => downloadTrace("json")}>
                  <Download size={13} aria-hidden="true" />
                  trace.json
                </Button>
              </>
            ) : null}
            {build.harness_log_available ? (
              <Button size="sm" onClick={downloadHarnessLog}>
                <FileText size={13} aria-hidden="true" />
                Harness 日志
              </Button>
            ) : null}
          </div>
        </div>
      </section>
      {cancelled ? (
        <InlineNotice tone="warning" title="构建已取消，不能继续输入">
          <p>
            取消会结束原 OpenCode
            会话，这条构建记录不能追加指令。需要继续调整时请重新构建；旧记录和证据保留。
          </p>
          {!rebuildBlockedReason ? (
            <Button
              size="sm"
              variant="secondary"
              className="mt-2"
              onClick={openRebuild}
              disabled={rebuildBusy}
            >
              <RotateCcw size={14} aria-hidden="true" />
              重新构建…
            </Button>
          ) : null}
        </InlineNotice>
      ) : null}
      <AgentActivityTabs
        timeline={
          <LazyAgentConversation
            build={build}
            messages={messages}
            live={active && !queued}
            connected={stream.connected}
            streamError={stream.error}
            ended={stream.ended}
            autoFollow={false}
            composer={{
              value: continueDraft,
              onChange: setContinueDraft,
              onSend: () => void (pausedForInterject ? runInterject() : runContinue()),
              busy: continueBusy,
              disabled: Boolean(composerBlockReason),
              disabledReason: composerBlockReason || undefined,
              allowEmpty: interrupted,
              sendLabel: pausedForInterject ? "发送插话" : "发送并继续",
              onStop:
                build.state === "RUNNING" ? () => void runControl("pause") : undefined,
              stopBusy: busy === "pause",
              stopLabel: "暂停本轮",
              stopReason: "暂停当前模型轮次；会话和工作区保留，可继续。",
              placeholder: pausedForInterject
                ? "输入插话；发送后构建会自动恢复。"
                : interrupted
                  ? "留空会发送默认指令：检查工作区已有产物，从中断处继续，不重复已完成部分。"
                  : "例如：把描述改成只保留 specifications 区块；其他字段和已确认的选择器不变。",
              hint: pausedForInterject
                ? "发送后会恢复构建并让 Agent 读取这条指令；不会创建新 build。"
                : "沿用当前构建记录、会话和工作区；主机重新验证后写回本次构建，不创建新 build。",
            }}
          />
        }
        attributeAudit={messages?.attribute_audit}
        visualEvidence={messages?.visual_evidence}
      />
    </>
  );

  const panels: Record<BuildView, ReactNode> = {
    status: statusContent,
    evidence: evidenceContent,
    repairs: repairsContent,
    logs: logsContent,
  };

  const tabCounts: Record<BuildView, string> = {
    status: "",
    evidence: hasEvidence ? "1" : "",
    repairs: build.repairs.length ? String(build.repairs.length) : "",
    logs: build.trace_available ? "1" : "",
  };

  async function copyId() {
    if (!build) return;
    try {
      if (!navigator.clipboard?.writeText) {
        throw new Error("浏览器不支持复制操作");
      }
      await navigator.clipboard.writeText(build.build_id);
      setNotice("构建 ID 已复制。");
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    }
  }

  function handlePrimary() {
    if (!primary) return;
    if (primary.kind === "cancel") {
      setConfirmError("");
      setConfirmCancel(true);
      return;
    }
    if (primary.kind === "continue") {
      focusContinue();
      return;
    }
    if (primary.kind === "pause" || primary.kind === "resume") {
      void runControl(primary.kind);
    }
  }

  return (
    <div className="space-y-6">
      <header className="rounded-panel border border-line bg-surface px-4 py-5 sm:px-6">
        <div className="flex items-center justify-between gap-4">
          {backLink}
          <span className="min-w-0 truncate font-mono text-[11px] text-ink-3">
            {build.build_id}
          </span>
        </div>

        <div className="mt-3 flex flex-col gap-4 lg:flex-row lg:items-start lg:justify-between lg:gap-8">
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2.5">
              <h1 className="text-[24px] leading-8 font-semibold tracking-[-0.02em] break-words text-ink sm:text-[28px] sm:leading-9">
                {buildDisplayName(build)}
              </h1>
              <Badge tone="neutral" dot={false}>
                {buildModeLabel(build.mode)}
              </Badge>
              <Badge tone={buildTone(build.state, build.outcome)} dot={false}>
                {buildStateLabel(build.state)}
              </Badge>
              {build.outcome ? (
                <Badge
                  tone={
                    candidateBlockedReason ? "warning" : buildTone(null, build.outcome)
                  }
                  dot={false}
                >
                  {candidateBlockedReason
                    ? "候选未通过"
                    : buildOutcomeLabel(build.outcome)}
                </Badge>
              ) : null}
            </div>
            <p className="mt-1 max-w-3xl text-sm leading-6 text-ink-2">
              {build.error ? "构建错误" : buildModeLabel(build.mode)} ·{" "}
              <span className="mono text-[11px]">
                {buildModelLabel(build) || "模型未记录"}
              </span>
            </p>
            <div className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-3">
              <span>站点 {build.site_key || "—"}</span>
              {build.origin_task ? (
                <Link
                  className="font-medium text-accent hover:underline"
                  to={`/workbench/tasks/${encodeURIComponent(build.origin_task.node_id)}`}
                >
                  来源任务 {build.origin_task.name}
                </Link>
              ) : null}
              <span>更新 {formatTime(build.updated_at)}</span>
              {queued && build.queue_position ? (
                <span className="font-medium text-ink-2">
                  队列第 {build.queue_position} 位
                </span>
              ) : null}
              {build.rule ? (
                <span className="font-mono">
                  {build.rule.rule_id}@{build.rule.rule_version}
                </span>
              ) : null}
            </div>
          </div>

          <div className="flex w-full flex-wrap items-center gap-2 lg:w-auto lg:shrink-0 lg:justify-end">
            {primary ? (
              <Button
                variant={primary.kind === "cancel" ? "danger" : "primary"}
                onClick={handlePrimary}
                disabled={
                  Boolean(busy) ||
                  (primary.kind === "continue" && continueDisabled) ||
                  (primary.kind === "resume" && pendingApprovals > 0)
                }
                title={
                  primary.kind === "resume" && pendingApprovals > 0
                    ? "请先处理待审批权限或依赖请求"
                    : undefined
                }
              >
                {primary.kind === "pause" ? (
                  <Pause size={14} aria-hidden="true" />
                ) : primary.kind === "resume" || primary.kind === "continue" ? (
                  <Play size={14} aria-hidden="true" />
                ) : null}
                {busy && primary.kind !== "continue" ? "处理中…" : primary.label}
              </Button>
            ) : null}
            {canStop ? (
              <Button
                onClick={() => {
                  setConfirmStopError("");
                  setConfirmStop(true);
                }}
                disabled={Boolean(busy)}
                title="打断当前回合但保留会话；之后可在下方继续对话"
              >
                <Square size={13} aria-hidden="true" />
                停止本轮
              </Button>
            ) : null}
            {canCancel && primary?.kind !== "cancel" ? (
              <Button
                variant="danger"
                onClick={() => {
                  setConfirmError("");
                  setConfirmCancel(true);
                }}
                disabled={Boolean(busy)}
              >
                <ShieldAlert size={13} aria-hidden="true" />
                取消构建
              </Button>
            ) : null}
            <RowActionsMenu
              label="更多构建操作"
              groups={moreGroups}
              busy={busy === "cancel"}
              trigger={
                <Button aria-label="更多构建操作">
                  <MoreHorizontal size={16} aria-hidden="true" />
                  更多
                </Button>
              }
            />
            <Button
              onClick={() =>
                void runRefresh(async () => {
                  await Promise.all([buildQuery.refetch(), messagesQuery.refetch()]);
                })
              }
              disabled={refreshing}
            >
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

      {candidateBlockedReason ? (
        <InlineNotice
          tone="warning"
          title={build.origin_task_id ? "规则更新不能应用" : "候选规则不能激活"}
        >
          {candidateBlockedReason}
          。现有生效规则不受影响；
          {canContinue
            ? "可继续原会话补充指令，或重新构建。"
            : "可重新构建，或在「验证证据」查看回归样本。"}
        </InlineNotice>
      ) : null}

      {notice ? (
        <InlineNotice tone="success" onDismiss={() => setNotice("")}>
          {notice}
        </InlineNotice>
      ) : null}
      {error ? <ErrorNotice title="构建操作失败" message={error} compact /> : null}
      {build.error ? (
        <ErrorNotice
          title={interrupted ? "构建已中断" : "构建错误"}
          message={build.error}
          tone={interrupted ? "warning" : "danger"}
          compact
        />
      ) : null}

      {build.build_assist ? (
        <InlineNotice tone="info" title="本次构建允许可见浏览器协助">
          如果本机弹出浏览器窗口，请完成页面验证；构建会按现有预算继续。
          构建不会替操作员点击验证码，也不会绕过登录、付费或地区限制。
        </InlineNotice>
      ) : null}

      {build.pending_dependencies.length || permissions.length ? (
        <section
          aria-label="构建等待审批"
          className="rounded-panel border border-warning/25 bg-warning-soft px-4 py-4 sm:px-5"
        >
          <h2 className="flex items-center gap-1.5 text-[15px] leading-6 font-semibold text-warning">
            <ShieldAlert size={15} aria-hidden="true" />
            构建等待审批
          </h2>
          <p className="mt-0.5 text-xs leading-5 text-ink-2">
            构建会话在等待你的决定；批准后会继续执行，拒绝会按拒绝结果继续或结束。处理结果会写回本次构建记录。
          </p>
          <div className="mt-3 space-y-2">
            {build.pending_dependencies.map((requestId) => {
              const detail = dependencyDetails.get(requestId);
              return (
                <div
                  key={requestId}
                  className="flex flex-wrap items-center gap-2 rounded-control border border-warning/20 bg-surface px-3 py-2 text-xs"
                >
                  <span className="font-medium text-ink">
                    {detail?.package ? `依赖 ${detail.package}` : "依赖安装"}
                  </span>
                  {detail?.version ? (
                    <code className="font-mono text-[11px] text-ink-2">
                      @{detail.version}
                    </code>
                  ) : null}
                  <span className="text-ink-3">
                    {detail?.manager
                      ? `${detail.manager} · ${detail.scope ?? "build"}`
                      : requestId}
                  </span>
                  {detail?.reason ? (
                    <p className="w-full text-[11px] leading-5 text-ink-3">
                      {detail.reason}
                    </p>
                  ) : null}
                  {!dependencyInstallerConfigured ? (
                    <p className="w-full text-[11px] leading-5 text-warning">
                      当前服务未配置依赖安装器；请操作者手工安装，批准不会执行安装。
                    </p>
                  ) : null}
                  <div className="ml-auto flex gap-1.5">
                    <Button
                      size="sm"
                      disabled={Boolean(busy) || !dependencyInstallerConfigured}
                      onClick={() => void replyDependency(requestId, "once")}
                    >
                      批准一次
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={Boolean(busy)}
                      onClick={() => void replyDependency(requestId, "reject")}
                    >
                      拒绝
                    </Button>
                  </div>
                </div>
              );
            })}
            {permissions.map((request) => {
              const requestId = String(request.id);
              return (
                <div
                  key={requestId}
                  className="flex flex-wrap items-center gap-2 rounded-control border border-warning/20 bg-surface px-3 py-2 text-xs"
                >
                  <span className="font-medium text-ink">权限请求</span>
                  <code className="font-mono text-[11px] text-ink-2">
                    {String(request.action || "permission")}
                  </code>
                  {request.resource ? (
                    <span className="truncate text-ink-3">
                      {String(request.resource)}
                    </span>
                  ) : null}
                  <div className="ml-auto flex gap-1.5">
                    <Button
                      size="sm"
                      disabled={Boolean(busy)}
                      onClick={() => void replyPermission(requestId, "once")}
                    >
                      允许一次
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={Boolean(busy)}
                      onClick={() => void replyPermission(requestId, "reject")}
                    >
                      拒绝
                    </Button>
                  </div>
                </div>
              );
            })}
          </div>
        </section>
      ) : null}

      {summary}

      <div className="sm:hidden">
        <label className="sr-only" htmlFor="build-view-select">
          切换构建视图
        </label>
        <select
          id="build-view-select"
          className="h-9 w-full rounded-control border border-line-strong bg-surface px-3 text-sm text-ink"
          value={activeView}
          onChange={(event) => setView(event.target.value as BuildView)}
        >
          {BUILD_VIEWS.map((view) => (
            <option key={view} value={view}>
              {BUILD_VIEW_LABELS[view]}
              {tabCounts[view] ? `（${tabCounts[view]}）` : ""}
            </option>
          ))}
        </select>
      </div>

      <div
        className="hidden gap-1 overflow-x-auto border-b border-line sm:flex"
        role="tablist"
        aria-label="构建视图"
      >
        {BUILD_VIEWS.map((view) => {
          const selected = activeView === view;
          const count = tabCounts[view];
          return (
            <button
              key={view}
              id={`build-tab-${view}`}
              type="button"
              role="tab"
              aria-selected={selected}
              aria-controls={`build-panel-${view}`}
              tabIndex={selected ? 0 : -1}
              className={cn(
                "flex shrink-0 items-center gap-1.5 border-b-2 px-3 py-2 text-sm font-semibold transition-colors",
                selected
                  ? "border-accent text-accent"
                  : "border-transparent text-ink-2 hover:text-ink",
              )}
              onClick={() => setView(view)}
              onKeyDown={(event) => handleViewKey(event, view)}
            >
              {BUILD_VIEW_LABELS[view]}
              {count ? (
                <span className="rounded-full bg-surface-sunken px-1.5 text-[10px] leading-[18px] text-ink-3">
                  {count}
                </span>
              ) : null}
            </button>
          );
        })}
      </div>

      {BUILD_VIEWS.map((view) => (
        <section
          key={view}
          id={`build-panel-${view}`}
          role="tabpanel"
          aria-labelledby={`build-tab-${view}`}
          hidden={activeView !== view}
          tabIndex={0}
          className="space-y-5"
        >
          {activeView === view ? panels[view] : null}
        </section>
      ))}

      <ConfirmActionDialog
        open={confirmRebuild}
        title="重新构建规则？"
        description="会按当前默认 1200 秒预算、这次构建的存档、出口和当前模型池新建一次构建；站点已有生效规则时按规则修复处理。旧构建、会话和证据保留。"
        consequence={`${rebuildModelHint}。会产生模型调用和费用；新构建完成后仍需验证和激活，才影响后续采集。继续原会话不会创建新构建。`}
        confirmLabel="重新构建"
        tone="warning"
        busy={rebuildBusy}
        error={rebuildError}
        onOpenChange={(next) => {
          if (!next && !rebuildBusy) setConfirmRebuild(false);
        }}
        onConfirm={() => void runRebuild()}
      />

      <ConfirmActionDialog
        open={confirmRewrite}
        title="全量重写规则？"
        description="会按当前默认 1200 秒预算、这次构建的存档和出口新建一次重写构建；Agent 从站点入口重新分析，可能改变发现源和范围。市场和币种保持不变。旧规则在候选激活前继续生效，旧构建、会话和运行保留。"
        consequence={`${rebuildModelHint}。会产生模型调用和费用；新构建产出候选，仍需验证和激活，不会自动开始采集。`}
        confirmLabel="全量重写"
        tone="warning"
        busy={rewriteBusy}
        error={rewriteError}
        onOpenChange={(next) => {
          if (!next && !rewriteBusy) setConfirmRewrite(false);
        }}
        onConfirm={() => void runRewrite()}
      />

      <ConfirmActionDialog
        open={confirmCandidateRepair}
        title="基于这次候选继续修复？"
        description="会以这次构建的失败候选为起点新建一次修复构建；会沿用上次构建的规则、验证结论和脱敏摘要，回归基线仍是任务当前规则。旧构建、候选、会话和运行保留；新候选激活前旧规则继续生效。"
        consequence={`${rebuildModelHint}。会产生模型调用和费用；新构建仍需验证和激活，不会自动开始采集。`}
        confirmLabel="继续修复"
        tone="warning"
        busy={candidateRepairBusy}
        error={candidateRepairError}
        onOpenChange={(next) => {
          if (!next && !candidateRepairBusy) setConfirmCandidateRepair(false);
        }}
        onConfirm={() => void runCandidateRepair()}
      />

      <ConfirmActionDialog
        open={confirmForkRepair}
        title="沿用旧模型会话继续修复？"
        description="会基于这次构建的旧模型会话创建 fork，并把会话移动到新构建工作区；旧构建、旧会话和旧工作区不被追加。回归基线仍是任务当前规则，新候选激活前旧规则继续生效。"
        consequence={`${rebuildModelHint}。会产生模型调用和费用；fork 继承旧会话上下文，但新输出只写新构建工作区。`}
        confirmLabel="沿用旧会话"
        tone="warning"
        busy={forkRepairBusy}
        error={forkRepairError}
        onOpenChange={(next) => {
          if (!next && !forkRepairBusy) setConfirmForkRepair(false);
        }}
        onConfirm={() => void runForkRepair()}
      />

      <ConfirmActionDialog
        open={confirmStop}
        title="停止本轮？"
        description="会打断当前回合，但保留 OpenCode 会话和工作区；停止后可在下方「继续对话」接着做。"
        consequence="与「取消构建」不同：停止不删除会话，也不会安装候选规则；已产生的中间文件保留。"
        confirmLabel="确认停止本轮"
        tone="warning"
        busy={busy === "stop"}
        error={confirmStopError}
        onOpenChange={(next) => {
          if (!next) setConfirmStop(false);
        }}
        onConfirm={() => void runControl("stop")}
      />

      <ConfirmActionDialog
        open={confirmCancel}
        title="取消这次构建？"
        description="构建会停止，任务回到待接入；已经生成的中间文件和原因会保留。"
        consequence="取消构建不影响已有采集运行和结果；之后可以重新开始构建。"
        confirmLabel="确认取消构建"
        tone="warning"
        busy={busy === "cancel"}
        error={confirmError}
        onOpenChange={(next) => {
          if (!next) setConfirmCancel(false);
        }}
        onConfirm={() => void runControl("cancel")}
      />

      <ConfirmActionDialog
        open={confirmRerun}
        title="创建复跑运行？"
        description={`会新建一个采集运行，使用当前生效规则，覆盖本次修复关联的 ${awaitingFeedbackCount} 条反馈。`}
        consequence="旧运行和结果保留；复跑完成后可在各反馈卡逐条采用结果并关闭反馈。"
        confirmLabel="创建复跑"
        tone="warning"
        busy={rerunBusy}
        error={rerunError}
        onOpenChange={(next) => {
          if (!next && !rerunBusy) setConfirmRerun(false);
        }}
        onConfirm={() => void rerunBuildFeedback()}
      />
    </div>
  );
}
