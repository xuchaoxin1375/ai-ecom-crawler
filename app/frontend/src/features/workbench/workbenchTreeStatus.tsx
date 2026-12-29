import type { ReactNode } from "react";
import {
  Activity,
  Circle,
  CircleAlert,
  CircleCheck,
  CircleDashed,
  CircleSlash,
  CircleX,
  Clock3,
  FlaskConical,
  GitBranchPlus,
  LoaderCircle,
  Pause,
  Plug,
  RotateCcw,
} from "lucide-react";
import type { WorkbenchNode } from "../../lib/api";
import {
  formatNumber,
  stopDetailCodeLabel,
  stopReasonLabel,
  taskStatusLabel,
  taskStatusTone,
  type Tone,
} from "../../lib/format";

export interface WorkbenchTreeStatus {
  key: string;
  label: string;
  tone: Tone;
  icon: ReactNode;
  /** The status alone is something the operator should look at. */
  attention: boolean;
}

export interface WorkbenchTreeFlag {
  key: string;
  label: string;
  tone: Tone;
}

export interface WorkbenchTreeActions {
  ruleReady: boolean;
  buildActive: boolean;
  buildCandidate: boolean;
  buildFailed: boolean;
  canStart: boolean;
}

export interface WorkbenchTreeSummary {
  status: WorkbenchTreeStatus;
  flags: WorkbenchTreeFlag[];
  detail: string;
  /** Percent for in-flight runs; null when the run has no total to compare. */
  percent: number | null;
  /** Short suffix after the status word, for example `43%` or `等待`. */
  sub: string;
  /** Latest-run number shown in the compact view. */
  volume: number | null;
  volumeTitle: string;
  showProgress: boolean;
  needsAttention: boolean;
}

const BUILD_ACTIVE_STATES = new Set([
  "QUEUED",
  "RUNNING",
  "PAUSING",
  "PAUSED",
  "CANCEL_REQUESTED",
]);

const RUN_ACTIVE_STATES = new Set(["RUNNING", "PAUSING", "PAUSED", "CANCELLING"]);

const TASK_ACTIVE_STATES = new Set([
  "QUEUED",
  "RUNNING",
  "PAUSING",
  "PAUSED",
  "CANCELLING",
]);

function amount(value: number | undefined): number {
  const parsed = Number(value || 0);
  return Number.isFinite(parsed) ? parsed : 0;
}

function status(
  key: string,
  label: string,
  tone: Tone,
  icon: ReactNode,
  attention = false,
): WorkbenchTreeStatus {
  return { key, label, tone, icon, attention };
}

const STATUS = {
  running: status(
    "running",
    "运行中",
    "info",
    <Activity size={13} className="text-info" aria-hidden="true" />,
  ),
  queued: status(
    "queued",
    "排队中",
    "warning",
    <Clock3 size={13} className="text-warning" aria-hidden="true" />,
  ),
  pausing: status(
    "pausing",
    "暂停中",
    "warning",
    <Pause size={13} className="text-warning" aria-hidden="true" />,
  ),
  paused: status(
    "paused",
    "已暂停",
    "warning",
    <Pause size={13} className="text-warning" aria-hidden="true" />,
    true,
  ),
  cancelling: status(
    "cancelling",
    "取消中",
    "warning",
    <LoaderCircle size={13} className="text-warning" aria-hidden="true" />,
  ),
  completed: status(
    "completed",
    "完成",
    "success",
    <CircleCheck size={13} className="text-success" aria-hidden="true" />,
  ),
  partial: status(
    "partial",
    "部分完成",
    "warning",
    <CircleAlert size={13} className="text-warning" aria-hidden="true" />,
    true,
  ),
  failed: status(
    "failed",
    "失败",
    "danger",
    <CircleX size={13} className="text-danger" aria-hidden="true" />,
    true,
  ),
  cancelled: status(
    "cancelled",
    "已取消",
    "neutral",
    <CircleSlash size={13} className="text-ink-3" aria-hidden="true" />,
  ),
  continued: status(
    "continued",
    "可续采",
    "warning",
    <RotateCcw size={13} className="text-warning" aria-hidden="true" />,
    true,
  ),
  onboarding: status(
    "onboarding",
    "待接入",
    "warning",
    <Plug size={13} className="text-warning" aria-hidden="true" />,
    true,
  ),
  building: status(
    "building",
    "构建中",
    "info",
    <LoaderCircle
      size={13}
      className="text-info motion-safe:animate-spin"
      aria-hidden="true"
    />,
  ),
  buildReady: status(
    "build-ready",
    "待激活",
    "warning",
    <GitBranchPlus size={13} className="text-warning" aria-hidden="true" />,
    true,
  ),
  buildFailed: status(
    "build-failed",
    "构建失败",
    "danger",
    <CircleAlert size={13} className="text-danger" aria-hidden="true" />,
    true,
  ),
  sampleOnly: status(
    "sample-only",
    "仅有样本",
    "neutral",
    <FlaskConical size={13} className="text-ink-3" aria-hidden="true" />,
  ),
  notStarted: status(
    "not-started",
    "未开始",
    "neutral",
    <Circle size={13} className="text-ink-3" aria-hidden="true" />,
  ),
  ended: status(
    "ended",
    "已结束",
    "neutral",
    <CircleDashed size={13} className="text-ink-3" aria-hidden="true" />,
  ),
} as const;

