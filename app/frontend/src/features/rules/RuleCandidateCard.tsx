import { useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle,
  Ban,
  Check,
  RotateCcw,
  ShieldCheck,
  Trash2,
  X,
} from "lucide-react";
import {
  activateSiteRule,
  activateWorkbenchTaskRule,
  getRuleVersion,
  getSiteRule,
  getWorkbenchTaskRules,
  rejectRuleVersion,
  restoreSiteRule,
  retireSiteRule,
  rollbackSiteRule,
  type RuleChangeSummary,
  type RuleCleanupResult,
  type RuleValidation,
  type SiteRuleCandidate,
} from "../../lib/api";
import {
  candidateActivationBlockedReason,
  validationActivationBlockedReason,
} from "../sites/site";
import { RuleEvidence } from "./RuleEvidence";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { InlineNotice } from "../../components/ui/InlineNotice";
import { ConfirmActionDialog } from "../../components/ui/ConfirmActionDialog";
import { RuleVersionCleanupDialog } from "./RuleVersionCleanupDialog";

interface RuleCandidateCardProps {
  siteKey: string;
  ruleId: string | null;
  ruleVersion: string | null;
  originTaskId?: string | null;
  originTaskName?: string | null;
  validation?: RuleValidation | null;
  change?: RuleChangeSummary | null;
  sourceVersion?: string | null;
  feedbackId?: string | null;
  disabled?: boolean;
  onChanged?: () => void;
}

type PendingAction = "activate" | "reject" | "rollback" | "retire" | "restore";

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

