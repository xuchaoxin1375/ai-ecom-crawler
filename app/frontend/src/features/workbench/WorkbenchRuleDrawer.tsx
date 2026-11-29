import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import * as Dialog from "@radix-ui/react-dialog";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, CheckCircle2, Play, ShieldCheck, Trash2, X } from "lucide-react";
import {
  activateSiteRule,
  getBuild,
  getBuildMessages,
  getRuleVersions,
  getSiteRule,
  getTask,
  getTaskItems,
  startWorkbenchTask,
  updateWorkbenchTask,
  type RuleChangeSummary,
  type RuleVersionRecord,
  type WorkbenchNode,
} from "../../lib/api";
import {
  buildOutcomeLabel,
  buildStateLabel,
  buildTone,
  formatTime,
} from "../../lib/format";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { InlineNotice } from "../../components/ui/InlineNotice";
import { cn } from "../../lib/cn";
import { RuleVersionCleanupDialog } from "../rules/RuleVersionCleanupDialog";
import {
  previewAttributes,
  previewImage,
  previewName,
  previewPrice,
} from "../sites/site";

interface WorkbenchRuleDrawerProps {
  open: boolean;
  node: WorkbenchNode | null;
  readOnly: boolean;
  onClose: () => void;
  onChanged: () => void;
}

type PendingAction = "apply" | "activateOnly" | "updateTask";

