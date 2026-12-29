import {
  useMemo,
  useRef,
  useState,
  type KeyboardEvent as ReactKeyboardEvent,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
} from "react";
import { ChevronDown, ChevronUp, GripHorizontal, LocateFixed } from "lucide-react";
import type {
  ManualAdvance,
  ManualDocument,
  ManualTrial,
  ManualTrialIssue,
  ManualTrialRow,
} from "../../lib/api";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { CodeViewer } from "../../components/ui/CodeViewer";
import { DataTable, type DataTableColumn } from "../../components/ui/DataTable";
import { InlineNotice } from "../../components/ui/InlineNotice";
import { Tabs } from "../../components/ui/Tabs";
import { cn } from "../../lib/cn";
import { buildManualYaml, outputValue } from "./manualDocument";
import {
  advanceStopLabel,
  issueHelp,
  issuePathFieldKey,
  trialBlockersWithEvidence,
} from "./manualUi";

export type ResultsTab = "results" | "checks" | "yaml";

interface ManualResultsPanelProps {
  document: ManualDocument;
  draftId: string;
  trial: ManualTrial | null;
  trialStale: boolean;
  dirty: boolean;
  trialBusy: "page" | "advance" | null;
  trialError: string;
  tab: ResultsTab;
  onTabChange: (tab: ResultsTab) => void;
  onLocateIssue: (issue: ManualTrialIssue) => void;
  onSelectField: (fieldKey: string) => void;
  onVerifyAdvance: () => void;
  readOnly: boolean;
}

const DEFAULT_HEIGHT = 300;
const MIN_HEIGHT = 160;
const MAX_HEIGHT = 560;

function clampHeight(value: number): number {
  return Math.min(MAX_HEIGHT, Math.max(MIN_HEIGHT, Math.round(value)));
}

function advanceStatusLabel(
  advance: ManualAdvance,
  trial: ManualTrial | null,
  stale: boolean,
): string {
  if (advance.type === "none") return "仅本页";
  if (!trial) return "未验证";
  if (stale) return "证据已过期";
  if (trial.advance.verified) {
    if (trial.advance.natural_end) return "自然结束已验证";
    if (trial.advance.limited) return "仅验证到样本上限";
    return "已请求翻页";
  }
  return "未验证";
}

function advanceTone(
  advance: ManualAdvance,
  trial: ManualTrial | null,
  stale: boolean,
): "neutral" | "success" | "warning" | "danger" {
  if (advance.type === "none") return "neutral";
  if (!trial || stale) return "warning";
  if (trial.advance.verified) return trial.advance.natural_end ? "success" : "warning";
  if (trial.blockers.some((issue) => issue.code === "ADVANCE_FAILED")) return "danger";
  return "warning";
}

function cellStatusLabel(status: string): string {
  if (status === "missing") return "缺失";
  if (status === "type_mismatch") return "类型不符";
  if (status === "ok") return "";
  return status;
}

