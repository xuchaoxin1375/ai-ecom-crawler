import { ArrowDown, ArrowUp, Crosshair, Plus, Trash2 } from "lucide-react";
import type {
  ManualAdvance,
  ManualDocument,
  ManualSelectorCheckResult,
  ManualSelectorValue,
  ManualTrial,
} from "../../lib/api";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { RowControlButton } from "../../components/ui/RowControlButton";
import { Checkbox, Input, Select } from "../../components/ui/Input";
import { cn } from "../../lib/cn";
import type { ManualValidationIssue } from "./manualDocument";
import {
  defaultAdvanceFor,
  effectiveKeyFields,
  fieldEntries,
  fieldTypeLabel,
  makeSelectorValue,
  selectorKind,
  selectorText,
} from "./manualDocument";
import type { SelectorCheckState, UpdateDocument } from "./manualUi";
import { advanceStopLabel } from "./manualUi";

interface ManualBlueprintProps {
  document: ManualDocument;
  readOnly: boolean;
  selectedFieldKey: string | null;
  onSelectField: (key: string) => void;
  updateDocument: UpdateDocument;
  onAddField: () => void;
  onMoveField: (key: string, direction: -1 | 1) => void;
  onRequestRemoveField: (key: string) => void;
  onCheckRow: () => void;
  onStartRowPick: () => void;
  rowPickActive: boolean;
  rowCheckState: SelectorCheckState | null;
  rowSignature: string;
  localIssues: ManualValidationIssue[];
  trial: ManualTrial | null;
  trialStale: boolean;
  onStartAdvancePick: () => void;
  advancePickActive: boolean;
  canPickAdvance: boolean;
  onVerifyAdvance: () => void;
  verifyAdvanceBusy: boolean;
}

function advanceStatus(
  document: ManualDocument,
  trial: ManualTrial | null,
  trialStale: boolean,
): {
  label: string;
  tone: "neutral" | "success" | "warning" | "danger";
  detail: string;
} {
  const advance = document.advance;
  if (advance.type === "none") {
    return {
      label: "仅本页",
      tone: "neutral",
      detail: "不请求后续页面；发布时不需要翻页证据。",
    };
  }
  if (!trial) {
    return {
      label: "未验证",
      tone: "warning",
      detail: "保存草稿后点击「验证翻页」，最多请求首页＋2 页、100 行、30 秒。",
    };
  }
  if (trialStale) {
    return {
      label: "证据已过期",
      tone: "warning",
      detail: "草稿或样本已变化，翻页证据需要重新验证。",
    };
  }
  const evidence = trial.advance;
  if (trial.verify_advance && evidence.verified) {
    if (evidence.natural_end) {
      return {
        label: "自然结束已验证",
        tone: "success",
        detail: `停止原因：${advanceStopLabel(evidence.stop_reason)}；已扫描 ${evidence.pages_scanned} 页。`,
      };
    }
    if (evidence.limited) {
      return {
        label: "仅验证到样本上限",
        tone: "warning",
        detail: `达到上限：${advanceStopLabel(evidence.stop_reason)}；已扫描 ${evidence.pages_scanned} 页，之后仍可能有更多页。`,
      };
    }
    return {
      label: "已请求翻页但未确认结束",
      tone: "warning",
      detail: `停止原因：${advanceStopLabel(evidence.stop_reason)}；已扫描 ${evidence.pages_scanned} 页。`,
    };
  }
  if (trial.blockers.some((issue) => issue.code === "ADVANCE_FAILED")) {
    return {
      label: "验证失败",
      tone: "danger",
      detail: `停止原因：${advanceStopLabel(evidence.stop_reason)}；${issueDetail(trial.blockers)}`,
    };
  }
  return {
    label: "未验证翻页",
    tone: "warning",
    detail: "当前证据只试跑了当前页；点击「验证翻页」请求后续页面。",
  };
}

function issueDetail(issues: ManualTrial["blockers"]): string {
  const issue = issues.find((item) => item.code === "ADVANCE_FAILED");
  if (!issue) return "";
  const details = issue.details ?? {};
  const parts: string[] = [];
  if (typeof details.reason === "string" && details.reason) parts.push(details.reason);
  if (typeof details.http_status === "number")
    parts.push(`HTTP ${details.http_status}`);
  return parts.join(" · ");
}