function runStatus(
  run: NonNullable<WorkbenchNode["current_run"]>,
): WorkbenchTreeStatus {
  switch (run.state) {
    case "RUNNING":
      return STATUS.running;
    case "QUEUED":
      return STATUS.queued;
    case "PAUSING":
      return STATUS.pausing;
    case "PAUSED":
      return STATUS.paused;
    case "CANCELLING":
      return STATUS.cancelling;
    case "FINISHED":
      if (run.outcome === "COMPLETED") return STATUS.completed;
      if (run.outcome === "PARTIAL") return STATUS.partial;
      if (run.outcome === "FAILED") return STATUS.failed;
      if (run.outcome === "CANCELLED") return STATUS.cancelled;
      return STATUS.ended;
    case "CANCELLED":
      return STATUS.cancelled;
    default:
      return status(
        `run-${run.state}`,
        taskStatusLabel(run.state, run.outcome),
        taskStatusTone(run.state, run.outcome),
        <CircleDashed size={13} className="text-ink-3" aria-hidden="true" />,
      );
  }
}

/** Build and rule gates shared by the row quick action and the row menu. */
export function workbenchTreeActions(node: WorkbenchNode): WorkbenchTreeActions {
  const run = node.current_run;
  const runState = run?.state ?? null;
  const ruleReady = Boolean(node.definition?.rule_version);
  const build = node.build;
  const buildActive = Boolean(build && BUILD_ACTIVE_STATES.has(build.state));
  const buildCandidate = Boolean(
    build &&
    build.state === "FINISHED" &&
    build.outcome === "succeeded" &&
    (ruleReady
      ? build.rule_version && build.rule_version !== node.active_rule_version
      : true),
  );
  const buildFailed = Boolean(
    build && build.state === "FINISHED" && build.outcome !== "succeeded",
  );
  const canStart =
    !buildActive &&
    (ruleReady
      ? !run || (!TASK_ACTIVE_STATES.has(runState ?? "") && runState !== null)
      : !buildCandidate && !buildFailed);
  return { ruleReady, buildActive, buildCandidate, buildFailed, canStart };
}

/**
 * Derives the primary status and the small exception flags for one task row.
 * Build and onboarding states win over run states because a task without a
 * usable rule cannot start; a repair build stays secondary so the existing run
 * keeps its own status.
 */