function IssueGroup({
  title,
  tone,
  issues,
  onLocate,
}: {
  title: string;
  tone: "danger" | "warning";
  issues: ManualTrialIssue[];
  onLocate: (issue: ManualTrialIssue) => void;
}) {
  if (!issues.length) return null;
  return (
    <div>
      <h4
        className={cn(
          "text-xs font-semibold",
          tone === "danger" ? "text-danger" : "text-warning",
        )}
      >
        {title}（{issues.length}）
      </h4>
      <ul className="mt-1.5 space-y-1.5">
        {issues.map((issue, index) => {
          const fieldKey = issue.field ?? issuePathFieldKey(issue.path);
          return (
            <li
              key={`${issue.code}-${issue.path}-${issue.row_index ?? ""}-${index}`}
              className={cn(
                "rounded-control border px-2.5 py-2 text-[11px] leading-4",
                tone === "danger"
                  ? "border-danger/25 bg-danger-soft/50"
                  : "border-warning/25 bg-warning-soft/40",
              )}
            >
              <div className="flex flex-wrap items-center gap-1.5">
                <code className="font-mono text-[10px] font-semibold text-ink-2">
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
                {typeof issue.row_index === "number" ? (
                  <span className="text-[10px] text-ink-3">
                    行 #{issue.row_index + 1}
                  </span>
                ) : null}
                {typeof issue.page_index === "number" ? (
                  <span className="text-[10px] text-ink-3">页 {issue.page_index}</span>
                ) : null}
                <Button
                  size="sm"
                  variant="secondary"
                  className="ml-auto h-7 px-2 text-[11px]"
                  onClick={() => onLocate(issue)}
                >
                  <LocateFixed size={12} aria-hidden="true" />
                  {fieldKey ? "定位字段" : "定位问题"}
                </Button>
              </div>
              <p className="mt-1 text-ink-2">{issue.message}</p>
              {issueHelp(issue.code) ? (
                <p className="mt-0.5 text-ink-3">{issueHelp(issue.code)}</p>
              ) : null}
              {typeof issue.raw_value === "string" && issue.raw_value ? (
                <p className="mt-0.5 break-all font-mono text-[10px] text-ink-3">
                  原值：{issue.raw_value.slice(0, 200)}
                </p>
              ) : null}
            </li>
          );
        })}
      </ul>
    </div>
  );
}