function requestId(prefix: string): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return `${prefix}-${crypto.randomUUID()}`;
  }
  return `${prefix}-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function shortText(value: string | undefined, limit = 480): string {
  const text = (value ?? "").replace(/\s+/g, " ").trim();
  if (text.length <= limit) return text;
  return `${text.slice(0, limit)}…`;
}

function validationTone(
  status: string | null | undefined,
): "success" | "warning" | "danger" | "neutral" {
  if (status === "PASSED") return "success";
  if (status === "INCOMPLETE") return "warning";
  if (status === "FAILED") return "danger";
  return "neutral";
}

function validationLabel(status: string | null | undefined): string {
  if (status === "PASSED") return "验证通过";
  if (status === "INCOMPLETE") return "证据不完整";
  if (status === "FAILED") return "验证失败";
  return "等待验证";
}

function candidateChangeText(change: RuleChangeSummary | null | undefined): string {
  const fields = change?.changed_fields ?? [];
  if (!fields.length) return "未提供字段级变更摘要。";
  return fields.join("、");
}

function versionStatusLabel(status: RuleVersionRecord["status"]): string {
  if (status === "active") return "站点生效";
  if (status === "candidate") return "候选";
  if (status === "superseded") return "已被替换";
  if (status === "rejected") return "已放弃";
  return "已停用";
}

function versionStatusTone(
  status: RuleVersionRecord["status"],
): "success" | "warning" | "danger" | "neutral" | "info" {
  if (status === "active") return "success";
  if (status === "candidate") return "info";
  if (status === "superseded") return "warning";
  if (status === "rejected") return "danger";
  return "neutral";
}

function runIsActive(state: string | null | undefined): boolean {
  return Boolean(
    state &&
    ["QUEUED", "RUNNING", "PAUSING", "PAUSED", "CANCEL_REQUESTED"].includes(state),
  );
}

export function WorkbenchRuleDrawer({
  open,
  node,
  readOnly,
  onClose,
  onChanged,
}: WorkbenchRuleDrawerProps) {
  const queryClient = useQueryClient();
  const [pending, setPending] = useState<PendingAction | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const restoredSample = node?.current_run?.sample_url ? node.current_run : null;
  const [sampleUrl, setSampleUrl] = useState(restoredSample?.sample_url ?? "");
  const [sampleTaskId, setSampleTaskId] = useState<string | null>(
    restoredSample?.task_id ?? null,
  );
  const [baselineTaskId, setBaselineTaskId] = useState<string | null>(
    restoredSample?.sample_baseline_task_id ?? null,
  );
  const [sampleBusy, setSampleBusy] = useState(false);
  const [sampleError, setSampleError] = useState("");
  const [sampleNotice, setSampleNotice] = useState("");
  const [pendingVersion, setPendingVersion] = useState<RuleVersionRecord | null>(null);
  const [pendingVersionActivate, setPendingVersionActivate] = useState(false);
  const [versionBusy, setVersionBusy] = useState(false);
  const [cleanupVersion, setCleanupVersion] = useState<RuleVersionRecord | null>(null);
  const [versionOverride, setVersionOverride] = useState<string | null>(null);

  const definition = node?.definition ?? null;
  const siteKey = definition?.site_key ?? "";
  const siteRuleQuery = useQuery({
    queryKey: ["site-rule", siteKey],
    queryFn: ({ signal }) => getSiteRule(siteKey, signal),
    enabled: open && Boolean(siteKey),
  });
  const rule = siteRuleQuery.data ?? null;
  const ruleId = rule?.rule_id ?? definition?.rule_id ?? "";
  const versionsQuery = useQuery({
    queryKey: ["rule-versions", ruleId],
    queryFn: ({ signal }) => getRuleVersions(ruleId, 50, signal),
    enabled: open && Boolean(ruleId),
  });
  const versions = useMemo(
    () =>
      [...(versionsQuery.data?.items ?? [])].sort((left, right) =>
        right.created_at.localeCompare(left.created_at),
      ),
    [versionsQuery.data?.items],
  );
  const candidates = useMemo(
    () =>
      [...(rule?.candidates ?? [])].sort((left, right) =>
        right.created_at.localeCompare(left.created_at),
      ),
    [rule?.candidates],
  );
  const candidate = candidates[0] ?? null;
  const buildId = candidate?.build_id ?? node?.build?.build_id ?? null;
  const buildQuery = useQuery({
    queryKey: ["build", buildId],
    queryFn: ({ signal }) => getBuild(buildId ?? "", signal),
    enabled: open && Boolean(buildId),
  });
  const build = buildQuery.data?.build ?? null;
  const defaultSampleUrl =
    (
      ((candidate?.validation ?? build?.validation)?.candidate_smoke?.product_samples ??
        []) as Array<Record<string, unknown>>
    )
      .map((sample) => String(sample.source_url || ""))
      .find(Boolean) ?? "";
  const effectiveSampleUrl = sampleUrl || defaultSampleUrl;
  const messagesQuery = useQuery({
    queryKey: ["build-messages", buildId],
    queryFn: ({ signal }) => getBuildMessages(buildId ?? "", signal),
    enabled: open && Boolean(buildId),
    retry: false,
  });
  const sampleTaskQuery = useQuery({
    queryKey: ["task", sampleTaskId],
    queryFn: ({ signal }) => getTask(sampleTaskId ?? "", signal),
    enabled: open && Boolean(sampleTaskId),
    refetchInterval: (query) => {
      const state = query.state.data?.state;
      return state && ["FINISHED", "CANCELLED", "FAILED"].includes(state)
        ? false
        : 3000;
    },
  });
  const sampleItemQuery = useQuery({
    queryKey: ["sample-item", sampleTaskId, effectiveSampleUrl],
    queryFn: ({ signal }) =>
      getTaskItems(
        sampleTaskId ?? "",
        "product",
        5,
        0,
        undefined,
        "asc",
        signal,
        true,
        effectiveSampleUrl,
      ),
    enabled: open && Boolean(sampleTaskId && effectiveSampleUrl),
    retry: false,
    refetchInterval: (query) =>
      query.state.data?.items.some((item) => item.state === "DONE") ? false : 3000,
  });
  const baselineItemQuery = useQuery({
    queryKey: ["baseline-item", baselineTaskId, effectiveSampleUrl],
    queryFn: ({ signal }) =>
      getTaskItems(
        baselineTaskId ?? "",
        "product",
        5,
        0,
        undefined,
        "asc",
        signal,
        true,
        effectiveSampleUrl,
      ),
    enabled: open && Boolean(baselineTaskId && effectiveSampleUrl),
    retry: false,
  });

  const active = rule?.active ?? null;
  const taskVersion = versionOverride ?? definition?.rule_version ?? null;
  const targetVersion = candidate?.rule_version ?? active?.rule_version ?? null;
  const needsActivation = Boolean(
    candidate && candidate.rule_version !== active?.rule_version,
  );
  const needsTaskUpdate = Boolean(targetVersion && taskVersion !== targetVersion);
  const activationBlocked = Boolean(
    needsActivation && candidate && candidate.validation_status !== "PASSED",
  );
  const canApply =
    !readOnly && !busy && !activationBlocked && (needsActivation || needsTaskUpdate);
  const currentRunActive = runIsActive(node?.current_run?.state);
  const canStartRun = Boolean(
    node && taskVersion && !currentRunActive && !readOnly && !versionBusy,
  );

  const reasoning = (messagesQuery.data?.timeline ?? [])
    .filter((item) => item.kind === "reasoning" && item.text?.trim())
    .slice(-2)
    .map((item) => shortText(item.text));
  const finalText = shortText(
    [...(messagesQuery.data?.messages ?? [])]
      .reverse()
      .find((message) => message.role === "assistant" && message.text?.trim())?.text,
    420,
  );

  async function apply(action: PendingAction) {
    if (!node || !targetVersion) return;
    setBusy(true);
    setError("");
    setNotice("");
    let activated = false;
    try {
      if (needsActivation && candidate) {
        await activateSiteRule(siteKey, {
          request_id: requestId("rule-activate"),
          rule_id: rule?.rule_id ?? definition?.rule_id ?? null,
          rule_version: candidate.rule_version,
          expected_active_version: active?.rule_version ?? null,
          expected_active_sha256: active?.sha256 ?? null,
          reason: "从工作台规则与修复抽屉激活候选规则",
        });
        activated = true;
        await siteRuleQuery.refetch();
      }
      if (action !== "activateOnly" && needsTaskUpdate) {
        await updateWorkbenchTask(node.node_id, {
          rule_id: rule?.rule_id ?? definition?.rule_id ?? undefined,
          rule_version: targetVersion,
        });
        setVersionOverride(targetVersion);
      }
      await Promise.all([
        siteRuleQuery.refetch(),
        buildQuery.refetch(),
        queryClient.invalidateQueries({ queryKey: ["workbench-tree"] }),
        queryClient.invalidateQueries({ queryKey: ["rules"] }),
      ]);
      onChanged();
      setPending(null);
      setNotice(
        action === "activateOnly"
          ? `候选规则 ${targetVersion} 已激活；任务仍使用 ${taskVersion ?? "原版本"}，可再点击更新任务。`
          : action === "updateTask"
            ? `任务已更新到 ${targetVersion}；下一次运行使用该版本。`
            : `规则 ${targetVersion} 已激活，任务已同步；下一次运行使用该版本。`,
      );
    } catch (exc) {
      const message = exc instanceof Error ? exc.message : String(exc);
      setError(activated ? `规则已激活，但任务未更新：${message}` : message);
      if (activated) void siteRuleQuery.refetch();
    } finally {
      setBusy(false);
    }
  }

  async function applyVersion(version: RuleVersionRecord) {
    if (!node) return;
    setVersionBusy(true);
    setError("");
    setNotice("");
    let activated = false;
    try {
      if (pendingVersionActivate) {
        await activateSiteRule(siteKey, {
          request_id: requestId("rule-version-activate"),
          rule_id: ruleId || null,
          rule_version: version.rule_version,
          expected_active_version: active?.rule_version ?? null,
          expected_active_sha256: active?.sha256 ?? null,
          reason: "从规则版本列表激活并更新任务",
        });
        activated = true;
        await siteRuleQuery.refetch();
      }
      await updateWorkbenchTask(node.node_id, {
        rule_id: ruleId || undefined,
        rule_version: version.rule_version,
      });
      setVersionOverride(version.rule_version);
      await Promise.all([
        siteRuleQuery.refetch(),
        versionsQuery.refetch(),
        queryClient.invalidateQueries({ queryKey: ["workbench-tree"] }),
        queryClient.invalidateQueries({ queryKey: ["rules"] }),
      ]);
      setPendingVersion(null);
      setNotice(
        activated
          ? `规则 ${version.rule_version} 已激活，任务已更新；下一次运行使用该版本。历史运行保留。`
          : `任务已更新到 ${version.rule_version}；下一次运行使用该版本。历史运行保留。`,
      );
      onChanged();
    } catch (exc) {
      const message = exc instanceof Error ? exc.message : String(exc);
      setError(
        activated
          ? `规则已激活，但任务未更新：${message}`
          : `更新任务版本失败：${message}`,
      );
      if (activated) void siteRuleQuery.refetch();
    } finally {
      setVersionBusy(false);
    }
  }

  async function startRunWithTaskRule() {
    if (!node || !taskVersion) return;
    setVersionBusy(true);
    setError("");
    setNotice("");
    try {
      const response = await startWorkbenchTask(node.node_id);
      if (!response.task) {
        throw new Error(response.build?.error || "运行未创建，请检查规则状态");
      }
      await Promise.all([
        queryClient.invalidateQueries({ queryKey: ["workbench-tree"] }),
        queryClient.invalidateQueries({ queryKey: ["workbench-recent"] }),
      ]);
      setNotice(
        `已创建运行 ${response.task.task_id}，使用任务版本 ${taskVersion}。旧运行和旧结果保留。`,
      );
      onChanged();
    } catch (exc) {
      const message = exc instanceof Error ? exc.message : String(exc);
      setError(`新建运行失败：${message}`);
    } finally {
      setVersionBusy(false);
    }
  }

  const title = definition?.domain || node?.name || "规则与修复";
  const buildStateText = build
    ? buildStateLabel(build.state)
    : buildId
      ? "读取中"
      : "暂无";
  const buildValidation = candidate?.validation ?? build?.validation ?? null;
  const changeSummary = candidate?.change_summary ?? build?.change_summary ?? null;
  const changedFields = candidateChangeText(changeSummary);
  const buildIsActiveCandidate = Boolean(
    active &&
    (active.rule_version === build?.candidate_rule?.rule_version ||
      active.rule_version === build?.rule?.rule_version),
  );
  const sampleItem = sampleItemQuery.data?.items[0] ?? null;
  const baselineItem = baselineItemQuery.data?.items[0] ?? null;

  async function startSample() {
    if (!node || !effectiveSampleUrl.trim()) return;
    setSampleBusy(true);
    setSampleError("");
    setSampleNotice("");
    try {
      const baseline = node.current_run?.task_id ?? null;
      const response = await startWorkbenchTask(node.node_id, {
        request_id: requestId("rule-sample"),
        sample_url: effectiveSampleUrl.trim(),
      });
      if (!response.task) {
        throw new Error(
          response.build?.error || "样本运行未创建；请检查规则和站点状态。",
        );
      }
      setBaselineTaskId(baseline);
      setSampleTaskId(response.task.task_id);
      setSampleNotice(
        `样本运行 ${response.task.task_id} 已入队；完成后会在下方与旧任务同 URL 对比。`,
      );
      await queryClient.invalidateQueries({ queryKey: ["workbench-tree"] });
      onChanged();
    } catch (exc) {
      setSampleError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setSampleBusy(false);
    }
  }

  return (
    <>
      <Dialog.Root
        open={open}
        onOpenChange={(next) => {
          if (!next && !busy) onClose();
        }}
      >
        <Dialog.Portal>
          <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-50 bg-ink/35" />
          <Dialog.Content
            className="animate-dialog-in fixed right-0 top-0 z-50 flex h-full w-[min(560px,100vw)] flex-col border-l border-line bg-surface shadow-overlay focus:outline-none"
            aria-describedby={`rule-drawer-description-${node?.node_id ?? "none"}`}
          >
            <header className="flex items-start justify-between gap-4 border-b border-line px-4 py-4 sm:px-5">
              <div className="min-w-0">
                <div className="flex flex-wrap items-center gap-2">
                  <Dialog.Title className="text-[18px] leading-6 font-semibold text-ink">
                    规则与修复
                  </Dialog.Title>
                  {!active ? (
                    <Badge tone="neutral" dot={false}>
                      未生效
                    </Badge>
                  ) : needsTaskUpdate ? (
                    <Badge tone="warning" dot={false}>
                      任务版本落后
                    </Badge>
                  ) : (
                    <Badge tone="success" dot={false}>
                      已同步
                    </Badge>
                  )}
                </div>
                <p
                  id={`rule-drawer-description-${node?.node_id ?? "none"}`}
                  className="mt-1 truncate text-xs text-ink-3"
                  title={title}
                >
                  {title}
                </p>
              </div>
              <Dialog.Close asChild>
                <button
                  type="button"
                  className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control text-ink-3 hover:bg-surface-muted hover:text-ink disabled:opacity-50"
                  aria-label="关闭规则与修复"
                  disabled={busy}
                >
                  <X size={17} aria-hidden="true" />
                </button>
              </Dialog.Close>
            </header>

            <div className="min-h-0 flex-1 overflow-y-auto px-4 py-4 sm:px-5">
              <section
                aria-label="规则状态"
                className="rounded-panel border border-line p-4"
              >
                <div className="grid gap-3 sm:grid-cols-2">
                  <div>
                    <p className="text-[11px] text-ink-3">站点生效规则</p>
                    <p className="mt-1 font-mono text-sm text-ink">
                      {active?.rule_version ?? "未生效"}
                    </p>
                    {active?.activated_at ? (
                      <p className="mt-0.5 text-[11px] text-ink-3">
                        激活于 {formatTime(active.activated_at)}
                      </p>
                    ) : null}
                  </div>
                  <div>
                    <p className="text-[11px] text-ink-3">任务规则</p>
                    <p
                      className={cn(
                        "mt-1 font-mono text-sm",
                        needsTaskUpdate ? "text-warning" : "text-ink",
                      )}
                    >
                      {taskVersion ?? "未绑定"}
                    </p>
                    <p className="mt-0.5 text-[11px] text-ink-3">
                      下一次运行使用任务版本
                    </p>
                  </div>
                </div>
                {needsTaskUpdate ? (
                  <p className="mt-3 rounded-control bg-warning-soft px-3 py-2 text-xs leading-5 text-warning">
                    站点已有更新版本，但任务仍固定在 {taskVersion ?? "原版本"}
                    。激活或更新后，历史结果不会改写。
                  </p>
                ) : null}
                {rule?.retired_at ? (
                  <p className="mt-3 rounded-control bg-danger-soft px-3 py-2 text-xs leading-5 text-danger">
                    站点规则已停用，新的采集运行会被阻止。
                  </p>
                ) : null}
              </section>

              <section
                aria-label="规则版本"
                className="mt-4 rounded-panel border border-line p-4"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <h2 className="text-sm font-semibold text-ink">规则版本</h2>
                    <p className="mt-0.5 text-[11px] text-ink-3">
                      共 {versions.length} 个版本；任务当前 {taskVersion ?? "未绑定"}。
                    </p>
                  </div>
                  {!readOnly ? (
                    <Button
                      size="sm"
                      onClick={() => void startRunWithTaskRule()}
                      disabled={!canStartRun}
                      title={
                        currentRunActive
                          ? "当前任务还有未结束的运行"
                          : !taskVersion
                            ? "任务未绑定规则"
                            : "使用任务当前版本新建运行"
                      }
                    >
                      <Play size={13} aria-hidden="true" />
                      新建运行
                      {taskVersion ? `（${taskVersion}）` : ""}
                    </Button>
                  ) : null}
                </div>

                {versionsQuery.isLoading ? (
                  <p className="mt-2 text-xs text-ink-3">正在读取规则版本…</p>
                ) : versionsQuery.isError ? (
                  <p className="mt-2 text-xs text-danger">
                    规则版本暂时不可读；请打开构建详情或刷新后重试。
                  </p>
                ) : versions.length === 0 ? (
                  <p className="mt-2 text-xs text-ink-3">
                    还没有版本记录；完成一次接入或修复构建后会出现在这里。
                  </p>
                ) : (
                  <div className="mt-3 divide-y divide-line">
                    {versions.map((version) => {
                      const isTaskVersion = version.rule_version === taskVersion;
                      const isActive = version.rule_version === active?.rule_version;
                      const canUse =
                        !readOnly &&
                        !versionBusy &&
                        !isTaskVersion &&
                        version.status !== "rejected" &&
                        version.status !== "retired";
                      return (
                        <div key={version.rule_version} className="py-2.5 first:pt-0">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="font-mono text-xs text-ink">
                              {version.rule_version}
                            </span>
                            <Badge tone={versionStatusTone(version.status)} dot={false}>
                              {versionStatusLabel(version.status)}
                            </Badge>
                            {isTaskVersion ? (
                              <Badge tone="info" dot={false}>
                                当前任务
                              </Badge>
                            ) : null}
                            {isActive ? (
                              <Badge tone="success" dot={false}>
                                站点生效
                              </Badge>
                            ) : null}
                          </div>
                          <p className="mt-1 text-[11px] leading-5 text-ink-3">
                            {version.created_at
                              ? `创建 ${formatTime(version.created_at)}`
                              : ""}
                            {version.activated_at
                              ? ` · 激活 ${formatTime(version.activated_at)}`
                              : ""}
                            {version.source_build_id
                              ? ` · 构建 ${version.source_build_id}`
                              : ""}
                          </p>
                          <div className="mt-1.5 flex flex-wrap items-center gap-2">
                            {version.status === "candidate" && canUse ? (
                              <Button
                                size="sm"
                                variant="secondary"
                                onClick={() => {
                                  setPendingVersion(version);
                                  setPendingVersionActivate(true);
                                }}
                              >
                                激活并设为任务
                              </Button>
                            ) : null}
                            {(version.status === "active" ||
                              version.status === "superseded") &&
                            canUse ? (
                              <Button
                                size="sm"
                                variant="secondary"
                                onClick={() => {
                                  setPendingVersion(version);
                                  setPendingVersionActivate(false);
                                }}
                              >
                                使用此版本
                              </Button>
                            ) : null}
                            {version.source_build_id ? (
                              <Link
                                className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
                                to={`/builds/${encodeURIComponent(
                                  version.source_build_id,
                                )}`}
                                onClick={onClose}
                              >
                                查看构建
                                <ArrowUpRight size={12} aria-hidden="true" />
                              </Link>
                            ) : null}
                            {!readOnly &&
                            !isTaskVersion &&
                            !isActive &&
                            ["candidate", "rejected", "superseded", "retired"].includes(
                              version.status,
                            ) ? (
                              <Button
                                size="sm"
                                variant="ghost"
                                className="text-danger hover:bg-danger-soft hover:text-danger"
                                onClick={() => setCleanupVersion(version)}
                              >
                                <Trash2 size={13} aria-hidden="true" />
                                删除版本…
                              </Button>
                            ) : null}
                          </div>
                        </div>
                      );
                    })}
                  </div>
                )}

                {pendingVersion ? (
                  <div
                    role="alert"
                    className="mt-3 rounded-control border border-warning/25 bg-warning-soft px-3 py-2 text-xs leading-5"
                  >
                    <p className="font-semibold text-warning">
                      {pendingVersionActivate ? "激活并更新任务？" : "更新任务版本？"}
                    </p>
                    <p className="mt-1 text-ink-2">
                      将任务从 {taskVersion ?? "未绑定"} 更新到{" "}
                      {pendingVersion.rule_version}。
                      {pendingVersionActivate
                        ? "站点生效指针也会切换；"
                        : "站点生效指针不变；"}
                      历史运行和结果不会改写。
                    </p>
                    <div className="mt-2 flex flex-wrap gap-2">
                      <Button
                        size="sm"
                        onClick={() => void applyVersion(pendingVersion)}
                        disabled={versionBusy}
                      >
                        {versionBusy ? "处理中…" : "确认"}
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => setPendingVersion(null)}
                        disabled={versionBusy}
                      >
                        取消
                      </Button>
                    </div>
                  </div>
                ) : null}

                <p className="mt-3 text-[11px] leading-5 text-ink-3">
                  历史运行不会改写。需要删除旧版本数据时，先新建运行，成功后在旧运行详情使用“清理数据…”。
                  {node?.current_run ? (
                    <>
                      {" "}
                      <Link
                        className="font-medium text-accent hover:underline"
                        to={`/tasks/${encodeURIComponent(node.current_run.task_id)}`}
                        onClick={onClose}
                      >
                        打开当前运行
                      </Link>
                    </>
                  ) : null}
                </p>
              </section>

              <section className="mt-4 rounded-panel border border-line p-4">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <h2 className="text-sm font-semibold text-ink">最近修复</h2>
                    <p className="mt-0.5 text-[11px] text-ink-3">
                      {buildId ? `构建 ${buildId}` : "还没有关联的修复构建"}
                    </p>
                  </div>
                  <div className="flex flex-wrap items-center gap-1.5">
                    <Badge
                      tone={build ? buildTone(build.state, build.outcome) : "neutral"}
                      dot={false}
                    >
                      {buildStateText}
                    </Badge>
                    <Badge tone={validationTone(buildValidation?.status)} dot={false}>
                      {validationLabel(buildValidation?.status)}
                    </Badge>
                  </div>
                </div>

                {candidate || build ? (
                  <div className="mt-3 space-y-2 text-xs leading-5 text-ink-2">
                    {candidate ? (
                      <p>
                        候选 <span className="font-mono">{candidate.rule_version}</span>
                        {candidate.created_at
                          ? ` · ${formatTime(candidate.created_at)}`
                          : ""}
                      </p>
                    ) : buildIsActiveCandidate ? (
                      <p>
                        本次修复已成为当前生效版本{" "}
                        <span className="font-mono">{active?.rule_version}</span>。
                      </p>
                    ) : (
                      <p>本次构建没有可激活候选。</p>
                    )}
                    <p>
                      变更字段：<span className="text-ink">{changedFields}</span>
                    </p>
                    {buildValidation?.candidate_smoke ? (
                      <p>
                        冒烟：{buildValidation.candidate_smoke.valid_products} 有效 /{" "}
                        {buildValidation.candidate_smoke.failed_products} 失败
                        {buildValidation.status_reasons?.length
                          ? ` · ${buildValidation.status_reasons.join("；")}`
                          : ""}
                      </p>
                    ) : null}
                    {build ? (
                      <p>
                        构建：{build.state}
                        {build.outcome ? ` / ${buildOutcomeLabel(build.outcome)}` : ""}
                        {build.finished_at ? ` · ${formatTime(build.finished_at)}` : ""}
                      </p>
                    ) : null}
                    {activationBlocked ? (
                      <p className="rounded-control bg-danger-soft px-3 py-2 text-danger">
                        候选验证状态为 {candidate?.validation_status ?? "未提供"}
                        ，暂不能激活；请打开构建详情查看原因。
                      </p>
                    ) : null}
                  </div>
                ) : (
                  <p className="mt-3 text-xs leading-5 text-ink-3">
                    还没有关联的修复构建；修复完成后会在这里显示验证和激活入口。
                  </p>
                )}

                <div className="mt-3 flex flex-wrap gap-3">
                  {buildId ? (
                    <Link
                      className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
                      to={`/builds/${encodeURIComponent(buildId)}`}
                      onClick={onClose}
                    >
                      打开构建详情与完整 Trace
                      <ArrowUpRight size={13} aria-hidden="true" />
                    </Link>
                  ) : null}
                </div>
              </section>

              <section className="mt-4 rounded-panel border border-line p-4">
                <div className="flex items-center gap-2">
                  <ShieldCheck size={15} className="text-ink-3" aria-hidden="true" />
                  <h2 className="text-sm font-semibold text-ink">模型修复摘要</h2>
                </div>
                {messagesQuery.isLoading ? (
                  <p className="mt-2 text-xs text-ink-3">正在读取构建输出…</p>
                ) : messagesQuery.isError ? (
                  <p className="mt-2 text-xs text-ink-3">
                    构建输出暂时不可读；可在构建详情查看完整日志。
                  </p>
                ) : reasoning.length || finalText ? (
                  <div className="mt-2 space-y-3 text-xs leading-5 text-ink-2">
                    {reasoning.length ? (
                      <div>
                        <p className="text-[11px] font-medium text-ink-3">思考片段</p>
                        {reasoning.map((item, index) => (
                          <p key={`reasoning-${index}`} className="mt-1 break-words">
                            {item}
                          </p>
                        ))}
                      </div>
                    ) : null}
                    {finalText ? (
                      <div>
                        <p className="text-[11px] font-medium text-ink-3">模型结论</p>
                        <p className="mt-1 break-words">{finalText}</p>
                      </div>
                    ) : null}
                  </div>
                ) : (
                  <p className="mt-2 text-xs leading-5 text-ink-3">
                    {build && !build.reasoning_capture_enabled
                      ? "本次构建未开启模型思考记录；可查看构建详情中的工具调用和可见消息。"
                      : "本次构建没有可展示的思考片段。"}
                  </p>
                )}
              </section>

              <section className="mt-4 rounded-panel border border-line p-4">
                <h2 className="text-sm font-semibold text-ink">样本验证</h2>
                <p className="mt-1 text-xs leading-5 text-ink-3">
                  用当前生效规则定向跑 1 件商品，并与旧任务同 URL 对比。
                </p>
                {needsTaskUpdate ? (
                  <p className="mt-2 rounded-control bg-warning-soft px-3 py-2 text-xs leading-5 text-warning">
                    先更新任务到生效版本，再运行样本，否则样本仍使用旧规则。
                  </p>
                ) : null}
                <div className="mt-2 flex flex-col gap-2 sm:flex-row">
                  <input
                    type="url"
                    className="h-10 min-w-0 flex-1 rounded-control border border-line bg-surface px-3 text-xs text-ink outline-none focus:border-accent focus:ring-2 focus:ring-accent/20"
                    value={effectiveSampleUrl}
                    onChange={(event) => setSampleUrl(event.target.value)}
                    placeholder="https://example.com/product.html"
                    aria-label="样本商品 URL"
                    disabled={sampleBusy}
                  />
                  <Button
                    size="sm"
                    variant="primary"
                    disabled={
                      readOnly ||
                      sampleBusy ||
                      !effectiveSampleUrl.trim() ||
                      !active ||
                      needsTaskUpdate
                    }
                    onClick={() => void startSample()}
                  >
                    {sampleBusy ? "启动中…" : "跑 1 件样本"}
                  </Button>
                </div>
                {sampleError ? (
                  <p className="mt-2 rounded-control bg-danger-soft px-3 py-2 text-xs leading-5 text-danger">
                    {sampleError}
                  </p>
                ) : null}
                {sampleNotice ? (
                  <p className="mt-2 rounded-control bg-success-soft px-3 py-2 text-xs leading-5 text-success">
                    {sampleNotice}
                  </p>
                ) : null}
                {sampleTaskId ? (
                  <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-ink-3">
                    <Link
                      className="font-medium text-accent hover:underline"
                      to={`/tasks/${encodeURIComponent(sampleTaskId)}`}
                    >
                      查看样本运行 {sampleTaskId}
                    </Link>
                    <span>状态：{sampleTaskQuery.data?.state ?? "QUEUED"}</span>
                  </div>
                ) : null}
                {sampleItem?.state === "DONE" ? (
                  <div className="mt-3 overflow-x-auto">
                    <table className="w-full min-w-[420px] text-left text-xs">
                      <thead className="text-[11px] text-ink-3">
                        <tr>
                          <th className="w-16 pb-1 font-medium">字段</th>
                          <th className="pb-1 font-medium">旧任务</th>
                          <th className="pb-1 font-medium">样本运行</th>
                        </tr>
                      </thead>
                      <tbody className="align-top text-ink-2">
                        {[
                          [
                            "名称",
                            baselineItem ? previewName(baselineItem) : "旧运行无此 URL",
                            previewName(sampleItem),
                          ],
                          [
                            "价格",
                            baselineItem ? previewPrice(baselineItem) : "—",
                            previewPrice(sampleItem),
                          ],
                          [
                            "属性",
                            baselineItem ? previewAttributes(baselineItem) || "—" : "—",
                            previewAttributes(sampleItem) || "—",
                          ],
                          [
                            "主图",
                            baselineItem ? previewImage(baselineItem) || "—" : "—",
                            previewImage(sampleItem) || "—",
                          ],
                        ].map(([label, before, after]) => (
                          <tr key={label} className="border-t border-line">
                            <th className="py-1.5 pr-2 font-medium text-ink-3">
                              {label}
                            </th>
                            <td className="max-w-[180px] break-words py-1.5 pr-2">
                              {before}
                            </td>
                            <td className="max-w-[180px] break-words py-1.5">
                              {after}
                            </td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                ) : sampleTaskId ? (
                  <p className="mt-2 text-xs text-ink-3">
                    样本运行中，完成后自动显示新旧对比。
                  </p>
                ) : null}
              </section>

              {error ? (
                <div className="mt-4">
                  <ErrorNotice compact title="操作失败" message={error} />
                </div>
              ) : null}
              {notice ? (
                <div className="mt-4">
                  <InlineNotice tone="success" title="已完成">
                    {notice}
                  </InlineNotice>
                </div>
              ) : null}

              {pending ? (
                <div
                  role="alertdialog"
                  aria-label="确认规则变更"
                  className="mt-4 rounded-panel border border-warning/30 bg-warning-soft p-4"
                >
                  <p className="text-sm font-semibold text-ink">
                    {pending === "activateOnly"
                      ? "仅激活候选规则？"
                      : "应用规则并更新任务？"}
                  </p>
                  <p className="mt-1 text-xs leading-5 text-ink-2">
                    站点规则将切换到 <span className="font-mono">{targetVersion}</span>
                    {pending !== "activateOnly"
                      ? `，任务同步到同一版本；下一次运行使用 ${targetVersion}。`
                      : "；任务保持当前版本。"}
                    历史运行和导出不会被改写。
                  </p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    <Button
                      size="sm"
                      variant="primary"
                      disabled={busy}
                      onClick={() => void apply(pending)}
                    >
                      {busy ? "处理中…" : "确认"}
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      disabled={busy}
                      onClick={() => setPending(null)}
                    >
                      取消
                    </Button>
                  </div>
                </div>
              ) : null}
            </div>

            <footer className="border-t border-line px-4 py-3 sm:px-5">
              {readOnly ? (
                <p className="text-xs text-ink-3">
                  当前服务为只读模式，不能激活或更新任务。
                </p>
              ) : (
                <div className="flex flex-wrap items-center gap-2">
                  {!active ? (
                    <span className="text-xs text-ink-3">
                      站点尚无生效规则，请先完成构建。
                    </span>
                  ) : needsActivation ? (
                    <>
                      <Button
                        size="sm"
                        variant="primary"
                        disabled={!canApply}
                        onClick={() => setPending("apply")}
                      >
                        激活并更新任务
                      </Button>
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={!canApply}
                        onClick={() => setPending("activateOnly")}
                      >
                        仅激活
                      </Button>
                    </>
                  ) : needsTaskUpdate ? (
                    <Button
                      size="sm"
                      variant="primary"
                      disabled={!canApply}
                      onClick={() => setPending("updateTask")}
                    >
                      更新任务到 {targetVersion}
                    </Button>
                  ) : (
                    <span className="inline-flex items-center gap-1.5 text-xs text-success">
                      <CheckCircle2 size={14} aria-hidden="true" />
                      任务已使用当前生效规则
                    </span>
                  )}
                  {buildId ? (
                    <Link
                      className="ml-auto text-xs font-medium text-accent hover:underline"
                      to={`/builds/${encodeURIComponent(buildId)}`}
                      onClick={onClose}
                    >
                      查看构建详情
                    </Link>
                  ) : null}
                </div>
              )}
            </footer>
          </Dialog.Content>
        </Dialog.Portal>
      </Dialog.Root>
      {cleanupVersion ? (
        <RuleVersionCleanupDialog
          open={Boolean(cleanupVersion)}
          ruleId={cleanupVersion.rule_id}
          ruleVersion={cleanupVersion.rule_version}
          onOpenChange={(open) => {
            if (!open) setCleanupVersion(null);
          }}
          onCompleted={(result) => {
            setNotice(
              result.moved_to_trash
                ? `规则版本 ${result.rule_version} 已移入回收站。`
                : `规则版本 ${result.rule_version} 已彻底删除。`,
            );
            void versionsQuery.refetch();
            void siteRuleQuery.refetch();
            onChanged();
          }}
        />
      ) : null}
    </>
  );
}
