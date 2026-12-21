import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import * as Dialog from "@radix-ui/react-dialog";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, CheckCircle2, Play, X } from "lucide-react";
import {
  activateWorkbenchTaskRule,
  getBuild,
  getWorkbenchTaskRules,
  type RuleChangeSummary,
  type WorkbenchNode,
  type WorkbenchStartResponse,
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
import { WorkbenchRuleSampleSection } from "./WorkbenchRuleSampleSection";
import { WorkbenchStartDialog } from "./WorkbenchStartDialogs";

interface WorkbenchRuleDrawerProps {
  open: boolean;
  node: WorkbenchNode | null;
  readOnly: boolean;
  onClose: () => void;
  onChanged: () => void;
}

type PendingAction = "apply";

function requestId(prefix: string): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return `${prefix}-${crypto.randomUUID()}`;
  }
  return `${prefix}-${Date.now()}-${Math.random().toString(16).slice(2)}`;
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
  const [startOpen, setStartOpen] = useState(false);

  const definition = node?.definition ?? null;
  const taskRulesQuery = useQuery({
    queryKey: ["workbench-task-rules", node?.node_id ?? ""],
    queryFn: ({ signal }) => getWorkbenchTaskRules(node?.node_id ?? "", signal),
    enabled: open && Boolean(node?.node_id),
  });
  const taskRules = taskRulesQuery.data ?? null;
  const active = taskRules?.current ?? null;
  const candidates = useMemo(
    () =>
      [...(taskRules?.candidates ?? [])]
        .map((item) => ({ ...item, build_id: item.source_build_id }))
        .sort((left, right) => right.created_at.localeCompare(left.created_at)),
    [taskRules?.candidates],
  );
  const pendingUpdate =
    taskRules?.pending_update ??
    candidates.find((item) => item.validation_status === "PASSED") ??
    null;
  const latestCandidate = taskRules?.latest_candidate
    ? {
        ...taskRules.latest_candidate,
        build_id: taskRules.latest_candidate.source_build_id,
      }
    : (candidates[0] ?? null);
  const candidate = latestCandidate;
  const buildId = latestCandidate?.build_id ?? node?.build?.build_id ?? null;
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

  const taskVersion = active?.rule_version ?? definition?.rule_version ?? null;
  const targetVersion = pendingUpdate?.rule_version ?? null;
  const needsActivation = Boolean(pendingUpdate);
  const activationBlocked = Boolean(
    pendingUpdate && pendingUpdate.validation_status !== "PASSED",
  );
  const canApply = !readOnly && !busy && !activationBlocked && Boolean(targetVersion);
  const currentRunActive = runIsActive(node?.current_run?.state);
  const canStartRun = Boolean(
    node && taskVersion && !currentRunActive && !readOnly && !busy,
  );

  async function apply() {
    if (!node || !targetVersion) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await activateWorkbenchTaskRule(node.node_id, {
        request_id: requestId("task-rule-activate"),
        rule_version: targetVersion,
        expected_current_version: active?.rule_version ?? null,
        expected_current_sha256: active?.sha256 ?? null,
        reason: "从工作台规则与修复抽屉更新任务规则",
      });
      await Promise.all([
        taskRulesQuery.refetch(),
        buildQuery.refetch(),
        queryClient.invalidateQueries({ queryKey: ["workbench-tree"] }),
        queryClient.invalidateQueries({ queryKey: ["task-feedback"] }),
        queryClient.invalidateQueries({ queryKey: ["site-feedback"] }),
      ]);
      onChanged();
      setPending(null);
      setNotice("任务规则已更新；下一次运行使用当前规则，历史运行和结果保留。");
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy(false);
    }
  }

  async function handleStartFinished(response: WorkbenchStartResponse) {
    if (!response.task) {
      throw new Error(response.build?.error || "运行未创建，请检查规则状态");
    }
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ["workbench-tree"] }),
      queryClient.invalidateQueries({ queryKey: ["workbench-recent"] }),
    ]);
    setNotice(
      `已创建运行 ${response.task.task_id}，使用任务当前规则。旧运行和旧结果保留。`,
    );
    setError("");
    onChanged();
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
                      未绑定
                    </Badge>
                  ) : needsActivation ? (
                    <Badge tone="warning" dot={false}>
                      规则更新待确认
                    </Badge>
                  ) : (
                    <Badge tone="success" dot={false}>
                      当前规则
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
                    <p className="text-[11px] text-ink-3">任务规则身份</p>
                    <p className="mt-1 break-all font-mono text-xs text-ink-2">
                      {definition?.rule_id || "未绑定"}
                    </p>
                  </div>
                  <div>
                    <p className="text-[11px] text-ink-3">当前规则</p>
                    <p
                      className={cn(
                        "mt-1 font-mono text-sm",
                        needsActivation ? "text-warning" : "text-ink",
                      )}
                    >
                      {taskVersion || "未绑定"}
                    </p>
                    <p className="mt-0.5 text-[11px] text-ink-3">
                      {active?.activated_at
                        ? `更新于 ${formatTime(active.activated_at)}；运行自动使用当前规则`
                        : "运行自动使用当前规则"}
                    </p>
                  </div>
                </div>
                {needsActivation ? (
                  <p className="mt-3 rounded-control bg-warning-soft px-3 py-2 text-xs leading-5 text-warning">
                    任务有新的规则更新 {pendingUpdate?.rule_version ?? ""}，当前仍使用{" "}
                    {taskVersion || "原规则"}。确认后替换，历史结果不会改写。
                  </p>
                ) : null}
              </section>

              <section
                aria-label="规则更新"
                className="mt-4 rounded-panel border border-line p-4"
              >
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <h2 className="text-sm font-semibold text-ink">规则更新</h2>
                    <p className="mt-0.5 text-[11px] text-ink-3">
                      {needsActivation
                        ? `有 1 条规则更新待确认；当前 ${taskVersion || "未绑定"}。`
                        : "没有待确认的规则更新。"}
                    </p>
                  </div>
                  {!readOnly ? (
                    <Button
                      size="sm"
                      onClick={() => setStartOpen(true)}
                      disabled={!canStartRun}
                      title={
                        currentRunActive
                          ? "当前任务还有未结束的运行"
                          : !taskVersion
                            ? "任务未绑定规则"
                            : "使用任务当前规则新建运行"
                      }
                    >
                      <Play size={13} aria-hidden="true" />
                      新建运行
                    </Button>
                  ) : null}
                </div>

                {taskRulesQuery.isLoading ? (
                  <p className="mt-2 text-xs text-ink-3">正在读取任务规则…</p>
                ) : taskRulesQuery.isError ? (
                  <p className="mt-2 text-xs text-danger">
                    任务规则暂时不可读；请打开构建详情或刷新后重试。
                  </p>
                ) : pendingUpdate ? (
                  <div className="mt-3 rounded-control border border-warning/25 bg-warning-soft px-3 py-3 text-xs leading-5">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="font-mono text-ink">
                        {pendingUpdate.rule_version}
                      </span>
                      <Badge tone="success" dot={false}>
                        验证通过
                      </Badge>
                    </div>
                    <p className="mt-1 text-ink-3">
                      {pendingUpdate.created_at
                        ? `构建于 ${formatTime(pendingUpdate.created_at)}`
                        : ""}
                      {pendingUpdate.source_build_id
                        ? ` · 构建 ${pendingUpdate.source_build_id}`
                        : ""}
                    </p>
                    <div className="mt-2 flex flex-wrap items-center gap-2">
                      <Button
                        size="sm"
                        variant="primary"
                        disabled={!canApply}
                        onClick={() => setPending("apply")}
                      >
                        更新任务规则
                      </Button>
                      {pendingUpdate.source_build_id ? (
                        <Link
                          className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
                          to={`/builds/${encodeURIComponent(
                            pendingUpdate.source_build_id,
                          )}`}
                          onClick={onClose}
                        >
                          查看构建
                          <ArrowUpRight size={12} aria-hidden="true" />
                        </Link>
                      ) : null}
                    </div>
                  </div>
                ) : latestCandidate ? (
                  <p className="mt-3 text-xs leading-5 text-ink-3">
                    最近一次构建的规则更新未通过验证；当前规则不变。
                    {latestCandidate.source_build_id ? (
                      <>
                        {" "}
                        <Link
                          className="font-medium text-accent hover:underline"
                          to={`/builds/${encodeURIComponent(
                            latestCandidate.source_build_id,
                          )}`}
                          onClick={onClose}
                        >
                          查看构建
                        </Link>
                      </>
                    ) : null}
                  </p>
                ) : (
                  <p className="mt-3 text-xs leading-5 text-ink-3">
                    完成修复或重写构建并通过验证后，规则更新会出现在这里。
                  </p>
                )}

                <p className="mt-3 text-[11px] leading-5 text-ink-3">
                  历史运行不会改写。需要释放旧数据空间时，在运行详情使用“清理数据…”。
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
                        规则更新{" "}
                        <span className="font-mono">{candidate.rule_version}</span>
                        {candidate.created_at
                          ? ` · ${formatTime(candidate.created_at)}`
                          : ""}
                      </p>
                    ) : buildIsActiveCandidate ? (
                      <p>
                        本次修复已更新当前规则{" "}
                        <span className="font-mono">{active?.rule_version}</span>。
                      </p>
                    ) : (
                      <p>本次构建没有可应用的规则更新。</p>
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
                        规则更新验证状态为 {candidate?.validation_status ?? "未提供"}
                        ，暂不能应用；请打开构建详情查看原因。
                      </p>
                    ) : null}
                  </div>
                ) : (
                  <p className="mt-3 text-xs leading-5 text-ink-3">
                    还没有关联的修复构建；修复完成后会在这里显示验证和规则更新入口。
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
                <h2 className="text-sm font-semibold text-ink">规则版本</h2>
                <p className="mt-1 text-xs leading-5 text-ink-3">
                  完整版本列表、源码和“切换到指定版本”在任务详情的「规则」页签；这里只保留快速入口。
                </p>
                <div className="mt-3 flex flex-wrap gap-2">
                  {node ? (
                    <Link
                      className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
                      to={`/workbench/tasks/${encodeURIComponent(node.node_id)}?view=rules`}
                      onClick={onClose}
                    >
                      打开全部规则版本
                      <ArrowUpRight size={12} aria-hidden="true" />
                    </Link>
                  ) : null}
                  {buildId ? (
                    <Link
                      className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
                      to={`/builds/${encodeURIComponent(buildId)}`}
                      onClick={onClose}
                    >
                      查看构建详情
                      <ArrowUpRight size={12} aria-hidden="true" />
                    </Link>
                  ) : null}
                </div>
              </section>

              {node ? (
                <WorkbenchRuleSampleSection
                  nodeId={node.node_id}
                  currentRun={node.current_run ?? null}
                  taskVersion={active ? taskVersion : null}
                  readOnly={readOnly}
                  defaultSampleUrl={defaultSampleUrl}
                  onChanged={onChanged}
                />
              ) : null}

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
                  <p className="text-sm font-semibold text-ink">更新任务规则？</p>
                  <p className="mt-1 text-xs leading-5 text-ink-2">
                    任务当前规则将更新为{" "}
                    <span className="font-mono">{targetVersion}</span>
                    ；下一次运行使用新规则，历史运行和结果不会改写。
                  </p>
                  <div className="mt-3 flex flex-wrap gap-2">
                    <Button
                      size="sm"
                      variant="primary"
                      disabled={busy}
                      onClick={() => void apply()}
                    >
                      {busy ? "处理中…" : "确认更新"}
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
                  当前服务为只读模式，不能更新任务规则。
                </p>
              ) : (
                <div className="flex flex-wrap items-center gap-2">
                  {!active ? (
                    <span className="text-xs text-ink-3">
                      任务尚无当前规则，请先完成接入构建。
                    </span>
                  ) : needsActivation ? (
                    <Button
                      size="sm"
                      variant="primary"
                      disabled={!canApply}
                      onClick={() => setPending("apply")}
                    >
                      更新任务规则
                    </Button>
                  ) : (
                    <span className="inline-flex items-center gap-1.5 text-xs text-success">
                      <CheckCircle2 size={14} aria-hidden="true" />
                      任务已使用当前规则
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
      <WorkbenchStartDialog
        open={startOpen}
        nodeId={node?.node_id ?? null}
        readOnly={readOnly}
        onOpenChange={setStartOpen}
        onStarted={handleStartFinished}
      />
    </>
  );
}