export function RuleCandidateCard({
  siteKey,
  ruleId,
  ruleVersion,
  originTaskId = null,
  originTaskName = null,
  validation,
  change,
  sourceVersion,
  feedbackId,
  disabled = false,
  onChanged,
}: RuleCandidateCardProps) {
  const queryClient = useQueryClient();
  const [pending, setPending] = useState<PendingAction | null>(null);
  const [busy, setBusy] = useState<PendingAction | "">("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [cleaned, setCleaned] = useState(false);
  const [cleanupOpen, setCleanupOpen] = useState(false);

  const siteRuleQuery = useQuery({
    queryKey: ["site-rule", siteKey],
    queryFn: ({ signal }) => getSiteRule(siteKey, signal),
    enabled: Boolean(siteKey && ruleVersion && !originTaskId),
  });
  const taskRulesQuery = useQuery({
    queryKey: ["workbench-task-rules", originTaskId ?? ""],
    queryFn: ({ signal }) => getWorkbenchTaskRules(originTaskId ?? "", signal),
    enabled: Boolean(originTaskId && ruleVersion),
  });
  const versionQuery = useQuery({
    queryKey: ["rule-version", ruleId ?? "", ruleVersion ?? ""],
    queryFn: ({ signal }) => getRuleVersion(ruleId ?? "", ruleVersion ?? "", signal),
    enabled: Boolean(ruleId && ruleVersion && !cleaned),
    retry: false,
  });

  if (!ruleVersion) return null;

  const siteRule = siteRuleQuery.data;
  const taskRules = taskRulesQuery.data;
  const active = originTaskId
    ? (taskRules?.current ?? null)
    : (siteRule?.active ?? null);
  const candidate = originTaskId
    ? (taskRules?.candidates.find((item) => item.rule_version === ruleVersion) ?? null)
    : (siteRule?.candidates.find((item) => item.rule_version === ruleVersion) ?? null);
  const isRetired = Boolean(siteRule?.retired_at);
  const isPointerRetired = isRetired && active?.rule_version === ruleVersion;
  const isActive = active?.rule_version === ruleVersion && !isRetired;
  const versionStatus = cleaned ? null : (versionQuery.data?.status ?? null);
  const status = validation?.status ?? candidate?.validation_status ?? null;
  const siteCandidate = candidate
    ? "build_id" in candidate
      ? candidate
      : {
          ...candidate,
          build_id:
            (candidate as { source_build_id?: string | null }).source_build_id ?? null,
        }
    : null;
  const blocker = siteCandidate
    ? candidateActivationBlockedReason(siteCandidate as SiteRuleCandidate)
    : validationActivationBlockedReason(validation);
  const canActivate =
    Boolean(candidate) &&
    !isActive &&
    !blocker &&
    !disabled &&
    !busy &&
    Boolean(ruleId);
  const canReject =
    !originTaskId &&
    Boolean(candidate) &&
    !isActive &&
    !disabled &&
    !busy &&
    Boolean(ruleId);
  const canRestore = !originTaskId && isPointerRetired && !disabled && !busy;
  const canRollback = !originTaskId && isActive && !disabled && !busy;
  const canRetire = !originTaskId && isActive && !disabled && !busy;
  const canCleanup =
    !originTaskId &&
    !cleaned &&
    !isActive &&
    !isPointerRetired &&
    (versionStatus === "candidate" || versionStatus === "rejected") &&
    !busy;

  async function runAction(action: PendingAction) {
    if (!ruleVersion) return;
    setBusy(action);
    setError("");
    setNotice("");
    try {
      if (action === "activate") {
        if (!ruleId) throw new Error("缺少规则 ID，无法激活候选版本。");
        if (originTaskId) {
          await activateWorkbenchTaskRule(originTaskId, {
            request_id: requestId("task-rule-activate"),
            rule_version: ruleVersion,
            expected_current_version: active?.rule_version ?? null,
            expected_current_sha256: active?.sha256 ?? null,
            feedback_id: feedbackId ?? null,
            reason: "从构建详情应用到任务",
          });
          setNotice("任务规则已更新；旧运行会标记为基于旧规则。");
        } else {
          await activateSiteRule(siteKey, {
            request_id: requestId("rule-activate"),
            rule_id: ruleId,
            rule_version: ruleVersion,
            expected_active_version: active?.rule_version ?? null,
            expected_active_sha256: active?.sha256 ?? null,
            feedback_id: feedbackId ?? null,
            reason: "从构建详情人工激活候选规则",
          });
          setNotice("候选规则已激活；旧运行会标记为基于旧规则。");
        }
      } else if (action === "reject") {
        if (!ruleId) throw new Error("缺少规则 ID，无法放弃候选版本。");
        await rejectRuleVersion(ruleId, ruleVersion, {
          reason: "从构建详情放弃候选规则",
          feedback_id: feedbackId ?? null,
          retry: false,
        });
        setNotice("候选规则已放弃；站点当前生效版本不变。");
      } else if (action === "retire") {
        await retireSiteRule(siteKey, {
          request_id: requestId("rule-retire"),
          expected_active_version: active?.rule_version ?? null,
          expected_active_sha256: active?.sha256 ?? null,
          reason: "从构建详情停用站点规则",
        });
        setNotice("站点规则已停用；新任务和采集会被阻止，已有任务和结果保留。");
      } else if (action === "restore") {
        await restoreSiteRule(siteKey, {
          request_id: requestId("rule-restore"),
          expected_active_version: active?.rule_version ?? null,
          expected_active_sha256: active?.sha256 ?? null,
          reason: "从构建详情恢复站点规则",
        });
        setNotice("站点规则已恢复；新任务和采集可以继续使用这个版本。");
      } else {
        await rollbackSiteRule(siteKey, {
          request_id: requestId("rule-rollback"),
          expected_active_version: active?.rule_version ?? null,
          reason: "从构建详情回滚站点规则",
        });
        setNotice("站点规则已回滚到上一版本。");
      }
      setPending(null);
      await siteRuleQuery.refetch();
      if (originTaskId) await taskRulesQuery.refetch();
      void versionQuery.refetch();
      void queryClient.invalidateQueries({ queryKey: ["builds"] });
      void queryClient.invalidateQueries({ queryKey: ["task-feedback"] });
      void queryClient.invalidateQueries({ queryKey: ["site-feedback"] });
      onChanged?.();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy("");
    }
  }

  function handleCleanupCompleted(result: RuleCleanupResult) {
    setCleaned(true);
    setNotice(
      result.moved_to_trash
        ? "规则版本已移入回收站；构建记录保留版本号和哈希。"
        : result.file_removed
          ? "规则版本已彻底删除；构建记录保留版本号和哈希。"
          : `规则账本已清理，但文件残留：${result.residual_path ?? result.path}`,
    );
    void siteRuleQuery.refetch();
    void queryClient.invalidateQueries({ queryKey: ["builds"] });
    void queryClient.invalidateQueries({ queryKey: ["trash"] });
    onChanged?.();
  }

  return (
    <>
      <section
        aria-label="规则候选"
        className="rounded-panel border border-line bg-surface px-4 py-4 sm:px-5"
      >
        <div className="flex flex-wrap items-start justify-between gap-3 border-b border-line pb-3">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <h2 className="text-[17px] leading-6 font-semibold text-ink">
                {originTaskId ? "规则更新" : "规则候选"}
              </h2>
              <Badge
                tone={
                  cleaned
                    ? "neutral"
                    : isPointerRetired
                      ? "danger"
                      : isActive
                        ? "success"
                        : candidate
                          ? "warning"
                          : "neutral"
                }
                dot={false}
              >
                {cleaned
                  ? "已清理"
                  : isPointerRetired
                    ? "已停用"
                    : isActive
                      ? originTaskId
                        ? "当前规则"
                        : "已激活"
                      : candidate
                        ? originTaskId
                          ? "待更新"
                          : "等待激活"
                        : "未安装候选"}
              </Badge>
              <Badge tone={validationTone(status)} dot={false}>
                {validationLabel(status)}
              </Badge>
            </div>
            <p className="mt-1 text-xs leading-5 text-ink-3">
              来源 {sourceVersion || "—"} → {originTaskId ? "更新" : "候选"}{" "}
              {ruleVersion}
              {ruleId ? ` · ${ruleId}` : ""}
              {originTaskId ? ` · 任务 ${originTaskName || originTaskId}` : ""}
            </p>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            {canActivate ? (
              <Button
                size="sm"
                variant={isPointerRetired ? "secondary" : "primary"}
                onClick={() => {
                  setError("");
                  setPending("activate");
                }}
              >
                <ShieldCheck size={13} aria-hidden="true" />
                {originTaskId ? "更新任务规则" : "激活规则"}
              </Button>
            ) : null}
            {canRestore ? (
              <Button
                size="sm"
                variant="primary"
                onClick={() => {
                  setError("");
                  setPending("restore");
                }}
              >
                <ShieldCheck size={13} aria-hidden="true" />
                恢复站点规则
              </Button>
            ) : null}
            {canRollback ? (
              <Button
                size="sm"
                onClick={() => {
                  setError("");
                  setPending("rollback");
                }}
              >
                <RotateCcw size={13} aria-hidden="true" />
                回滚到上一版本
              </Button>
            ) : null}
            {canRetire ? (
              <Button
                size="sm"
                variant="ghost"
                onClick={() => {
                  setError("");
                  setPending("retire");
                }}
              >
                <Ban size={13} aria-hidden="true" />
                停用站点规则
              </Button>
            ) : null}
            {canReject ? (
              <Button
                size="sm"
                variant="ghost"
                onClick={() => {
                  setError("");
                  setPending("reject");
                }}
              >
                <X size={13} aria-hidden="true" />
                放弃候选
              </Button>
            ) : null}
            {canCleanup ? (
              <Button size="sm" variant="ghost" onClick={() => setCleanupOpen(true)}>
                <Trash2 size={13} aria-hidden="true" />
                清理版本…
              </Button>
            ) : null}
          </div>
        </div>

        <div className="pt-3">
          {siteRuleQuery.isPending ? (
            <p className="text-xs leading-5 text-ink-3">正在读取站点规则…</p>
          ) : null}
          {siteRuleQuery.isError ? (
            <ErrorNotice
              title="读取站点规则失败"
              message={
                siteRuleQuery.error instanceof Error
                  ? siteRuleQuery.error.message
                  : "无法读取当前生效版本和候选列表。"
              }
              compact
              onRetry={() => void siteRuleQuery.refetch()}
            />
          ) : null}
          {cleaned ? (
            <p className="text-xs leading-5 text-ink-2">
              规则版本已清理；构建记录保留版本号和哈希，任务规则指针不受影响。
            </p>
          ) : null}
          {siteRule && !candidate && !isActive && !isPointerRetired && !cleaned ? (
            <p className="text-xs leading-5 text-ink-3">
              站点当前没有列出这个候选版本；可能已激活、已放弃，或属于旧构建。
            </p>
          ) : null}
          {isPointerRetired ? (
            <p className="text-xs leading-5 text-ink-2">
              站点规则已停用；新任务和采集会被阻止。活跃运行继续使用锁定规则。可直接恢复当前版本，或激活候选版本。
            </p>
          ) : null}
          {isActive ? (
            <p className="text-xs leading-5 text-ink-2">
              {originTaskId
                ? "任务当前使用这条规则。历史运行和结果不会改写。"
                : "站点当前使用这个版本。回滚只改站点指针，旧运行、旧规则和候选版本都会保留。"}
            </p>
          ) : null}
          {candidate && !isActive ? (
            <p className="text-xs leading-5 text-ink-2">
              {originTaskId
                ? "更新前当前规则继续生效；更新后旧运行会标记为基于旧规则，新运行使用当前规则。"
                : "激活前旧版本继续生效；激活后旧运行会标记为“结果基于旧规则”，新运行使用新版本。"}
            </p>
          ) : null}
          {blocker && !isActive ? (
            <p className="mt-2 flex items-start gap-1.5 rounded-control border border-warning/25 bg-warning-soft px-3 py-2 text-xs leading-5 text-warning">
              <AlertTriangle className="mt-0.5 shrink-0" size={13} aria-hidden="true" />
              {blocker}
            </p>
          ) : null}
          <RuleEvidence change={change} validation={validation} className="mt-2" />
        </div>
      </section>

      {notice ? (
        <InlineNotice tone="success" onDismiss={() => setNotice("")}>
          <span className="inline-flex items-center gap-1.5">
            <Check size={13} aria-hidden="true" />
            {notice}
          </span>
        </InlineNotice>
      ) : null}
      {error && !pending ? (
        <ErrorNotice title="规则操作失败" message={error} compact />
      ) : null}

      <ConfirmActionDialog
        open={pending !== null}
        title={
          pending === "activate"
            ? originTaskId
              ? "更新任务规则？"
              : "激活候选规则？"
            : pending === "reject"
              ? "放弃候选规则？"
              : pending === "retire"
                ? "停用站点规则？"
                : pending === "restore"
                  ? "恢复站点规则？"
                  : "回滚站点规则？"
        }
        description={
          pending === "activate"
            ? originTaskId
              ? `任务 ${originTaskName || originTaskId} 的当前规则将从 ${active?.rule_version || "未配置"} 更新为 ${ruleVersion}。`
              : `站点将从 ${active?.rule_version || "未配置"} 切换到 ${ruleVersion}。`
            : pending === "reject"
              ? `候选 ${ruleVersion} 会被标记为放弃，不会成为生效版本。`
              : pending === "retire"
                ? `站点将停止使用 ${active?.rule_version || ruleVersion} 创建新任务和采集。`
                : pending === "restore"
                  ? `站点将重新启用 ${active?.rule_version || ruleVersion}，后续任务和采集可以继续使用。`
                  : `站点将从 ${active?.rule_version || "当前版本"} 回到上一生效版本。`
        }
        consequence={
          pending === "activate"
            ? originTaskId
              ? "只替换任务当前规则；同站其他任务、站点指针和旧运行不变。下一次运行使用新规则，旧结果保留并标记为基于旧规则。"
              : "激活只切换站点规则指针；任务绑定不会自动更新。要在任务的下一次运行使用新版本，请在任务工作台的「规则与修复」中更新任务。旧运行保留并标记为基于旧规则，不会删除旧结果。"
            : pending === "reject"
              ? "当前生效版本不变；候选文件和历史构建保留，反馈会按放弃结果处理。"
              : pending === "retire"
                ? "活跃运行会继续按锁定规则完成；活跃构建需先取消或结束。规则版本、构建历史和已有结果都会保留，可恢复当前版本或激活候选。"
                : pending === "restore"
                  ? "恢复只解除站点停用指针并清除停用标记；规则版本、运行历史和已有结果不变。"
                  : "回滚只改站点指针；当前版本、候选版本、旧运行和旧结果都会保留。"
        }
        confirmLabel={
          pending === "activate"
            ? originTaskId
              ? "更新任务规则"
              : "激活规则"
            : pending === "reject"
              ? "放弃候选"
              : pending === "retire"
                ? "停用规则"
                : pending === "restore"
                  ? "恢复规则"
                  : "确认回滚"
        }
        tone={pending === "reject" || pending === "retire" ? "danger" : "warning"}
        busy={Boolean(busy)}
        error={pending ? error : ""}
        onOpenChange={(next) => {
          if (!next && !busy) {
            setPending(null);
            setError("");
          }
        }}
        onConfirm={() => {
          if (pending) void runAction(pending);
        }}
      />
      <RuleVersionCleanupDialog
        open={cleanupOpen}
        ruleId={ruleId ?? ""}
        ruleVersion={ruleVersion}
        onOpenChange={setCleanupOpen}
        onCompleted={handleCleanupCompleted}
      />
    </>
  );
}
