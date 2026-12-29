import { useState, type RefObject } from "react";
import * as Dialog from "@radix-ui/react-dialog";
import { Link } from "react-router-dom";
import { X } from "lucide-react";
import {
  publishManualDraft,
  type ManualDocument,
  type ManualPublishResult,
  type ManualTrial,
  type ManualTrialIssue,
} from "../../lib/api";
import { ApiError } from "../../lib/apiCore";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { Textarea } from "../../components/ui/Input";
import { fieldEntries } from "./manualDocument";
import { issueHelp, issuePathFieldKey, parseApiIssues } from "./manualUi";

interface ManualPublishDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  nodeId: string;
  draftId: string;
  document: ManualDocument;
  trial: ManualTrial | null;
  trialStale: boolean;
  dirty: boolean;
  readOnly: boolean;
  revision: number;
  preflightBlockers: ManualTrialIssue[];
  preflightWarnings: ManualTrialIssue[];
  onLocate: (issue: ManualTrialIssue) => void;
  onPublished?: (result: ManualPublishResult) => void;
  returnFocusRef?: RefObject<HTMLElement | null>;
}

function IssueLines({
  issues,
  tone,
  onLocate,
}: {
  issues: ManualTrialIssue[];
  tone: "blocker" | "warning";
  onLocate?: (issue: ManualTrialIssue) => void;
}) {
  if (!issues.length) return null;
  return (
    <ul className="space-y-1.5">
      {issues.map((issue, index) => {
        const fieldKey = issue.field ?? issuePathFieldKey(issue.path);
        return (
          <li
            key={`${issue.code}-${issue.path}-${index}`}
            className={
              tone === "blocker"
                ? "rounded-control border border-danger/25 bg-danger-soft/50 px-2.5 py-2 text-xs leading-5"
                : "rounded-control border border-warning/25 bg-warning-soft/40 px-2.5 py-2 text-xs leading-5"
            }
          >
            <div className="flex flex-wrap items-center gap-1.5">
              <code className="font-mono text-[11px] font-semibold text-ink-2">
                {issue.code}
              </code>
              {issue.path ? (
                <span
                  className="truncate font-mono text-[10px] text-ink-3"
                  title={issue.path}
                >
                  {issue.path}
                </span>
              ) : null}
              {onLocate ? (
                <Button
                  size="sm"
                  variant="secondary"
                  className="ml-auto h-7 px-2 text-[11px]"
                  onClick={() => onLocate(issue)}
                >
                  {fieldKey ? "定位字段" : "定位问题"}
                </Button>
              ) : null}
            </div>
            <p className="mt-0.5 text-ink-2">{issue.message}</p>
            {issueHelp(issue.code) ? (
              <p className="mt-0.5 text-[11px] text-ink-3">{issueHelp(issue.code)}</p>
            ) : null}
          </li>
        );
      })}
    </ul>
  );
}