export function ManualResultsPanel({
  document,
  draftId,
  trial,
  trialStale,
  dirty,
  trialBusy,
  trialError,
  tab,
  onTabChange,
  onLocateIssue,
  onSelectField,
  onVerifyAdvance,
  readOnly,
}: ManualResultsPanelProps) {
  const [height, setHeight] = useState(DEFAULT_HEIGHT);
  const [collapsed, setCollapsed] = useState(false);
  const dragRef = useRef<{ startY: number; startHeight: number } | null>(null);
  const yaml = useMemo(() => buildManualYaml(document), [document]);
  const blockers = trialBlockersWithEvidence(trial, trialStale, dirty);
  const warnings = trial?.warnings ?? [];
  const effectiveBlockers = trialStale ? blockers : (trial?.blockers ?? blockers);
  const checkCount = effectiveBlockers.length + warnings.length;
  const advanceLabel = advanceStatusLabel(document.advance, trial, trialStale);
  const advanceToneValue = advanceTone(document.advance, trial, trialStale);

  const columns = useMemo<DataTableColumn<ManualTrialRow>[]>(() => {
    if (!trial) return [];
    const rowColumn: DataTableColumn<ManualTrialRow> = {
      key: "__row",
      header: "行 / 页",
      label: "行 / 页",
      width: 92,
      minWidth: 78,
      maxWidth: 130,
      resizable: true,
      cell: (row) => (
        <div className="min-w-0">
          <span className="font-mono text-[11px] tabular text-ink">
            P{row.page_index} · #{row.row_index + 1}
          </span>
          {row.issue_codes.length ? (
            <span
              className="mt-0.5 block break-words text-[10px] leading-3 text-warning"
              title={row.issue_codes.join(", ")}
            >
              {row.issue_codes.join(" ")}
            </span>
          ) : null}
        </div>
      ),
    };
    const fieldColumns = trial.fields.map<DataTableColumn<ManualTrialRow>>((field) => ({
      key: field.key,
      header: field.output || field.key,
      label: field.output || field.key,
      width: 172,
      minWidth: 108,
      maxWidth: 320,
      cell: (row) => {
        const cell = row.cells[field.key];
        if (!cell) {
          return <span className="text-[11px] text-ink-3">—</span>;
        }
        const statusText = cellStatusLabel(cell.status);
        const codes = cell.issue_codes ?? [];
        const text = outputValue(cell.value);
        const hasIssue = Boolean(statusText) || codes.length > 0;
        return (
          <button
            type="button"
            className={cn(
              "block w-full min-w-0 text-left text-[11px] leading-4 hover:text-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40",
              hasIssue ? "text-warning" : "text-ink-2",
            )}
            title={[
              typeof cell.raw_value === "string" && cell.raw_value
                ? `原值：${cell.raw_value}`
                : "",
              statusText ? `状态：${statusText}` : "",
              codes.length ? `问题：${codes.join(", ")}` : "",
              typeof cell.matches === "number" ? `匹配数：${cell.matches}` : "",
            ]
              .filter(Boolean)
              .join("\n")}
            onClick={() => onSelectField(field.key)}
          >
            <span className="block truncate">{text}</span>
            {hasIssue ? (
              <span className="mt-0.5 block truncate text-[10px] leading-3">
                {[statusText, ...codes].filter(Boolean).join(" · ")}
              </span>
            ) : null}
          </button>
        );
      },
    }));
    return [rowColumn, ...fieldColumns];
  }, [trial, onSelectField]);

  function beginDrag(event: ReactPointerEvent<HTMLButtonElement>) {
    if (event.button !== 0) return;
    event.preventDefault();
    event.currentTarget.setPointerCapture?.(event.pointerId);
    dragRef.current = { startY: event.clientY, startHeight: height };
  }

  function moveDrag(event: ReactPointerEvent<HTMLButtonElement>) {
    if (!dragRef.current) return;
    const next = clampHeight(
      dragRef.current.startHeight + (dragRef.current.startY - event.clientY),
    );
    setHeight(next);
  }

  function endDrag(event: ReactPointerEvent<HTMLButtonElement>) {
    dragRef.current = null;
    event.currentTarget.releasePointerCapture?.(event.pointerId);
  }

  function handleHandleKey(event: ReactKeyboardEvent<HTMLButtonElement>) {
    if (event.key === "ArrowUp") {
      event.preventDefault();
      setCollapsed(false);
      setHeight((value) => clampHeight(value + 16));
    } else if (event.key === "ArrowDown") {
      event.preventDefault();
      setHeight((value) => clampHeight(value - 16));
    } else if (event.key === "Home") {
      event.preventDefault();
      setCollapsed(false);
      setHeight(MIN_HEIGHT);
    } else if (event.key === "End") {
      event.preventDefault();
      setCollapsed(false);
      setHeight(MAX_HEIGHT);
    } else if (event.key === "Enter" || event.key === " ") {
      event.preventDefault();
      setCollapsed(false);
      setHeight(DEFAULT_HEIGHT);
    }
  }

  const tabs = [
    { key: "results" as const, label: "结果预览" },
    { key: "checks" as const, label: "检查", count: checkCount || undefined },
    { key: "yaml" as const, label: "规则 YAML" },
  ];

  let statusBadge: ReactNode;
  if (trialBusy) {
    statusBadge = (
      <Badge tone="info" dot={false}>
        {trialBusy === "advance" ? "正在验证翻页…" : "正在试跑…"}
      </Badge>
    );
  } else if (trialStale) {
    statusBadge = (
      <Badge tone="warning" dot={false}>
        旧结果 · 需要重新试跑
      </Badge>
    );
  } else if (trial) {
    statusBadge = (
      <Badge
        tone={
          trial.blockers.length
            ? "danger"
            : trial.warnings.length
              ? "warning"
              : "success"
        }
        dot={false}
      >
        {trial.blockers.length
          ? `试跑 r${trial.revision} · 有阻断`
          : trial.warnings.length
            ? `试跑 r${trial.revision} · 有警告`
            : `试跑 r${trial.revision} · 通过`}
      </Badge>
    );
  } else {
    statusBadge = (
      <Badge tone="neutral" dot={false}>
        未试跑
      </Badge>
    );
  }

  return (
    <section
      aria-label="试跑结果与检查"
      className="flex shrink-0 flex-col overflow-hidden rounded-panel border border-line bg-surface"
      style={collapsed ? undefined : { height: `${height}px` }}
    >
      <button
        type="button"
        // eslint-disable-next-line jsx-a11y/no-interactive-element-to-noninteractive-role -- A resizable separator is the standard place for this role.
        role="separator"
        aria-label="调整结果与检查面板高度"
        aria-orientation="horizontal"
        aria-valuemin={MIN_HEIGHT}
        aria-valuemax={MAX_HEIGHT}
        aria-valuenow={height}
        title="拖动调整高度；方向键调整 16px；Enter 还原"
        className="flex h-4 shrink-0 cursor-row-resize touch-none items-center justify-center bg-surface-muted text-ink-3 hover:text-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent/40"
        onPointerDown={beginDrag}
        onPointerMove={moveDrag}
        onPointerUp={endDrag}
        onPointerCancel={endDrag}
        onDoubleClick={() => {
          setCollapsed(false);
          setHeight(DEFAULT_HEIGHT);
        }}
        onKeyDown={handleHandleKey}
      >
        <GripHorizontal size={14} aria-hidden="true" />
      </button>
      <header className="flex shrink-0 flex-wrap items-center gap-2 border-b border-line px-3 py-2">
        <Tabs
          size="sm"
          ariaLabel="结果、检查与规则 YAML"
          items={tabs}
          value={tab}
          onChange={onTabChange}
        />
        <div className="ml-auto flex flex-wrap items-center gap-2">
          {statusBadge}
          <Button
            size="sm"
            variant="ghost"
            aria-label={collapsed ? "展开结果面板" : "收起结果面板"}
            title={collapsed ? "展开结果面板" : "收起结果面板"}
            onClick={() => setCollapsed((value) => !value)}
          >
            {collapsed ? (
              <ChevronUp size={14} aria-hidden="true" />
            ) : (
              <ChevronDown size={14} aria-hidden="true" />
            )}
          </Button>
        </div>
      </header>
      {collapsed ? null : (
        <div className="flex min-h-0 flex-1 flex-col">
          {trialError ? (
            <div className="shrink-0 px-3 pt-2">
              <InlineNotice tone="danger" title="试跑失败">
                {trialError}
              </InlineNotice>
            </div>
          ) : null}
          {tab === "results" ? (
            <div className="flex min-h-0 flex-1 flex-col">
              <div className="flex shrink-0 flex-wrap items-center gap-x-3 gap-y-1 border-b border-line px-3 py-1.5 text-[11px] text-ink-3">
                {trial ? (
                  <>
                    <span>
                      行 {trial.row_count}
                      {trial.rows_truncated ? ` / 上限 ${trial.row_limit}` : ""}
                    </span>
                    <span>匹配 {trial.matched}</span>
                    <span>重复 {trial.duplicates}</span>
                    <span>冲突 {trial.conflicts}</span>
                    <Badge tone={advanceToneValue} dot={false}>
                      翻页：{advanceLabel}
                    </Badge>
                    {document.advance.type !== "none" ? (
                      <span>
                        停止原因：{advanceStopLabel(trial.advance.stop_reason)}
                      </span>
                    ) : null}
                    {trial.advance.verify_requested ? (
                      <button
                        type="button"
                        className="font-medium text-accent hover:underline"
                        onClick={onVerifyAdvance}
                        disabled={readOnly}
                      >
                        重新验证翻页
                      </button>
                    ) : null}
                  </>
                ) : (
                  <span>还没有试跑结果；保存草稿后点击「试跑当前页」。</span>
                )}
              </div>
              {trialStale ? (
                <p className="shrink-0 border-b border-line bg-warning-soft px-3 py-1.5 text-[11px] leading-4 text-warning">
                  旧结果 · 需要重新试跑
                  {dirty ? "（草稿有未保存修改）" : "（保存修订或样本已变化）"}
                </p>
              ) : null}
              {trial ? (
                <div className="min-h-0 flex-1">
                  <DataTable
                    caption="试跑结果预览"
                    columns={columns}
                    rows={trial.rows}
                    rowKey={(row) => `${row.page_index}-${row.row_index}`}
                    resizeKey="manual-trial-results"
                    headerAppearance="preview"
                    headerTopClassName="top-0"
                    tableClassName="text-xs"
                    cellPaddingClassName="px-3 py-2"
                    scrollerClassName="h-full min-h-0 overflow-auto"
                    mobileCards
                    mobileCardsBreakpoint={560}
                    empty={
                      <p className="px-4 py-6 text-xs text-ink-3">
                        试跑没有产生任何行；在「检查」中查看阻断原因。
                      </p>
                    }
                  />
                </div>
              ) : (
                <div className="min-h-0 flex-1 overflow-auto px-4 py-4 text-xs leading-5 text-ink-3">
                  试跑会返回列、有界行数与每格状态；修改草稿后旧结果会标记为“旧结果 ·
                  需要重新试跑”。
                </div>
              )}
            </div>
          ) : null}
          {tab === "checks" ? (
            <div className="min-h-0 flex-1 space-y-3 overflow-y-auto px-3 py-3">
              {!trial ? (
                <p className="text-xs leading-5 text-ink-3">
                  还没有试跑证据。保存草稿并试跑后，阻断、警告与未验证项会分组显示在这里，并可定位到对应字段。
                </p>
              ) : (
                <>
                  {trialStale ? (
                    <InlineNotice tone="warning" title="旧结果 · 需要重新试跑">
                      草稿或样本自试跑后已变化；以下问题用于定位，不会作为发布证据。
                    </InlineNotice>
                  ) : null}
                  {!effectiveBlockers.length &&
                  !warnings.length &&
                  document.advance.type === "none" ? (
                    <InlineNotice tone="success" title="本次试跑未发现阻断或警告">
                      可以打开「保存候选版本」检查输出列与版本说明；发布不会自动激活。
                    </InlineNotice>
                  ) : null}
                  <IssueGroup
                    title="阻断"
                    tone="danger"
                    issues={effectiveBlockers}
                    onLocate={onLocateIssue}
                  />
                  <IssueGroup
                    title="警告"
                    tone="warning"
                    issues={warnings.filter(
                      (issue) =>
                        !effectiveBlockers.some(
                          (item) =>
                            item.code === issue.code && item.path === issue.path,
                        ),
                    )}
                    onLocate={onLocateIssue}
                  />
                  {document.advance.type === "none" ? (
                    <p className="text-xs leading-5 text-ink-3">
                      仅本页（advance: none）：不要求翻页验证。
                    </p>
                  ) : trial.verify_advance && trial.advance.verified && !trialStale ? (
                    <div className="rounded-control border border-line bg-surface-muted px-3 py-2 text-xs leading-5 text-ink-2">
                      <p>
                        翻页证据：{advanceLabel} · 扫描 {trial.advance.pages_scanned} 页
                        · 停止原因 {advanceStopLabel(trial.advance.stop_reason)}
                      </p>
                      {trial.advance.transitions.length ? (
                        <ul className="mt-1 space-y-0.5 font-mono text-[10px] text-ink-3">
                          {trial.advance.transitions.map((transition) => (
                            <li
                              key={`${transition.from_page_index}-${transition.to_page_index}`}
                            >
                              P{transition.from_page_index} → P
                              {transition.to_page_index}：新增 {transition.added} · 重复{" "}
                              {transition.duplicates} · 冲突 {transition.conflicts}
                            </li>
                          ))}
                        </ul>
                      ) : null}
                    </div>
                  ) : (
                    <div className="flex flex-wrap items-center gap-2 rounded-control border border-warning/25 bg-warning-soft/50 px-3 py-2 text-xs leading-5 text-warning">
                      <span>翻页尚未验证：当前证据只验证了当前页。</span>
                      <Button
                        size="sm"
                        variant="secondary"
                        disabled={readOnly || Boolean(trialBusy)}
                        onClick={onVerifyAdvance}
                      >
                        {trialBusy === "advance" ? "正在验证翻页…" : "验证翻页"}
                      </Button>
                    </div>
                  )}
                </>
              )}
            </div>
          ) : null}
          {tab === "yaml" ? (
            <div className="min-h-0 flex-1 p-3">
              <CodeViewer
                fill
                code={yaml}
                language="yaml"
                fileName={`${draftId}.yaml`}
                ariaLabel="规则 YAML"
                defaultWrap
                className="h-full"
              />
            </div>
          ) : null}
        </div>
      )}
    </section>
  );
}
