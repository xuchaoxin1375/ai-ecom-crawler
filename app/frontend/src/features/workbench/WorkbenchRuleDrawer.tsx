import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import * as Dialog from "@radix-ui/react-dialog";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowUpRight, CheckCircle2, ShieldCheck, X } from "lucide-react";
import {
  activateSiteRule,
  getBuild,
  getBuildMessages,
  getSiteRule,
  updateWorkbenchTask,
  type RuleChangeSummary,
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

  const definition = node?.definition ?? null;
  const siteKey = definition?.site_key ?? "";
  const siteRuleQuery = useQuery({
    queryKey: ["site-rule", siteKey],
    queryFn: ({ signal }) => getSiteRule(siteKey, signal),
    enabled: open && Boolean(siteKey),
  });
  const rule = siteRuleQuery.data ?? null;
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
  const messagesQuery = useQuery({
    queryKey: ["build-messages", buildId],
    queryFn: ({ signal }) => getBuildMessages(buildId ?? "", signal),
    enabled: open && Boolean(buildId),
    retry: false,
  });

  const active = rule?.active ?? null;
  const taskVersion = definition?.rule_version ?? null;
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
          ? `候选规则 ${targetVersion} 已激活；任务定义仍使用 ${taskVersion ?? "原版本"}，可再点击更新任务。`
          : action === "updateTask"
            ? `任务定义已更新到 ${targetVersion}；下一次运行使用该版本。`
            : `规则 ${targetVersion} 已激活，任务定义已同步；下一次运行使用该版本。`,
      );
    } catch (exc) {
      const message = exc instanceof Error ? exc.message : String(exc);
      setError(activated ? `规则已激活，但任务定义未更新：${message}` : message);
      if (activated) void siteRuleQuery.refetch();
    } finally {
      setBusy(false);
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

  return (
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
                  <p className="text-[11px] text-ink-3">任务定义规则</p>
                  <p
                    className={cn(
                      "mt-1 font-mono text-sm",
                      needsTaskUpdate ? "text-warning" : "text-ink",
                    )}
                  >
                    {taskVersion ?? "未绑定"}
                  </p>
                  <p className="mt-0.5 text-[11px] text-ink-3">
                    下一次运行使用任务定义版本
                  </p>
                </div>
              </div>
              {needsTaskUpdate ? (
                <p className="mt-3 rounded-control bg-warning-soft px-3 py-2 text-xs leading-5 text-warning">
                  站点已有更新版本，但任务定义仍固定在 {taskVersion ?? "原版本"}
                  。激活或更新后，历史结果不会改写。
                </p>
              ) : null}
              {rule?.retired_at ? (
                <p className="mt-3 rounded-control bg-danger-soft px-3 py-2 text-xs leading-5 text-danger">
                  站点规则已停用，新的采集运行会被阻止。
                </p>
              ) : null}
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
                    ? `，任务定义同步到同一版本；下一次运行使用 ${targetVersion}。`
                    : "；任务定义保持当前版本。"}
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
  );
}
