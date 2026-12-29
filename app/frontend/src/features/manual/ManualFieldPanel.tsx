import { useMemo, useState } from "react";
import { ArrowDown, ArrowUp, Crosshair, Plus, Trash2 } from "lucide-react";
import type {
  ManualDocument,
  ManualField,
  ManualSelectorCheckResult,
  ManualSource,
  ManualTransform,
} from "../../lib/api";
import { Button } from "../../components/ui/Button";
import { RowActionsMenu, type RowActionItem } from "../../components/ui/DropdownMenu";
import { RowControlButton } from "../../components/ui/RowControlButton";
import { Checkbox, Input, Select, Textarea } from "../../components/ui/Input";
import { cn } from "../../lib/cn";
import type { ManualValidationIssue } from "./manualDocument";
import {
  ATTR_SOURCE_TYPES,
  CSS_SOURCE_TYPES,
  FIELD_TYPE_OPTIONS,
  HTML_SOURCE_TYPES,
  SOURCE_TYPE_OPTIONS,
  XPATH_SOURCE_TYPES,
  defaultSource,
  fieldTypeLabel,
} from "./manualDocument";
import {
  TRANSFORM_GROUPS,
  TRANSFORM_OPTIONS,
  createTransform,
  transformLabel,
} from "./manualTransforms";
import type { SelectorCheckState, UpdateDocument } from "./manualUi";
import { issueHelp } from "./manualUi";

interface ManualFieldPanelProps {
  document: ManualDocument;
  selectedFieldKey: string | null;
  readOnly: boolean;
  updateDocument: UpdateDocument;
  localIssues: ManualValidationIssue[];
  sourceChecks: Record<string, SelectorCheckState>;
  onCheckSource: (fieldKey: string, sourceIndex: number) => void;
  onLocateSource: (fieldKey: string, sourceIndex: number) => void;
  onRequestRemoveSource: (fieldKey: string, sourceIndex: number) => void;
}

function SourceCheckSummary({ state }: { state: SelectorCheckState | undefined }) {
  if (!state) {
    return (
      <p className="text-[11px] leading-4 text-ink-3">
        尚未校验；点击「校验」查看每行命中与样例值。
      </p>
    );
  }
  if (state.busy) {
    return (
      <p className="text-[11px] leading-4 text-ink-3" role="status">
        正在校验当前来源…
      </p>
    );
  }
  if (state.error) {
    return (
      <p className="text-[11px] leading-4 text-danger" role="alert">
        {state.error}
      </p>
    );
  }
  const result: ManualSelectorCheckResult | undefined = state.result;
  if (!result) return null;
  const matchedRows = result.rows.filter((row) => row.matched > 0);
  const issueText = result.issues
    .map((issue) => `${issue.code}：${issue.message}`)
    .join("；");
  return (
    <div className="rounded-control border border-line bg-surface-muted px-2 py-1.5 text-[11px] leading-4 text-ink-2">
      <p>
        命中 {result.matched_rows}/{result.row_count} 行
        {result.match_count > result.row_count
          ? ` · 共 ${result.match_count} 个元素`
          : ""}
      </p>
      {issueText ? <p className="mt-1 text-warning">{issueText}</p> : null}
      {matchedRows.length > 0 ? (
        <p className="mt-1 break-words text-ink-3">
          样例：
          {matchedRows
            .slice(0, 2)
            .map((row) => `#${row.row_index} ${row.value ?? "（空）"}`)
            .join(" · ")}
        </p>
      ) : null}
      {result.rows_truncated ? (
        <p className="mt-1 text-ink-3">结果仅预览前 10 行。</p>
      ) : null}
    </div>
  );
}

function IssuesList({ issues }: { issues: ManualValidationIssue[] }) {
  if (!issues.length) return null;
  return (
    <div className="space-y-1">
      {issues.map((issue, index) => (
        <p
          key={`${issue.path}-${issue.code}-${index}`}
          className="text-[11px] leading-4 text-danger"
          role="alert"
        >
          {issue.message}
          {issueHelp(issue.code) ? (
            <span className="block text-ink-3">{issueHelp(issue.code)}</span>
          ) : null}
        </p>
      ))}
    </div>
  );
}