function fieldStatus(
  fieldKey: string,
  trial: ManualTrial | null,
  trialStale: boolean,
): { label: string; tone: "neutral" | "success" | "warning" | "danger" } {
  if (!trial) return { label: "未试跑", tone: "neutral" };
  if (trialStale) return { label: "旧结果", tone: "warning" };
  const blocker = trial.blockers.some(
    (issue) => issue.field === fieldKey || issue.path.startsWith(`fields.${fieldKey}`),
  );
  if (blocker) return { label: "阻断", tone: "danger" };
  const warning = trial.warnings.some(
    (issue) => issue.field === fieldKey || issue.path.startsWith(`fields.${fieldKey}`),
  );
  if (warning) return { label: "警告", tone: "warning" };
  const cells = trial.rows
    .map((row) => row.cells[fieldKey])
    .filter((cell): cell is NonNullable<typeof cell> => Boolean(cell));
  if (cells.length > 0 && cells.every((cell) => cell.status !== "ok")) {
    return { label: "未命中", tone: "warning" };
  }
  if (cells.some((cell) => cell.status === "ok"))
    return { label: "正常", tone: "success" };
  return { label: "无结果", tone: "neutral" };
}

function statusDotClass(tone: "neutral" | "success" | "warning" | "danger"): string {
  if (tone === "success") return "bg-success";
  if (tone === "warning") return "bg-warning";
  if (tone === "danger") return "bg-danger";
  return "bg-ink-3";
}

function RowSelectorInput({
  id,
  value,
  onChange,
  disabled,
  ariaLabel,
}: {
  id?: string;
  value: ManualSelectorValue | undefined;
  onChange: (next: ManualSelectorValue | undefined) => void;
  disabled?: boolean;
  ariaLabel: string;
}) {
  const kind = selectorKind(value);
  const text = selectorText(value);
  return (
    <div className="space-y-1.5">
      <div className="flex items-center gap-1.5">
        <Select
          aria-label={`${ariaLabel}类型`}
          className="h-8 w-[92px] shrink-0 px-2 text-xs"
          value={kind}
          disabled={disabled}
          onChange={(event) => {
            const nextKind = event.target.value as "css" | "xpath";
            if (nextKind === kind) return;
            onChange(makeSelectorValue(nextKind, text));
          }}
        >
          <option value="css">CSS</option>
          <option value="xpath">XPath</option>
        </Select>
        <Input
          id={id}
          aria-label={ariaLabel}
          className="h-8 min-w-0 px-2 font-mono text-xs"
          value={text}
          disabled={disabled}
          placeholder={
            kind === "css" ? "例如 ul.products > li.card" : "例如 //li[@class='card']"
          }
          onChange={(event) => onChange(makeSelectorValue(kind, event.target.value))}
        />
      </div>
    </div>
  );
}

function rowIssueText(result: ManualSelectorCheckResult): string {
  if (!result.issues.length) return "";
  return result.issues.map((issue) => `${issue.code}：${issue.message}`).join("；");
}