export function workbenchTreeSummary(node: WorkbenchNode): WorkbenchTreeSummary {
  const run = node.current_run;
  const counts = run?.counts ?? {};
  const processed = amount(counts.processed_products);
  const total = amount(counts.product_candidates) || amount(counts.discovered_urls);
  const percent =
    total > 0 ? Math.min(100, Math.round((processed / total) * 100)) : null;
  const actions = workbenchTreeActions(node);
  const { ruleReady, buildActive, buildCandidate, buildFailed } = actions;
  const currentData = amount(node.data_count);
  const manual = node.rule_kind === "manual";
  const manualRecords = amount(counts.records);

  let primary: WorkbenchTreeStatus;
  if (buildActive) {
    primary = STATUS.building;
  } else if (!ruleReady) {
    if (buildFailed) primary = STATUS.buildFailed;
    else if (buildCandidate) primary = STATUS.buildReady;
    else primary = STATUS.onboarding;
  } else if (run?.can_continue) {
    primary = STATUS.continued;
  } else if (run) {
    primary = runStatus(run);
  } else if (node.latest_sample_run) {
    primary = STATUS.sampleOnly;
  } else {
    primary = STATUS.notStarted;
  }

  let detail = "";
  if (buildActive) {
    detail = ruleReady ? "正在修复规则" : "正在生成接入规则";
  } else if (!ruleReady) {
    if (buildFailed) detail = "构建失败，可重试";
    else if (buildCandidate) detail = "构建成功，待激活规则";
    else detail = "还没有可用规则";
  } else if (!run) {
    if (node.latest_sample_run) detail = "只有样本记录";
    else if (buildFailed) detail = "最近一次构建失败";
    else if (buildCandidate) detail = "有新规则等待确认";
    else
      detail = `${manual ? "通用采集 · " : ""}规则 v${node.definition?.rule_version ?? "—"}`;
  } else if (run.can_continue) {
    detail =
      total > 0
        ? `${formatNumber(processed)} / ${formatNumber(total)}`
        : "保留已采数据继续采集";
  } else if (RUN_ACTIVE_STATES.has(run.state) || run.state === "QUEUED") {
    detail = manual
      ? manualRecords > 0
        ? `已记录 ${formatNumber(manualRecords)}`
        : ""
      : total > 0
        ? `${formatNumber(processed)} / ${formatNumber(total)}`
        : processed > 0
          ? `已处理 ${formatNumber(processed)}`
          : "";
  } else if (run.state === "FINISHED") {
    if (run.outcome === "COMPLETED" || run.outcome === "PARTIAL") {
      const valid =
        currentData || (manual ? manualRecords : amount(counts.valid_products));
      const failed = amount(counts.failed_products);
      detail = manual
        ? `记录 ${formatNumber(valid)}`
        : `数据 ${formatNumber(valid)}${failed ? ` · 失败 ${formatNumber(failed)}` : ""}`;
    } else if (run.outcome === "FAILED") {
      detail =
        stopDetailCodeLabel(run.stop_detail_code) ||
        (run.stop_reason ? stopReasonLabel(run.stop_reason) : "") ||
        "运行失败";
    } else if (run.outcome === "CANCELLED") {
      detail = "最近一次运行已取消";
    } else {
      detail = "最近一次运行已结束";
    }
  } else if (run.state === "CANCELLED") {
    detail = "最近一次运行已取消";
  }

  const flags: WorkbenchTreeFlag[] = [];
  if (buildFailed && ruleReady) {
    flags.push({ key: "build-failed", label: "构建失败", tone: "danger" });
  }
  if (node.data_validity === "STALE_RULE") {
    flags.push({ key: "stale", label: "旧规则数据", tone: "danger" });
  } else if (node.result_stale) {
    flags.push({ key: "stale", label: "旧数据", tone: "danger" });
  }
  if (buildCandidate && ruleReady) {
    flags.push({ key: "build-ready", label: "待激活", tone: "warning" });
  } else if (node.needs_update) {
    flags.push({ key: "update", label: "规则更新", tone: "warning" });
  }
  if (run?.can_continue) {
    const reason = run.stop_reason ? stopReasonLabel(run.stop_reason) : "";
    flags.push({
      key: "continue",
      label: reason && reason !== primary.label ? reason : "可续采",
      tone: "warning",
    });
  }

  const visibleFlags = flags.slice(0, 2);

  let volume: number | null = null;
  let volumeTitle = "最近一次运行没有数据";
  const hasProcessed = run ? counts.processed_products !== undefined : false;
  const hasValid = run ? counts.valid_products !== undefined : false;
  const hasFailed = run ? counts.failed_products !== undefined : false;
  if (run) {
    if (manual) {
      volume = currentData > 0 ? currentData : manualRecords || null;
      volumeTitle = run.state === "FINISHED" ? "任务当前记录" : "最近一次运行已记录";
    } else if (run.can_continue) {
      volume = hasProcessed ? processed : null;
      volumeTitle = "最近一次运行已处理";
    } else if (run.state === "FINISHED") {
      if (run.outcome === "FAILED") {
        volume = hasFailed ? amount(counts.failed_products) : null;
        volumeTitle = "最近一次运行失败项";
      } else if (run.outcome === "CANCELLED") {
        volume = hasProcessed ? processed : null;
        volumeTitle = "最近一次运行已处理";
      } else {
        volume =
          currentData > 0
            ? currentData
            : hasValid
              ? amount(counts.valid_products)
              : null;
        volumeTitle = "任务当前数据";
      }
    } else if (run.state === "QUEUED") {
      volume = processed > 0 ? processed : null;
      volumeTitle = "最近一次运行已处理";
    } else {
      volume = hasProcessed ? processed : null;
      volumeTitle = "最近一次运行已处理";
    }
  }

  let sub = "";
  if (primary.key === "onboarding") sub = "无规则";
  else if (primary.key === "build-ready") sub = "构建成功";
  else if (primary.key === "building") sub = "生成中";
  else if (primary.key === "build-failed") sub = "可重试";
  else if (primary.key === "not-started") sub = "待启动";
  else if (run?.state === "QUEUED") sub = "等待";
  else if (
    run &&
    (run.can_continue || RUN_ACTIVE_STATES.has(run.state)) &&
    percent !== null
  ) {
    sub = `${percent}%`;
  } else if (
    run?.state === "FINISHED" &&
    (run.outcome === "COMPLETED" || run.outcome === "PARTIAL") &&
    volume !== null
  ) {
    // Completed rows put the finished count where a live run shows its
    // percentage, matching the compact "word + number" status column.
    sub = `${formatNumber(volume)} ${manual ? "条" : "件"}`;
  }

  return {
    status: primary,
    flags: visibleFlags,
    detail,
    percent,
    sub,
    volume,
    volumeTitle,
    showProgress: Boolean(
      run && (run.can_continue || RUN_ACTIVE_STATES.has(run.state)) && percent !== null,
    ),
    needsAttention: primary.attention || visibleFlags.length > 0,
  };
}

/** Tailwind text colour for a status or flag tone. */
export const TREE_TONE_TEXT: Record<Tone, string> = {
  neutral: "text-ink-3",
  success: "text-success",
  warning: "text-warning",
  danger: "text-danger",
  info: "text-info",
};

/** Tailwind background colour for the 2px row progress line. */
export const TREE_TONE_BG: Record<Tone, string> = {
  neutral: "bg-line-strong",
  success: "bg-success",
  warning: "bg-warning",
  danger: "bg-danger",
  info: "bg-info",
};