function ReplaceLiteralsEditor({
  transform,
  disabled,
  onChange,
}: {
  transform: ManualTransform;
  disabled: boolean;
  onChange: (next: ManualTransform) => void;
}) {
  const initial = useMemo(() => {
    const values = transform.values;
    if (values && typeof values === "object" && !Array.isArray(values)) {
      return Object.entries(values as Record<string, unknown>).map(
        ([oldValue, newValue]) =>
          [
            oldValue,
            typeof newValue === "string" ? newValue : String(newValue ?? ""),
          ] as [string, string],
      );
    }
    return [] as Array<[string, string]>;
  }, [transform.values]);
  const [rows, setRows] = useState<Array<[string, string]>>(initial);

  function emit(next: Array<[string, string]>) {
    setRows(next);
    const values: Record<string, string> = {};
    for (const [oldValue, newValue] of next) {
      values[oldValue] = newValue;
    }
    onChange({ ...transform, values });
  }

  return (
    <div className="space-y-1.5">
      <p className="text-[11px] font-medium text-ink-2">字面量映射</p>
      {rows.map(([oldValue, newValue], index) => (
        <div key={index} className="flex items-center gap-1.5">
          <Input
            aria-label={`替换前 ${index + 1}`}
            className="h-8 min-w-0 px-2 font-mono text-xs"
            placeholder="原文本"
            value={oldValue}
            disabled={disabled}
            onChange={(event) => {
              const next = [...rows];
              next[index] = [event.target.value, newValue];
              emit(next);
            }}
          />
          <span className="text-ink-3" aria-hidden="true">
            →
          </span>
          <Input
            aria-label={`替换后 ${index + 1}`}
            className="h-8 min-w-0 px-2 font-mono text-xs"
            placeholder="新文本"
            value={newValue}
            disabled={disabled}
            onChange={(event) => {
              const next = [...rows];
              next[index] = [oldValue, event.target.value];
              emit(next);
            }}
          />
          <RowControlButton
            label={`删除字面量映射 ${index + 1}`}
            icon={<Trash2 size={13} aria-hidden="true" />}
            disabled={disabled}
            onClick={() => emit(rows.filter((_, i) => i !== index))}
          />
        </div>
      ))}
      <Button
        size="sm"
        variant="secondary"
        disabled={disabled || rows.length >= 50}
        onClick={() => emit([...rows, ["", ""]])}
      >
        <Plus size={13} aria-hidden="true" />
        添加映射
      </Button>
    </div>
  );
}