export function ManualBlueprint({
  document,
  readOnly,
  selectedFieldKey,
  onSelectField,
  updateDocument,
  onAddField,
  onMoveField,
  onRequestRemoveField,
  onCheckRow,
  onStartRowPick,
  rowPickActive,
  rowCheckState,
  rowSignature,
  localIssues,
  trial,
  trialStale,
  onStartAdvancePick,
  advancePickActive,
  canPickAdvance,
  onVerifyAdvance,
  verifyAdvanceBusy,
}: ManualBlueprintProps) {
  const entries = fieldEntries(document);
  const selector = document.record.selector;
  const hasSelector = selectorText(selector).trim().length > 0;
  const currentRowCheck =
    rowCheckState?.signature === rowSignature ? rowCheckState : null;
  const advance = document.advance;
  const advanceInfo = advanceStatus(document, trial, trialStale);
  const rowIssues = localIssues.filter((issue) => issue.path.startsWith("record."));
  const advanceIssues = localIssues.filter((issue) => issue.path.startsWith("advance"));
  const keyFieldsExplicit = Array.isArray(document.record.key_fields);
  const effectiveKeys = effectiveKeyFields(document);

  function updateAdvance(next: ManualAdvance) {
    updateDocument((draft) => {
      draft.advance = next;
    });
  }

  function updateKeyFields(nextKeys: string[]) {
    updateDocument((draft) => {
      if (nextKeys.length === 0) {
        delete draft.record.key_fields;
      } else {
        draft.record.key_fields = nextKeys;
      }
    });
  }

  function toggleKeyField(key: string) {
    const base = keyFieldsExplicit
      ? [...(document.record.key_fields ?? [])]
      : effectiveKeys;
    let next: string[];
    if (base.includes(key)) {
      next = base.filter((item) => item !== key);
    } else {
      if (base.length >= 5) return;
      next = [...base, key];
    }
    const ordered = entries
      .map(({ key: fieldKey }) => fieldKey)
      .filter((fieldKey) => next.includes(fieldKey));
    updateKeyFields(ordered);
  }

  return (
    <div className="flex h-full min-h-0 flex-col gap-3 overflow-y-auto pr-1">
      <section
        aria-labelledby="manual-row-card-title"
        className="shrink-0 rounded-panel border border-line bg-surface p-3"
      >
        <div className="flex items-center justify-between gap-2">
          <h3 id="manual-row-card-title" className="text-xs font-semibold text-ink">
            行边界
          </h3>
          {hasSelector && currentRowCheck?.result ? (
            <Badge
              tone={currentRowCheck.result.row_count > 0 ? "success" : "warning"}
              dot={false}
            >
              命中 {currentRowCheck.result.row_count} 行
            </Badge>
          ) : (
            <Badge tone="neutral" dot={false}>
              {hasSelector ? "待校验" : "未设置"}
            </Badge>
          )}
        </div>
        <p className="mt-1 text-[11px] leading-4 text-ink-3">
          选出代表“一条记录”的元素；字段来源只在该行内部查找。
        </p>
        <div className="mt-2 space-y-1.5">
          <label
            className="block text-[11px] font-medium text-ink-2"
            htmlFor="manual-row-selector"
          >
            行选择器
          </label>
          <RowSelectorInput
            id="manual-row-selector"
            ariaLabel="行选择器"
            value={selector}
            disabled={readOnly}
            onChange={(next) => {
              updateDocument((draft) => {
                if (next === undefined) delete draft.record.selector;
                else draft.record.selector = next;
              });
            }}
          />
          <div className="flex flex-wrap items-center gap-1.5">
            <Button
              size="sm"
              variant="secondary"
              disabled={readOnly || !hasSelector || currentRowCheck?.busy}
              title={
                !hasSelector
                  ? "先填写行选择器或在样本页点选"
                  : "用服务端提取器校验行选择器"
              }
              onClick={onCheckRow}
            >
              {currentRowCheck?.busy ? "校验中…" : "校验"}
            </Button>
            <Button
              size="sm"
              variant={rowPickActive ? "primary" : "secondary"}
              disabled={readOnly}
              onClick={onStartRowPick}
            >
              <Crosshair size={13} aria-hidden="true" />
              {rowPickActive ? "正在点选…" : "重新选行"}
            </Button>
          </div>
          {rowPickActive ? (
            <p className="rounded-control bg-accent-soft px-2 py-1.5 text-[11px] leading-4 text-accent">
              在右侧样本预览中点击一行代表元素；会先校验候选选择器再确认。
            </p>
          ) : null}
          {currentRowCheck?.busy ? (
            <p className="text-[11px] text-ink-3" role="status">
              正在用服务端提取器校验行选择器…
            </p>
          ) : null}
          {currentRowCheck?.error ? (
            <p className="text-[11px] leading-4 text-danger" role="alert">
              {currentRowCheck.error}
            </p>
          ) : null}
          {currentRowCheck?.result ? (
            <div className="rounded-control border border-line bg-surface-muted px-2 py-1.5 text-[11px] leading-4 text-ink-2">
              <p>
                命中 {currentRowCheck.result.row_count} 行
                {currentRowCheck.result.row_count === 1
                  ? "（仅 1 行，样本覆盖范围有限）"
                  : ""}
                {currentRowCheck.result.rows_truncated ? "，列表仅显示前 10 行" : ""}
              </p>
              {rowIssueText(currentRowCheck.result) ? (
                <p className="mt-1 text-warning">
                  {rowIssueText(currentRowCheck.result)}
                </p>
              ) : null}
              {currentRowCheck.result.rows.length > 0 ? (
                <p className="mt-1 truncate text-ink-3">
                  样例：
                  {currentRowCheck.result.rows
                    .slice(0, 2)
                    .map(
                      (row) =>
                        `#${row.row_index} ${
                          row.value ?? (row.issue_codes.join("/") || "空值")
                        }`,
                    )
                    .join(" · ")}
                </p>
              ) : null}
            </div>
          ) : null}
          {rowIssues.map((issue) => (
            <p
              key={`${issue.path}-${issue.code}`}
              className="text-[11px] leading-4 text-danger"
            >
              {issue.message}
            </p>
          ))}
        </div>
      </section>

      <section
        aria-labelledby="manual-advance-card-title"
        className="shrink-0 rounded-panel border border-line bg-surface p-3"
      >
        <div className="flex items-center justify-between gap-2">
          <h3 id="manual-advance-card-title" className="text-xs font-semibold text-ink">
            翻页
          </h3>
          <Badge tone={advanceInfo.tone} dot={false}>
            {advanceInfo.label}
          </Badge>
        </div>
        <div className="mt-2 space-y-2">
          <div>
            <label
              className="mb-1 block text-[11px] font-medium text-ink-2"
              htmlFor="manual-advance-type"
            >
              推进方式
            </label>
            <Select
              id="manual-advance-type"
              className="h-8 px-2 text-xs"
              value={advance.type}
              disabled={readOnly}
              onChange={(event) => {
                const nextType = event.target.value as ManualAdvance["type"];
                updateAdvance(defaultAdvanceFor(nextType));
              }}
            >
              <option value="none">仅本页（none）</option>
              <option value="next_link">下一页链接（next_link）</option>
              <option value="page_param">页码参数（page_param）</option>
            </Select>
          </div>
          {advance.type === "next_link" ? (
            <div className="space-y-1.5">
              <span className="block text-[11px] font-medium text-ink-2">
                下一页选择器
              </span>
              <RowSelectorInput
                ariaLabel="下一页选择器"
                value={advance.selector}
                disabled={readOnly}
                onChange={(next) =>
                  updateAdvance({
                    ...advance,
                    selector: next,
                  })
                }
              />
              <div>
                <label
                  className="mb-1 block text-[11px] font-medium text-ink-2"
                  htmlFor="manual-advance-rel"
                >
                  rel（可选）
                </label>
                <Input
                  id="manual-advance-rel"
                  className="h-8 px-2 font-mono text-xs"
                  value={advance.rel ?? ""}
                  disabled={readOnly}
                  placeholder="例如 next"
                  onChange={(event) => {
                    const value = event.target.value.trim();
                    const next: ManualAdvance = { type: "next_link" };
                    if (advance.selector !== undefined)
                      next.selector = advance.selector;
                    if (value) next.rel = value;
                    updateAdvance(next);
                  }}
                />
              </div>
              <Button
                id="manual-advance-pick-button"
                size="sm"
                variant={advancePickActive ? "primary" : "secondary"}
                disabled={readOnly || !canPickAdvance}
                title={
                  !canPickAdvance
                    ? "先抓取样本页，再在预览中点选下一页链接"
                    : advancePickActive
                      ? "在右侧样本预览中点击下一页链接，或按 Esc 取消"
                      : "在右侧样本预览中点击下一页链接"
                }
                onClick={onStartAdvancePick}
              >
                <Crosshair size={13} aria-hidden="true" />
                {advancePickActive ? "正在选择下一页…" : "在页面选择下一页链接"}
              </Button>
              <p className="text-[11px] leading-4 text-ink-3">
                填写选择器或 rel 之一；解析为绝对 http(s)
                地址后请求下一页；也可以在样本预览中直接点选。
              </p>
            </div>
          ) : advance.type === "page_param" ? (
            <div className="grid grid-cols-[minmax(0,1fr)_84px] gap-2">
              <div>
                <label
                  className="mb-1 block text-[11px] font-medium text-ink-2"
                  htmlFor="manual-advance-param"
                >
                  参数名
                </label>
                <Input
                  id="manual-advance-param"
                  className="h-8 px-2 font-mono text-xs"
                  value={advance.param ?? "page"}
                  disabled={readOnly}
                  placeholder="page"
                  onChange={(event) =>
                    updateAdvance({
                      ...advance,
                      type: "page_param",
                      param: event.target.value,
                      start: advance.start ?? 1,
                    })
                  }
                />
              </div>
              <div>
                <label
                  className="mb-1 block text-[11px] font-medium text-ink-2"
                  htmlFor="manual-advance-start"
                >
                  起始页
                </label>
                <Input
                  id="manual-advance-start"
                  className="h-8 px-2 font-mono text-xs"
                  inputMode="numeric"
                  value={String(advance.start ?? 1)}
                  disabled={readOnly}
                  onChange={(event) => {
                    const raw = event.target.value.trim();
                    const parsed = /^\d+$/.test(raw) ? Number(raw) : raw;
                    updateAdvance({
                      ...advance,
                      type: "page_param",
                      param: advance.param ?? "page",
                      start: parsed as number,
                    });
                  }}
                />
              </div>
              <p className="col-span-2 text-[11px] leading-4 text-ink-3">
                改写当前页 URL 的查询参数，步长固定为 1，保留排序、筛选等已有参数。
              </p>
            </div>
          ) : (
            <p className="text-[11px] leading-4 text-ink-3">
              仅采集当前样本页；发布候选不需要翻页验证。
            </p>
          )}
          <p className="text-[11px] leading-4 text-ink-3">{advanceInfo.detail}</p>
          {advance.type !== "none" ? (
            <Button
              size="sm"
              variant="secondary"
              disabled={readOnly || verifyAdvanceBusy || !hasSelector}
              title={
                !hasSelector
                  ? "先设置行选择器并校验命中的行"
                  : "用当前保存修订实际请求后续页面验证翻页"
              }
              onClick={onVerifyAdvance}
            >
              {verifyAdvanceBusy ? "正在验证翻页…" : "验证翻页"}
            </Button>
          ) : null}
          {advanceIssues.map((issue) => (
            <p
              key={`${issue.path}-${issue.code}`}
              className="text-[11px] leading-4 text-danger"
            >
              {issue.message}
            </p>
          ))}
        </div>
      </section>

      <section className="flex min-h-[220px] flex-1 shrink-0 flex-col rounded-panel border border-line bg-surface">
        <header className="flex shrink-0 items-center justify-between gap-2 border-b border-line px-3 py-2">
          <h3 className="text-xs font-semibold text-ink">字段蓝图</h3>
          <span className="text-[11px] text-ink-3">{entries.length} / 50</span>
        </header>
        <div className="min-h-0 flex-1 overflow-y-auto p-2">
          {entries.length === 0 ? (
            <div className="space-y-2 px-1 py-3">
              <p className="text-xs font-medium text-ink">还没有字段</p>
              <p className="text-[11px] leading-4 text-ink-3">
                先抓取样本并选行，然后在样本里点选元素新建字段；也可以手动添加字段后填写选择器。
              </p>
            </div>
          ) : (
            <ul className="space-y-1" aria-label="字段列表（顺序即输出列顺序）">
              {entries.map(({ key, field, index }) => {
                const selected = key === selectedFieldKey;
                const status = fieldStatus(key, trial, trialStale);
                return (
                  <li key={key}>
                    <button
                      type="button"
                      aria-current={selected ? "true" : undefined}
                      aria-label={`选择字段 ${field.label || key}`}
                      className={cn(
                        "flex w-full min-w-0 items-center gap-2 rounded-control border px-2 py-1.5 text-left transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40",
                        selected
                          ? "border-accent/40 bg-accent-soft/60"
                          : "border-transparent hover:bg-surface-muted",
                      )}
                      onClick={() => onSelectField(key)}
                    >
                      <span className="min-w-0 flex-1">
                        <span className="flex items-center gap-1">
                          <span className="truncate text-xs font-medium text-ink">
                            {field.label || "（未命名）"}
                          </span>
                          {field.required ? (
                            <span className="text-[10px] text-danger" title="必填">
                              *
                            </span>
                          ) : null}
                        </span>
                        <span className="mt-0.5 flex min-w-0 gap-1 text-[10px] text-ink-3">
                          <span className="truncate font-mono" title={key}>
                            {field.output || key}
                          </span>
                          <span aria-hidden="true">·</span>
                          <span className="shrink-0">{fieldTypeLabel(field.type)}</span>
                        </span>
                      </span>
                      <span className="flex shrink-0 flex-col items-end gap-0.5">
                        <span className="inline-flex items-center gap-1 text-[10px] text-ink-3">
                          <span
                            className={cn(
                              "h-1.5 w-1.5 rounded-full",
                              statusDotClass(status.tone),
                            )}
                            aria-hidden="true"
                          />
                          {status.label}
                        </span>
                        <span className="text-[10px] text-ink-3">#{index + 1}</span>
                      </span>
                    </button>
                  </li>
                );
              })}
            </ul>
          )}
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-1.5 border-t border-line p-2">
          <Button
            size="sm"
            variant="secondary"
            disabled={readOnly || entries.length >= 50}
            onClick={onAddField}
          >
            <Plus size={13} aria-hidden="true" />
            添加字段
          </Button>
          {selectedFieldKey ? (
            <>
              <RowControlButton
                label="上移字段"
                icon={<ArrowUp size={14} aria-hidden="true" />}
                disabled={readOnly}
                onClick={() => onMoveField(selectedFieldKey, -1)}
              />
              <RowControlButton
                label="下移字段"
                icon={<ArrowDown size={14} aria-hidden="true" />}
                disabled={readOnly}
                onClick={() => onMoveField(selectedFieldKey, 1)}
              />
              <RowControlButton
                label="删除字段"
                icon={<Trash2 size={14} aria-hidden="true" />}
                disabled={readOnly}
                onClick={() => onRequestRemoveField(selectedFieldKey)}
              />
            </>
          ) : null}
        </div>
      </section>

      <section
        aria-labelledby="manual-output-card-title"
        className="shrink-0 rounded-panel border border-line bg-surface p-3"
      >
        <h3 id="manual-output-card-title" className="text-xs font-semibold text-ink">
          输出
        </h3>
        <div className="mt-2 flex items-center gap-2">
          <label
            htmlFor="manual-output-format"
            className="text-[11px] font-medium text-ink-2"
          >
            导出格式
          </label>
          <Select
            id="manual-output-format"
            className="h-8 w-[104px] px-2 text-xs"
            value={document.output.format}
            disabled={readOnly}
            onChange={(event) =>
              updateDocument((draft) => {
                draft.output = {
                  format: event.target.value === "json" ? "json" : "csv",
                };
              })
            }
          >
            <option value="csv">CSV</option>
            <option value="json">JSON</option>
          </Select>
        </div>
        <div className="mt-2 space-y-1">
          <div className="flex items-center justify-between gap-2">
            <span className="text-[11px] font-medium text-ink-2">
              去重键{keyFieldsExplicit ? "" : "（自动）"}
            </span>
            {keyFieldsExplicit ? (
              <button
                type="button"
                className="text-[10px] font-medium text-accent hover:underline disabled:opacity-50"
                disabled={readOnly}
                onClick={() => updateKeyFields([])}
              >
                恢复自动
              </button>
            ) : null}
          </div>
          {entries.length === 0 ? (
            <p className="text-[11px] leading-4 text-ink-3">添加字段后可选择去重键。</p>
          ) : (
            <ul className="space-y-1">
              {entries.map(({ key, field }) => {
                const checked = effectiveKeys.includes(key);
                const atLimit = effectiveKeys.length >= 5 && !checked;
                return (
                  <li key={key} className="flex items-center gap-2">
                    <Checkbox
                      id={`manual-key-field-${key}`}
                      checked={checked}
                      disabled={readOnly || atLimit}
                      onChange={() => toggleKeyField(key)}
                    />
                    <label
                      htmlFor={`manual-key-field-${key}`}
                      className="min-w-0 truncate text-[11px] text-ink-2"
                    >
                      {field.label || key}{" "}
                      <span className="font-mono text-[10px] text-ink-3">{key}</span>
                    </label>
                  </li>
                );
              })}
            </ul>
          )}
          <p className="text-[10px] leading-4 text-ink-3">
            {keyFieldsExplicit
              ? "最多 5 个；同键且全部输出值相同的行合并，同键异值保留并告警。"
              : `未显式设置时取首个 URL 字段，否则取全部字段；当前：${
                  effectiveKeys.join(", ") || "无"
                }。`}
          </p>
        </div>
      </section>
    </div>
  );
}