export function ManualPublishDialog({
  open,
  onOpenChange,
  nodeId,
  draftId,
  document,
  trial,
  trialStale,
  dirty,
  readOnly,
  revision,
  preflightBlockers,
  preflightWarnings,
  onLocate,
  onPublished,
  returnFocusRef,
}: ManualPublishDialogProps) {
  const [note, setNote] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [serverBlockers, setServerBlockers] = useState<ManualTrialIssue[] | null>(null);
  const [serverWarnings, setServerWarnings] = useState<ManualTrialIssue[] | null>(null);
  const [result, setResult] = useState<ManualPublishResult | null>(null);

  const blockers = serverBlockers ?? preflightBlockers;
  const warnings = serverWarnings ?? preflightWarnings;
  const columns = fieldEntries(document).map(({ key, field }) => field.output || key);
  const canConfirm = !readOnly && !busy && blockers.length === 0 && !result;
  const reasonDisabled = readOnly
    ? "只读服务不能发布候选版本。"
    : blockers.length > 0
      ? `还有 ${blockers.length} 个阻断项，确认按钮已禁用；先处理后再试。`
      : "";

  function reset() {
    setNote("");
    setError("");
    setServerBlockers(null);
    setServerWarnings(null);
    setResult(null);
    setBusy(false);
  }

  function handleOpenChange(next: boolean) {
    if (!next && busy) return;
    if (!next) reset();
    onOpenChange(next);
  }

  async function submit() {
    if (!canConfirm) return;
    setBusy(true);
    setError("");
    setServerBlockers(null);
    setServerWarnings(null);
    try {
      const published = await publishManualDraft(draftId, note);
      setResult(published);
      onPublished?.(published);
    } catch (exc) {
      if (exc instanceof ApiError && exc.code === "PUBLISH_BLOCKED") {
        const details = exc.details;
        const rawBlockers = Array.isArray(details.blockers)
          ? details.blockers
          : Array.isArray(details.issues)
            ? details.issues
            : [];
        const rawWarnings = Array.isArray(details.warnings) ? details.warnings : [];
        const mappedBlockers = parseApiIssues({ issues: rawBlockers });
        const mappedWarnings = parseApiIssues({ issues: rawWarnings });
        setServerBlockers(
          mappedBlockers.length
            ? mappedBlockers
            : [
                {
                  path: "",
                  code: "PUBLISH_BLOCKED",
                  message: exc.message,
                  severity: "blocker",
                },
              ],
        );
        setServerWarnings(mappedWarnings);
      } else {
        setError(exc instanceof Error ? exc.message : String(exc));
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog.Root open={open} onOpenChange={handleOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-50 bg-ink/35" />
        <Dialog.Content
          className="animate-dialog-in fixed left-1/2 top-1/2 z-50 flex max-h-[92dvh] w-[min(680px,calc(100vw-24px))] -translate-x-1/2 -translate-y-1/2 flex-col overflow-hidden rounded-overlay border border-line bg-surface shadow-overlay focus:outline-none"
          onCloseAutoFocus={(event) => {
            const target = returnFocusRef?.current;
            if (!target) return;
            event.preventDefault();
            target.focus();
          }}
        >
          <header className="flex shrink-0 items-start justify-between gap-4 border-b border-line px-4 py-4 sm:px-6">
            <div className="min-w-0">
              <Dialog.Title className="text-[20px] leading-7 font-semibold tracking-[-0.01em] text-ink">
                {result ? "候选版本已生成" : "保存候选版本"}
              </Dialog.Title>
              <Dialog.Description className="mt-1 text-sm leading-6 text-ink-2">
                {result
                  ? "候选版本写入任务规则账本，不会自动激活，也不会自动启动运行。"
                  : `将基于已保存修订 r${revision} 生成候选版本；本操作不会保存未提交的草稿修改。`}
              </Dialog.Description>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control text-ink-3 hover:bg-surface-muted hover:text-ink"
                aria-label="关闭保存候选版本对话框"
                disabled={busy}
              >
                <X size={17} aria-hidden="true" />
              </button>
            </Dialog.Close>
          </header>

          <div className="min-h-0 flex-1 space-y-4 overflow-y-auto px-4 py-4 sm:px-6">
            {result ? (
              <div className="space-y-4">
                <div className="rounded-panel border border-success/25 bg-success-soft/60 px-3 py-3">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-mono text-sm font-semibold text-ink">
                      {result.rule_version}
                    </span>
                    <Badge tone={result.deduped ? "info" : "success"} dot={false}>
                      {result.deduped ? "已存在同内容候选（去重）" : "新候选版本"}
                    </Badge>
                    <span
                      className="font-mono text-[10px] text-ink-3"
                      title={result.sha256}
                    >
                      {result.sha256.slice(0, 12)}…
                    </span>
                  </div>
                  <p className="mt-1 text-xs leading-5 text-ink-2">
                    来源：草稿 {draftId} · 试跑 {result.trial_id}
                    。确认后前往规则版本页激活；激活仍会再次校验试跑证据与任务目标。
                  </p>
                </div>
                {result.warnings.length ? (
                  <div>
                    <h3 className="text-sm font-semibold text-warning">
                      已写入版本说明的警告
                    </h3>
                    <div className="mt-2">
                      <IssueLines issues={result.warnings} tone="warning" />
                    </div>
                  </div>
                ) : null}
                <div className="flex flex-wrap items-center gap-2 rounded-control border border-line bg-surface-muted px-3 py-2 text-xs leading-5 text-ink-2">
                  <span>发布不会自动激活，也不会自动启动运行。</span>
                  <Button asChild size="sm" variant="primary" className="ml-auto">
                    <Link
                      to={`/workbench/tasks/${encodeURIComponent(nodeId)}?view=rules&rule_version=${encodeURIComponent(result.rule_version)}`}
                    >
                      去规则版本页激活
                    </Link>
                  </Button>
                </div>
              </div>
            ) : (
              <>
                <div className="grid gap-3 sm:grid-cols-2">
                  <div className="rounded-panel border border-line bg-surface-muted px-3 py-2.5">
                    <p className="text-[11px] font-medium text-ink-3">输出列</p>
                    <p className="mt-1 break-words text-xs leading-5 text-ink">
                      {columns.length ? columns.join("、") : "（还没有输出字段）"}
                    </p>
                  </div>
                  <div className="rounded-panel border border-line bg-surface-muted px-3 py-2.5">
                    <p className="text-[11px] font-medium text-ink-3">字段与试跑摘要</p>
                    <p className="mt-1 text-xs leading-5 text-ink">
                      {Object.keys(document.fields).length} 个字段
                      {trial
                        ? ` · ${trial.row_count} 行 · 匹配 ${trial.matched} · 重复 ${trial.duplicates} · 冲突 ${trial.conflicts}`
                        : " · 尚无试跑证据"}
                    </p>
                    {trial ? (
                      <p className="mt-0.5 text-[11px] text-ink-3">
                        试跑修订 r{trial.revision}
                        {dirty ? "（草稿有未保存修改）" : ""}
                        {trialStale ? " · 证据已过期" : ""}
                      </p>
                    ) : null}
                  </div>
                </div>

                {dirty ? (
                  <p className="rounded-control border border-warning/25 bg-warning-soft px-3 py-2 text-xs leading-5 text-warning">
                    草稿有未保存更改：保存候选版本不会静默保存，请先「保存草稿」并重新试跑后再发布。
                  </p>
                ) : null}

                {blockers.length ? (
                  <div>
                    <h3 className="text-sm font-semibold text-danger">
                      发布阻断（{blockers.length}）
                    </h3>
                    <div className="mt-2">
                      <IssueLines
                        issues={blockers}
                        tone="blocker"
                        onLocate={(issue) => {
                          handleOpenChange(false);
                          onLocate(issue);
                        }}
                      />
                    </div>
                  </div>
                ) : (
                  <p className="rounded-control border border-success/25 bg-success-soft/60 px-3 py-2 text-xs leading-5 text-success">
                    当前保存修订的检查与试跑证据满足发布条件；只警告项会写入版本说明。
                  </p>
                )}

                {warnings.length ? (
                  <div>
                    <h3 className="text-sm font-semibold text-warning">
                      警告（{warnings.length}）
                    </h3>
                    <div className="mt-2">
                      <IssueLines issues={warnings} tone="warning" />
                    </div>
                  </div>
                ) : null}

                <div>
                  <label
                    htmlFor="manual-publish-note"
                    className="block text-sm font-medium text-ink"
                  >
                    版本说明（可选）
                  </label>
                  <Textarea
                    id="manual-publish-note"
                    className="mt-1 min-h-[72px]"
                    maxLength={2000}
                    placeholder="例如：商品卡片列表，名称／链接／现价三字段"
                    value={note}
                    disabled={busy || readOnly}
                    onChange={(event) => setNote(event.target.value)}
                  />
                  <p className="mt-1 text-[11px] leading-4 text-ink-3">
                    版本说明会附加草稿来源；警告摘要由服务端自动写入候选版本说明。
                  </p>
                </div>
                {reasonDisabled ? (
                  <p className="text-xs leading-5 text-danger" role="status">
                    {reasonDisabled}
                  </p>
                ) : null}
                {error ? (
                  <ErrorNotice title="保存候选版本失败" message={error} compact />
                ) : null}
              </>
            )}
          </div>

          <footer className="flex shrink-0 flex-wrap items-center justify-end gap-2 border-t border-line px-4 py-3 sm:px-6">
            {result ? (
              <Button variant="secondary" onClick={() => handleOpenChange(false)}>
                关闭
              </Button>
            ) : (
              <>
                <Button
                  variant="ghost"
                  disabled={busy}
                  onClick={() => handleOpenChange(false)}
                >
                  取消
                </Button>
                <Button
                  variant="primary"
                  disabled={!canConfirm}
                  title={reasonDisabled || "生成候选规则版本（不激活）"}
                  onClick={() => void submit()}
                >
                  {busy ? "正在保存候选…" : "保存候选版本"}
                </Button>
              </>
            )}
          </footer>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