function TransformParams({
  fieldKey,
  index,
  transform,
  disabled,
  onChange,
}: {
  fieldKey: string;
  index: number;
  transform: ManualTransform;
  disabled: boolean;
  onChange: (next: ManualTransform) => void;
}) {
  const op = transform.op;
  const stringValue = (key: string, fallback = "") =>
    typeof transform[key] === "string" ? (transform[key] as string) : fallback;
  const booleanValue = (key: string, fallback = false) =>
    typeof transform[key] === "boolean" ? (transform[key] as boolean) : fallback;

  if (op === "trim" || op === "collapse_whitespace") {
    return (
      <p className="text-[11px] leading-4 text-ink-3">
        {issueHelp(op) || "无需参数。"}
      </p>
    );
  }
  if (op === "regex_replace" || op === "reject_if" || op === "accept_if") {
    return (
      <div className="space-y-1.5">
        <div>
          <label
            className="mb-1 block text-[11px] text-ink-2"
            htmlFor={`manual-${fieldKey}-${index}-pattern`}
          >
            正则表达式
          </label>
          <Input
            id={`manual-${fieldKey}-${index}-pattern`}
            className="h-8 px-2 font-mono text-xs"
            placeholder="例如 [^0-9,.-]"
            value={stringValue("pattern")}
            disabled={disabled}
            onChange={(event) =>
              onChange({ ...transform, pattern: event.target.value })
            }
          />
        </div>
        {op === "regex_replace" ? (
          <div>
            <label
              className="mb-1 block text-[11px] text-ink-2"
              htmlFor={`manual-${fieldKey}-${index}-replacement`}
            >
              替换为
            </label>
            <Input
              id={`manual-${fieldKey}-${index}-replacement`}
              className="h-8 px-2 font-mono text-xs"
              placeholder="留空表示删除匹配文本"
              value={stringValue("replacement")}
              disabled={disabled}
              onChange={(event) =>
                onChange({ ...transform, replacement: event.target.value })
              }
            />
          </div>
        ) : null}
        <label
          htmlFor={`manual-${fieldKey}-${index}-ignore-case`}
          className="flex items-center gap-2 text-[11px] text-ink-2"
        >
          <Checkbox
            id={`manual-${fieldKey}-${index}-ignore-case`}
            checked={booleanValue("ignore_case")}
            disabled={disabled}
            onChange={(event) =>
              onChange({ ...transform, ignore_case: event.target.checked })
            }
          />
          忽略大小写
        </label>
      </div>
    );
  }
  if (op === "replace_literals") {
    return (
      <ReplaceLiteralsEditor
        key={`${fieldKey}-${index}`}
        transform={transform}
        disabled={disabled}
        onChange={onChange}
      />
    );
  }
  if (op === "strip_prefix" || op === "strip_suffix") {
    const values = Array.isArray(transform.values)
      ? (transform.values as unknown[]).map((item) => String(item ?? ""))
      : null;
    return (
      <div className="space-y-1.5">
        {values ? (
          <div>
            <label
              className="mb-1 block text-[11px] text-ink-2"
              htmlFor={`manual-${fieldKey}-${index}-values`}
            >
              多个前后缀（每行一个）
            </label>
            <Textarea
              id={`manual-${fieldKey}-${index}-values`}
              className="min-h-16 px-2 py-1 font-mono text-xs"
              value={values.join("\n")}
              disabled={disabled}
              onChange={(event) =>
                onChange({
                  ...transform,
                  values: event.target.value.split("\n"),
                })
              }
            />
          </div>
        ) : (
          <div>
            <label
              className="mb-1 block text-[11px] text-ink-2"
              htmlFor={`manual-${fieldKey}-${index}-value`}
            >
              {op === "strip_prefix" ? "前缀文本" : "后缀文本"}
            </label>
            <Input
              id={`manual-${fieldKey}-${index}-value`}
              className="h-8 px-2 font-mono text-xs"
              value={stringValue("value")}
              disabled={disabled}
              onChange={(event) =>
                onChange({ ...transform, value: event.target.value })
              }
            />
          </div>
        )}
        <label
          htmlFor={`manual-${fieldKey}-${index}-ignore-case`}
          className="flex items-center gap-2 text-[11px] text-ink-2"
        >
          <Checkbox
            id={`manual-${fieldKey}-${index}-ignore-case`}
            checked={booleanValue("ignore_case")}
            disabled={disabled}
            onChange={(event) =>
              onChange({ ...transform, ignore_case: event.target.checked })
            }
          />
          忽略大小写
        </label>
      </div>
    );
  }
  if (op === "prefix" || op === "suffix") {
    return (
      <div>
        <label
          className="mb-1 block text-[11px] text-ink-2"
          htmlFor={`manual-${fieldKey}-${index}-value`}
        >
          {op === "prefix" ? "添加的前缀" : "添加的后缀"}
        </label>
        <Input
          id={`manual-${fieldKey}-${index}-value`}
          className="h-8 px-2 font-mono text-xs"
          value={stringValue("value")}
          disabled={disabled}
          onChange={(event) => onChange({ ...transform, value: event.target.value })}
        />
      </div>
    );
  }
  if (op === "max_length") {
    return (
      <div>
        <label
          className="mb-1 block text-[11px] text-ink-2"
          htmlFor={`manual-${fieldKey}-${index}-max`}
        >
          最大长度（1–100000）
        </label>
        <Input
          id={`manual-${fieldKey}-${index}-max`}
          className="h-8 px-2 font-mono text-xs"
          inputMode="numeric"
          value={
            typeof transform.value === "number"
              ? String(transform.value)
              : String(transform.value ?? "")
          }
          disabled={disabled}
          onChange={(event) => {
            const raw = event.target.value.trim();
            onChange({
              ...transform,
              value: /^\d+$/.test(raw) ? Number(raw) : raw,
            });
          }}
        />
      </div>
    );
  }
  if (op === "html_encode") {
    return (
      <label
        htmlFor={`manual-${fieldKey}-${index}-quote`}
        className="flex items-center gap-2 text-[11px] text-ink-2"
      >
        <Checkbox
          id={`manual-${fieldKey}-${index}-quote`}
          checked={booleanValue("quote", true)}
          disabled={disabled}
          onChange={(event) => onChange({ ...transform, quote: event.target.checked })}
        />
        转义引号
      </label>
    );
  }
  if (op === "js_string_encode") {
    return (
      <label
        htmlFor={`manual-${fieldKey}-${index}-escape-non-ascii`}
        className="flex items-center gap-2 text-[11px] text-ink-2"
      >
        <Checkbox
          id={`manual-${fieldKey}-${index}-escape-non-ascii`}
          checked={booleanValue("escape_non_ascii")}
          disabled={disabled}
          onChange={(event) =>
            onChange({ ...transform, escape_non_ascii: event.target.checked })
          }
        />
        转义非 ASCII 字符
      </label>
    );
  }
  if (op === "url_encode" || op === "url_decode") {
    return (
      <div className="space-y-1.5">
        <div className="grid grid-cols-[minmax(0,1fr)_90px] gap-2">
          <div>
            <label
              className="mb-1 block text-[11px] text-ink-2"
              htmlFor={`manual-${fieldKey}-${index}-encoding`}
            >
              字符编码
            </label>
            <Input
              id={`manual-${fieldKey}-${index}-encoding`}
              className="h-8 px-2 font-mono text-xs"
              placeholder="utf-8"
              value={stringValue("encoding", "utf-8")}
              disabled={disabled}
              onChange={(event) =>
                onChange({ ...transform, encoding: event.target.value })
              }
            />
          </div>
          <label
            htmlFor={`manual-${fieldKey}-${index}-plus-as-space`}
            className="flex items-end gap-1.5 pb-1.5 text-[11px] text-ink-2"
          >
            <Checkbox
              id={`manual-${fieldKey}-${index}-plus-as-space`}
              checked={booleanValue("plus_as_space", op === "url_encode")}
              disabled={disabled}
              onChange={(event) =>
                onChange({ ...transform, plus_as_space: event.target.checked })
              }
            />
            + 当空格
          </label>
        </div>
        {op === "url_encode" ? (
          <div>
            <label
              className="mb-1 block text-[11px] text-ink-2"
              htmlFor={`manual-${fieldKey}-${index}-safe`}
            >
              不编码字符（safe）
            </label>
            <Input
              id={`manual-${fieldKey}-${index}-safe`}
              className="h-8 px-2 font-mono text-xs"
              value={stringValue("safe")}
              disabled={disabled}
              onChange={(event) => onChange({ ...transform, safe: event.target.value })}
            />
          </div>
        ) : null}
      </div>
    );
  }
  if (op === "base64_encode" || op === "base64_decode") {
    return (
      <div className="grid grid-cols-[minmax(0,1fr)_88px] gap-2">
        <div>
          <label
            className="mb-1 block text-[11px] text-ink-2"
            htmlFor={`manual-${fieldKey}-${index}-encoding`}
          >
            字符编码
          </label>
          <Input
            id={`manual-${fieldKey}-${index}-encoding`}
            className="h-8 px-2 font-mono text-xs"
            placeholder="utf-8"
            value={stringValue("encoding", "utf-8")}
            disabled={disabled}
            onChange={(event) =>
              onChange({ ...transform, encoding: event.target.value })
            }
          />
        </div>
        <label
          htmlFor={`manual-${fieldKey}-${index}-urlsafe`}
          className="flex items-end gap-1.5 pb-1.5 text-[11px] text-ink-2"
        >
          <Checkbox
            id={`manual-${fieldKey}-${index}-urlsafe`}
            checked={booleanValue("urlsafe")}
            disabled={disabled}
            onChange={(event) =>
              onChange({ ...transform, urlsafe: event.target.checked })
            }
          />
          URL 安全
        </label>
      </div>
    );
  }
  return null;
}

function sourceUsesSelector(source: ManualSource): boolean {
  return source.type !== "constant";
}

function sourceInputLabel(source: ManualSource): {
  label: string;
  placeholder: string;
} {
  if (CSS_SOURCE_TYPES.has(source.type)) {
    return {
      label: "CSS 选择器",
      placeholder:
        source.type === "css_attr" ? "例如 a.product-link" : "例如 .product-title",
    };
  }
  if (XPATH_SOURCE_TYPES.has(source.type)) {
    return {
      label: "XPath（相对行，以 . 开头）",
      placeholder: "例如 .//h3 或 .//a/@href",
    };
  }
  return { label: "固定值", placeholder: "例如 EUR" };
}

export function ManualFieldPanel({
  document,
  selectedFieldKey,
  readOnly,
  updateDocument,
  localIssues,
  sourceChecks,
  onCheckSource,
  onLocateSource,
  onRequestRemoveSource,
}: ManualFieldPanelProps) {
  const field: ManualField | null =
    selectedFieldKey && document.fields[selectedFieldKey]
      ? document.fields[selectedFieldKey]
      : null;
  const fieldKey = selectedFieldKey ?? "";

  if (!field) {
    return (
      <section
        aria-label="当前字段"
        className="flex h-full min-h-[260px] flex-col items-start justify-center gap-2 rounded-panel border border-dashed border-line-strong bg-surface px-4 py-6 text-xs text-ink-3"
      >
        <p className="text-sm font-semibold text-ink">还没有选中字段</p>
        <p className="max-w-sm leading-5">
          先在左侧「字段蓝图」添加字段，或在样本预览中点击元素新建字段。字段保存后即可配置来源回退和处理链。
        </p>
      </section>
    );
  }

  const fieldIssues = localIssues.filter(
    (issue) =>
      issue.path === `fields.${fieldKey}` ||
      issue.path.startsWith(`fields.${fieldKey}.`),
  );
  const headerIssues = localIssues.filter(
    (issue) =>
      ["label", "output", "type", "required"].some((part) =>
        issue.path.startsWith(`fields.${fieldKey}.${part}`),
      ) &&
      !issue.path.startsWith(`fields.${fieldKey}.sources`) &&
      !issue.path.startsWith(`fields.${fieldKey}.transforms`),
  );
  const fieldNameIssues = localIssues.filter(
    (issue) => issue.path === `fields.${fieldKey}`,
  );

  function updateField(mutator: (current: ManualField, draft: ManualDocument) => void) {
    updateDocument((draft) => {
      const current = draft.fields[fieldKey];
      if (!current) return;
      mutator(current, draft);
    });
  }

  function updateSource(sourceIndex: number, mutator: (source: ManualSource) => void) {
    updateField((current) => {
      const source = current.sources[sourceIndex];
      if (!source) return;
      mutator(source);
    });
  }

  function updateTransform(index: number, next: ManualTransform) {
    updateField((current) => {
      current.transforms[index] = next;
    });
  }

  function moveTransform(index: number, direction: -1 | 1) {
    updateField((current) => {
      const target = index + direction;
      if (target < 0 || target >= current.transforms.length) return;
      const [item] = current.transforms.splice(index, 1);
      if (item) current.transforms.splice(target, 0, item);
    });
  }

  function removeTransform(index: number) {
    updateField((current) => {
      current.transforms.splice(index, 1);
    });
  }

  function addTransform(op: string) {
    updateField((current) => {
      current.transforms.push(createTransform(op));
    });
  }

  function addSource() {
    updateField((current) => {
      if (current.sources.length >= 10) return;
      current.sources.push(defaultSource("css_text"));
    });
  }

  function changeSourceType(sourceIndex: number, nextType: string) {
    updateSource(sourceIndex, (source) => {
      const previous = source.type;
      const next = defaultSource(nextType);
      if (CSS_SOURCE_TYPES.has(previous) && CSS_SOURCE_TYPES.has(nextType)) {
        next.selector = source.selector ?? "";
      } else if (XPATH_SOURCE_TYPES.has(previous) && XPATH_SOURCE_TYPES.has(nextType)) {
        next.xpath = source.xpath ?? "";
      }
      if (ATTR_SOURCE_TYPES.has(nextType) && source.attr) next.attr = source.attr;
      Object.keys(source).forEach((key) => {
        delete (source as unknown as Record<string, unknown>)[key];
      });
      Object.assign(source, next);
    });
  }

  const transformMenuGroups: RowActionItem[][] = TRANSFORM_GROUPS.map((group) =>
    TRANSFORM_OPTIONS.filter((option) => option.group === group).map((option) => ({
      key: option.op,
      label: option.label,
      hint: option.hint,
      onSelect: () => addTransform(option.op),
    })),
  );

  return (
    <section
      aria-label="当前字段"
      className="flex h-full min-h-0 flex-col rounded-panel border border-line bg-surface"
    >
      <header className="shrink-0 space-y-2 border-b border-line px-3 py-3">
        <div className="flex items-center justify-between gap-2">
          <div className="min-w-0">
            <h2 className="truncate text-sm font-semibold text-ink">
              {field.label || "未命名字段"}
            </h2>
            <p className="mt-0.5 text-[11px] text-ink-3">
              字段键{" "}
              <code className="font-mono text-[11px] text-ink-2">{fieldKey}</code> ·{" "}
              {fieldTypeLabel(field.type)}
            </p>
          </div>
        </div>
        <div className="grid grid-cols-2 gap-2">
          <div className="min-w-0">
            <label
              className="mb-1 block text-[11px] font-medium text-ink-2"
              htmlFor="manual-field-label"
            >
              显示名
            </label>
            <Input
              id="manual-field-label"
              className="h-8 px-2 text-xs"
              value={field.label}
              disabled={readOnly}
              maxLength={100}
              onChange={(event) =>
                updateField((current) => {
                  current.label = event.target.value;
                })
              }
            />
          </div>
          <div className="min-w-0">
            <label
              className="mb-1 block text-[11px] font-medium text-ink-2"
              htmlFor="manual-field-output"
            >
              输出列名
            </label>
            <Input
              id="manual-field-output"
              className="h-8 px-2 text-xs"
              value={field.output}
              disabled={readOnly}
              maxLength={60}
              onChange={(event) =>
                updateField((current) => {
                  current.output = event.target.value;
                })
              }
            />
          </div>
          <div className="min-w-0">
            <label
              className="mb-1 block text-[11px] font-medium text-ink-2"
              htmlFor="manual-field-type"
            >
              类型
            </label>
            <Select
              id="manual-field-type"
              className="h-8 px-2 text-xs"
              value={field.type}
              disabled={readOnly}
              onChange={(event) =>
                updateField((current) => {
                  current.type = event.target.value as ManualField["type"];
                })
              }
            >
              {FIELD_TYPE_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </Select>
          </div>
          <label
            htmlFor="manual-field-required"
            className="flex items-end gap-2 pb-1.5 text-[11px] text-ink-2"
          >
            <Checkbox
              id="manual-field-required"
              checked={field.required}
              disabled={readOnly}
              onChange={(event) =>
                updateField((current) => {
                  current.required = event.target.checked;
                })
              }
            />
            必填字段
          </label>
        </div>
        <IssuesList issues={[...fieldNameIssues, ...headerIssues]} />
      </header>

      <div className="min-h-0 flex-1 space-y-4 overflow-y-auto p-3">
        <section aria-labelledby="manual-sources-title" className="space-y-2">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h3 id="manual-sources-title" className="text-xs font-semibold text-ink">
                取值来源链
              </h3>
              <p className="text-[10px] leading-4 text-ink-3">
                按顺序回退：前一条为空、被处理链拒绝或类型不符时继续下一条。
              </p>
            </div>
            <Button
              size="sm"
              variant="secondary"
              disabled={readOnly || field.sources.length >= 10}
              onClick={addSource}
            >
              <Plus size={13} aria-hidden="true" />
              添加来源
            </Button>
          </div>
          {field.sources.length === 0 ? (
            <p className="rounded-control border border-dashed border-line-strong px-2 py-2 text-[11px] leading-4 text-ink-3">
              还没有来源。可在样本预览中选择元素，或点击「添加来源」手工输入
              CSS／XPath。
            </p>
          ) : (
            <ol className="space-y-2">
              {field.sources.map((source, index) => {
                const title = sourceUsesSelector(source)
                  ? sourceInputLabel(source)
                  : sourceInputLabel(source);
                const sourcePath = `fields.${fieldKey}.sources[${index}]`;
                const sourceIssues = fieldIssues.filter(
                  (issue) =>
                    issue.path === sourcePath ||
                    issue.path.startsWith(`${sourcePath}.`),
                );
                const checkKey = `${fieldKey}#${index}`;
                const state = sourceChecks[checkKey];
                const excludeCount = source.exclude_selectors?.length ?? 0;
                return (
                  <li
                    key={index}
                    id={`manual-source-${fieldKey}-${index}`}
                    className="rounded-control border border-line bg-surface-muted/60 p-2"
                  >
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-[11px] font-medium text-ink-2">
                        来源 {index + 1}
                        {index === 0 ? "（主）" : "（回退）"}
                      </span>
                      <span className="ml-auto flex items-center">
                        <RowControlButton
                          label={`上移来源 ${index + 1}`}
                          icon={<ArrowUp size={13} aria-hidden="true" />}
                          disabled={readOnly || index === 0}
                          onClick={() =>
                            updateField((current) => {
                              const target = index - 1;
                              if (target < 0) return;
                              const [item] = current.sources.splice(index, 1);
                              if (item) current.sources.splice(target, 0, item);
                            })
                          }
                        />
                        <RowControlButton
                          label={`下移来源 ${index + 1}`}
                          icon={<ArrowDown size={13} aria-hidden="true" />}
                          disabled={readOnly || index === field.sources.length - 1}
                          onClick={() =>
                            updateField((current) => {
                              const target = index + 1;
                              if (target >= current.sources.length) return;
                              const [item] = current.sources.splice(index, 1);
                              if (item) current.sources.splice(target, 0, item);
                            })
                          }
                        />
                        <RowControlButton
                          label={`删除来源 ${index + 1}`}
                          icon={<Trash2 size={13} aria-hidden="true" />}
                          disabled={readOnly}
                          onClick={() => onRequestRemoveSource(fieldKey, index)}
                        />
                      </span>
                    </div>
                    <div className="mt-1.5 space-y-1.5">
                      <div>
                        <label
                          className="mb-1 block text-[11px] text-ink-2"
                          htmlFor={`manual-source-type-${index}`}
                        >
                          来源类型
                        </label>
                        <Select
                          id={`manual-source-type-${index}`}
                          className="h-8 px-2 text-xs"
                          value={source.type}
                          disabled={readOnly}
                          onChange={(event) =>
                            changeSourceType(index, event.target.value)
                          }
                        >
                          {SOURCE_TYPE_OPTIONS.map((option) => (
                            <option key={option.value} value={option.value}>
                              {option.label}
                            </option>
                          ))}
                        </Select>
                      </div>
                      {source.type === "constant" ? (
                        <div>
                          <label
                            className="mb-1 block text-[11px] text-ink-2"
                            htmlFor={`manual-source-value-${index}`}
                          >
                            固定值
                          </label>
                          <Input
                            id={`manual-source-value-${index}`}
                            className="h-8 px-2 font-mono text-xs"
                            value={source.value ?? ""}
                            disabled={readOnly}
                            onChange={(event) =>
                              updateSource(index, (item) => {
                                item.value = event.target.value;
                              })
                            }
                          />
                        </div>
                      ) : (
                        <>
                          <div>
                            <label
                              className="mb-1 block text-[11px] text-ink-2"
                              htmlFor={`manual-source-selector-${index}`}
                            >
                              {title.label}
                            </label>
                            {CSS_SOURCE_TYPES.has(source.type) ? (
                              <Input
                                id={`manual-source-selector-${index}`}
                                className="h-8 px-2 font-mono text-xs"
                                placeholder={title.placeholder}
                                value={
                                  typeof source.selector === "string"
                                    ? source.selector
                                    : ""
                                }
                                disabled={readOnly}
                                onChange={(event) =>
                                  updateSource(index, (item) => {
                                    item.selector = event.target.value;
                                  })
                                }
                              />
                            ) : XPATH_SOURCE_TYPES.has(source.type) ? (
                              <Input
                                id={`manual-source-selector-${index}`}
                                className="h-8 px-2 font-mono text-xs"
                                placeholder={title.placeholder}
                                value={source.xpath ?? ""}
                                disabled={readOnly}
                                onChange={(event) =>
                                  updateSource(index, (item) => {
                                    item.xpath = event.target.value;
                                  })
                                }
                              />
                            ) : null}
                          </div>
                          {ATTR_SOURCE_TYPES.has(source.type) ? (
                            <div className="grid grid-cols-[minmax(0,1fr)_auto] items-end gap-2">
                              <div>
                                <label
                                  className="mb-1 block text-[11px] text-ink-2"
                                  htmlFor={`manual-source-attr-${index}`}
                                >
                                  属性名
                                </label>
                                <Input
                                  id={`manual-source-attr-${index}`}
                                  className="h-8 px-2 font-mono text-xs"
                                  placeholder="例如 href 或 src"
                                  value={source.attr ?? ""}
                                  disabled={readOnly}
                                  onChange={(event) =>
                                    updateSource(index, (item) => {
                                      item.attr = event.target.value;
                                    })
                                  }
                                />
                              </div>
                              <label
                                htmlFor={`manual-source-absolute-${index}`}
                                className="flex items-center gap-1.5 pb-1.5 text-[11px] text-ink-2"
                              >
                                <Checkbox
                                  id={`manual-source-absolute-${index}`}
                                  checked={Boolean(source.absolute)}
                                  disabled={readOnly}
                                  onChange={(event) =>
                                    updateSource(index, (item) => {
                                      item.absolute = event.target.checked;
                                    })
                                  }
                                />
                                绝对地址
                              </label>
                            </div>
                          ) : null}
                          {HTML_SOURCE_TYPES.has(source.type) && excludeCount > 0 ? (
                            <p className="text-[10px] leading-4 text-ink-3">
                              已保留排除选择器 {excludeCount} 条。
                            </p>
                          ) : null}
                        </>
                      )}
                      <IssuesList issues={sourceIssues} />
                      {sourceUsesSelector(source) ? (
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Button
                            size="sm"
                            variant="secondary"
                            disabled={
                              readOnly ||
                              Boolean(state?.busy) ||
                              !document.record.selector
                            }
                            title={
                              !document.record.selector
                                ? "先设置行选择器"
                                : "在样本的每一行内校验该来源"
                            }
                            onClick={() => onCheckSource(fieldKey, index)}
                          >
                            {state?.busy ? "校验中…" : "校验"}
                          </Button>
                          <Button
                            size="sm"
                            variant="ghost"
                            disabled={!document.record.selector}
                            title="在样本预览中高亮该来源命中的元素"
                            onClick={() => onLocateSource(fieldKey, index)}
                          >
                            <Crosshair size={13} aria-hidden="true" />
                            在页面中定位
                          </Button>
                        </div>
                      ) : null}
                      <SourceCheckSummary state={state} />
                    </div>
                  </li>
                );
              })}
            </ol>
          )}
        </section>

        <section aria-labelledby="manual-transforms-title" className="space-y-2">
          <div className="flex items-center justify-between gap-2">
            <div>
              <h3
                id="manual-transforms-title"
                className="text-xs font-semibold text-ink"
              >
                处理链
              </h3>
              <p className="text-[10px] leading-4 text-ink-3">
                按顺序处理来源值；拒绝或清空时回退到下一条来源。
              </p>
            </div>
            <RowActionsMenu
              label="添加处理步"
              groups={transformMenuGroups}
              disabled={readOnly || field.transforms.length >= 20}
              trigger={
                <Button
                  size="sm"
                  variant="secondary"
                  disabled={readOnly || field.transforms.length >= 20}
                >
                  <Plus size={13} aria-hidden="true" />
                  添加处理步
                </Button>
              }
            />
          </div>
          {field.transforms.length === 0 ? (
            <p className="rounded-control border border-dashed border-line-strong px-2 py-2 text-[11px] leading-4 text-ink-3">
              还没有处理步。常见清洗：去除首尾空白、正则去符号、逗号转小数点。
            </p>
          ) : (
            <ol className="space-y-2">
              {field.transforms.map((transform, index) => {
                const itemPath = `fields.${fieldKey}.transforms[${index}]`;
                const transformIssues = fieldIssues.filter(
                  (issue) =>
                    issue.path === itemPath || issue.path.startsWith(`${itemPath}.`),
                );
                const option = TRANSFORM_OPTIONS.find(
                  (item) => item.op === transform.op,
                );
                return (
                  <li
                    key={index}
                    id={`manual-transform-${fieldKey}-${index}`}
                    className={cn(
                      "rounded-control border bg-surface-muted/60 p-2",
                      transformIssues.length ? "border-danger/40" : "border-line",
                    )}
                  >
                    <div className="flex items-center gap-1.5">
                      <span className="text-[11px] font-medium text-ink">
                        {index + 1}. {transformLabel(transform.op)}
                      </span>
                      <span className="ml-auto flex items-center">
                        <RowControlButton
                          label={`上移处理步 ${index + 1}`}
                          icon={<ArrowUp size={13} aria-hidden="true" />}
                          disabled={readOnly || index === 0}
                          onClick={() => moveTransform(index, -1)}
                        />
                        <RowControlButton
                          label={`下移处理步 ${index + 1}`}
                          icon={<ArrowDown size={13} aria-hidden="true" />}
                          disabled={readOnly || index === field.transforms.length - 1}
                          onClick={() => moveTransform(index, 1)}
                        />
                        <RowControlButton
                          label={`删除处理步 ${index + 1}`}
                          icon={<Trash2 size={13} aria-hidden="true" />}
                          disabled={readOnly}
                          onClick={() => removeTransform(index)}
                        />
                      </span>
                    </div>
                    {option ? (
                      <p className="mt-0.5 text-[10px] leading-4 text-ink-3">
                        {option.hint}
                      </p>
                    ) : null}
                    <div className="mt-1.5 space-y-1.5">
                      <TransformParams
                        fieldKey={fieldKey}
                        index={index}
                        transform={transform}
                        disabled={readOnly}
                        onChange={(next) => updateTransform(index, next)}
                      />
                      <IssuesList issues={transformIssues} />
                    </div>
                  </li>
                );
              })}
            </ol>
          )}
        </section>
      </div>
    </section>
  );
}
