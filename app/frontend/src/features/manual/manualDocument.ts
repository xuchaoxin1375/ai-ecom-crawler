import { stringify as stringifyYaml } from "yaml";
import type {
  ManualAdvance,
  ManualDocument,
  ManualField,
  ManualFieldType,
  ManualSelectorValue,
  ManualSource,
  ManualTransform,
} from "../../lib/api";
import type { PickerFieldPayload } from "./manualPicker";

export interface ManualValidationIssue {
  path: string;
  code: string;
  message: string;
}

export interface ManualPatchIssue extends ManualValidationIssue {
  severity?: string;
}

export const FIELD_TYPE_OPTIONS: Array<{ value: ManualFieldType; label: string }> = [
  { value: "text", label: "文本" },
  { value: "number", label: "数字" },
  { value: "date", label: "日期" },
  { value: "url", label: "URL" },
  { value: "html", label: "HTML" },
];

export const SOURCE_TYPE_OPTIONS: Array<{ value: string; label: string }> = [
  { value: "css_text", label: "CSS 文本" },
  { value: "css_html", label: "CSS HTML" },
  { value: "css_attr", label: "CSS 属性" },
  { value: "xpath_text", label: "XPath 文本" },
  { value: "xpath_html", label: "XPath HTML" },
  { value: "xpath_attr", label: "XPath 属性" },
  { value: "constant", label: "固定值" },
];

export const CSS_SOURCE_TYPES = new Set(["css_text", "css_html", "css_attr"]);
export const XPATH_SOURCE_TYPES = new Set(["xpath_text", "xpath_html", "xpath_attr"]);
export const ATTR_SOURCE_TYPES = new Set(["css_attr", "xpath_attr"]);
export const HTML_SOURCE_TYPES = new Set(["css_html", "xpath_html"]);

const FIELD_KEY_RE = /^[a-z][a-z0-9_]*$/;
const ATTR_RE = /^[a-zA-Z][a-zA-Z0-9_-]*$/;

export function sourceTypeLabel(type: string): string {
  return SOURCE_TYPE_OPTIONS.find((item) => item.value === type)?.label ?? type;
}

export function fieldTypeLabel(type: string): string {
  return FIELD_TYPE_OPTIONS.find((item) => item.value === type)?.label ?? type;
}

export function cloneDocument(document: ManualDocument): ManualDocument {
  return JSON.parse(JSON.stringify(document)) as ManualDocument;
}

export function emptyManualDocument(ruleId?: string): ManualDocument {
  return {
    schema_version: "manual-v1",
    kind: "manual-experiment",
    ...(ruleId ? { rule_id: ruleId } : {}),
    fetch: { engine: "static" },
    record: { mode: "rows" },
    fields: {},
    advance: { type: "none" },
    output: { format: "csv" },
  };
}

export function normalizeManualDocument(
  document: Partial<ManualDocument>,
): ManualDocument {
  const fields: Record<string, ManualField> = {};
  for (const [key, field] of Object.entries(document.fields ?? {})) {
    if (!field) continue;
    fields[key] = {
      label: field.label ?? "",
      type: field.type ?? "text",
      required: Boolean(field.required),
      output: field.output ?? key,
      sources: Array.isArray(field.sources)
        ? (field.sources as ManualSource[]).map((source) => ({ ...source }))
        : [],
      transforms: Array.isArray(field.transforms)
        ? (field.transforms as ManualTransform[]).map((item) => ({ ...item }))
        : [],
    };
  }
  const advanceIn = document.advance ?? { type: "none" };
  const advance: ManualAdvance = { type: advanceIn.type ?? "none" };
  if (advanceIn.type === "next_link") {
    if (advanceIn.selector !== undefined) advance.selector = advanceIn.selector;
    if (advanceIn.rel !== undefined) advance.rel = advanceIn.rel;
  } else if (advanceIn.type === "page_param") {
    advance.param = advanceIn.param ?? "page";
    advance.start = advanceIn.start ?? 1;
  }
  const recordIn = document.record ?? { mode: "rows" };
  const record: ManualDocument["record"] = { mode: "rows" };
  if (recordIn.selector !== undefined) record.selector = recordIn.selector;
  if (recordIn.key_fields !== undefined) record.key_fields = [...recordIn.key_fields];
  return {
    schema_version: "manual-v1",
    kind: "manual-experiment",
    ...(document.rule_id ? { rule_id: document.rule_id } : {}),
    fetch: { engine: document.fetch?.engine === "browser" ? "browser" : "static" },
    record,
    fields,
    advance,
    output: { format: document.output?.format === "json" ? "json" : "csv" },
  };
}

export function fieldEntries(
  document: ManualDocument,
): Array<{ key: string; field: ManualField; index: number }> {
  return Object.entries(document.fields).map(([key, field], index) => ({
    key,
    field,
    index,
  }));
}

export function isXPathSelector(selector: ManualSelectorValue | undefined): boolean {
  return typeof selector === "object" && selector !== null && "xpath" in selector;
}

export function selectorText(selector: ManualSelectorValue | undefined): string {
  if (selector === undefined) return "";
  if (typeof selector === "string") return selector;
  return selector.xpath ?? "";
}

export function selectorKind(
  selector: ManualSelectorValue | undefined,
): "css" | "xpath" {
  return isXPathSelector(selector) ? "xpath" : "css";
}

export function makeSelectorValue(
  kind: "css" | "xpath",
  text: string,
): ManualSelectorValue | undefined {
  const trimmed = text.trim();
  if (!trimmed) return undefined;
  return kind === "xpath" ? { xpath: trimmed } : trimmed;
}

export function sourceSelector(source: ManualSource): ManualSelectorValue | undefined {
  if (CSS_SOURCE_TYPES.has(source.type)) {
    return source.selector;
  }
  if (XPATH_SOURCE_TYPES.has(source.type) && source.xpath !== undefined) {
    return { xpath: source.xpath };
  }
  return undefined;
}

export function effectiveKeyFields(document: ManualDocument): string[] {
  const explicit = document.record.key_fields;
  if (Array.isArray(explicit) && explicit.length > 0) return explicit;
  const entries = fieldEntries(document);
  const firstUrl = entries.find(({ field }) => field.type === "url");
  if (firstUrl) return [firstUrl.key];
  return entries.map(({ key }) => key);
}

export function nextFieldKey(document: ManualDocument): {
  key: string;
  ordinal: number;
} {
  const existing = new Set(Object.keys(document.fields));
  let ordinal = Object.keys(document.fields).length + 1;
  let key = `field_${ordinal}`;
  while (existing.has(key)) {
    ordinal += 1;
    key = `field_${ordinal}`;
  }
  return { key, ordinal };
}

export function nextOutputName(document: ManualDocument, ordinal: number): string {
  const used = new Set(
    fieldEntries(document).map(({ key, field }) => (field.output || key).trim()),
  );
  let value = `字段 ${ordinal}`;
  let suffix = ordinal;
  while (used.has(value)) {
    suffix += 1;
    value = `字段 ${suffix}`;
  }
  return value;
}

export function newField(
  document: ManualDocument,
  type: ManualFieldType = "text",
): { key: string; field: ManualField; ordinal: number } {
  const { key, ordinal } = nextFieldKey(document);
  return {
    key,
    ordinal,
    field: {
      label: `字段 ${ordinal}`,
      type,
      required: false,
      output: nextOutputName(document, ordinal),
      sources: [],
      transforms: [],
    },
  };
}

export function defaultSource(type: string): ManualSource {
  if (CSS_SOURCE_TYPES.has(type)) {
    if (type === "css_attr") {
      return { type, selector: "", attr: "href" };
    }
    return { type, selector: "" };
  }
  if (XPATH_SOURCE_TYPES.has(type)) {
    if (type === "xpath_attr") {
      return { type, xpath: "", attr: "href" };
    }
    return { type, xpath: "" };
  }
  return { type: "constant", value: "" };
}

export function defaultAdvanceFor(type: ManualAdvance["type"]): ManualAdvance {
  if (type === "next_link") return { type: "next_link" };
  if (type === "page_param") return { type: "page_param", param: "page", start: 1 };
  return { type: "none" };
}

export type PickChoiceKind = "text" | "link" | "image" | "html" | "attr";

export interface PickChoiceLike {
  kind: PickChoiceKind;
  attr?: string;
  label?: string;
}

export function makeSourceFromChoice(
  pick: PickerFieldPayload,
  choice: PickChoiceLike,
): { source: ManualSource; fieldType: ManualFieldType; addTrim: boolean } | null {
  if (choice.kind === "text") {
    return {
      source: { type: "css_text", selector: pick.selector },
      fieldType: "text",
      addTrim: true,
    };
  }
  if (choice.kind === "link") {
    if (!pick.link) return null;
    return {
      source: {
        type: "css_attr",
        selector: pick.link.selector,
        attr: "href",
        absolute: true,
      },
      fieldType: "url",
      addTrim: false,
    };
  }
  if (choice.kind === "image") {
    if (!pick.image) return null;
    return {
      source: {
        type: "css_attr",
        selector: pick.image.selector,
        attr: "src",
        absolute: true,
      },
      fieldType: "url",
      addTrim: false,
    };
  }
  if (choice.kind === "html") {
    return {
      source: { type: "css_html", selector: pick.selector },
      fieldType: "html",
      addTrim: false,
    };
  }
  if (choice.kind === "attr") {
    if (!choice.attr) return null;
    const isUrl = choice.attr === "href" || choice.attr === "src";
    return {
      source: {
        type: "css_attr",
        selector: pick.selector,
        attr: choice.attr,
        ...(isUrl ? { absolute: true } : {}),
      },
      fieldType: isUrl ? "url" : "text",
      addTrim: false,
    };
  }
  return null;
}

export function outputValue(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "string") return value || "—";
  if (typeof value === "number") return String(value);
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

export function buildManualYaml(document: ManualDocument): string {
  return stringifyYaml(document, { lineWidth: 0 });
}

function validateSelectorShape(
  selector: unknown,
  path: string,
  issues: ManualValidationIssue[],
  options: { allowXPath: boolean; relativeXPath: boolean },
): void {
  if (typeof selector === "string") {
    if (!selector.trim()) {
      issues.push({ path, code: "REQUIRED", message: "选择器不能为空" });
      return;
    }
    if (selector.length > 1000) {
      issues.push({ path, code: "TOO_LONG", message: "CSS 选择器不能超过 1000 字符" });
    }
    return;
  }
  if (
    options.allowXPath &&
    selector &&
    typeof selector === "object" &&
    Object.keys(selector).length === 1 &&
    typeof (selector as { xpath?: unknown }).xpath === "string"
  ) {
    validateXPath(
      (selector as { xpath: string }).xpath,
      path,
      issues,
      options.relativeXPath,
    );
    return;
  }
  issues.push({
    path,
    code: "INVALID_VALUE",
    message: options.allowXPath
      ? "选择器必须是 CSS 字符串或 {xpath: '...'} 对象"
      : "CSS 来源的选择器必须是字符串",
  });
}

function validateXPath(
  value: string,
  path: string,
  issues: ManualValidationIssue[],
  relative: boolean,
): void {
  const text = value.trim();
  if (!text) {
    issues.push({ path, code: "REQUIRED", message: "XPath 不能为空" });
    return;
  }
  if (text.length > 2000) {
    issues.push({ path, code: "TOO_LONG", message: "XPath 不能超过 2000 字符" });
  }
  if (relative && !text.startsWith(".")) {
    issues.push({
      path,
      code: "INVALID_SELECTOR",
      message: "字段来源 XPath 必须相对于当前行，并以 . 开头",
    });
  }
}

function validateTransformFields(
  transform: ManualTransform,
  path: string,
  issues: ManualValidationIssue[],
): void {
  const booleanFlag = (key: string) => {
    if (key in transform && typeof transform[key] !== "boolean") {
      issues.push({
        path: `${path}.${key}`,
        code: "INVALID_TRANSFORM",
        message: "必须是布尔值",
      });
    }
  };
  const pattern = () => {
    const value = transform.pattern;
    if (typeof value !== "string" || !value.trim()) {
      issues.push({
        path: `${path}.pattern`,
        code: "INVALID_TRANSFORM",
        message: "正则表达式不能为空",
      });
      return;
    }
    if (value.length > 500) {
      issues.push({
        path: `${path}.pattern`,
        code: "INVALID_TRANSFORM",
        message: "正则表达式不能超过 500 字符",
      });
    }
    try {
      new RegExp(value, transform.ignore_case ? "i" : "");
    } catch (error) {
      issues.push({
        path: `${path}.pattern`,
        code: "INVALID_TRANSFORM",
        message: `正则表达式无效：${error instanceof Error ? error.message : String(error)}`,
      });
    }
  };
  const op = transform.op;
  if (op === "regex_replace") {
    pattern();
    if (typeof transform.replacement !== "string") {
      issues.push({
        path: `${path}.replacement`,
        code: "INVALID_TRANSFORM",
        message: "替换文本必须是字符串",
      });
    }
    booleanFlag("ignore_case");
    return;
  }
  if (op === "reject_if" || op === "accept_if") {
    pattern();
    booleanFlag("ignore_case");
    return;
  }
  if (op === "replace_literals") {
    const values = transform.values;
    if (
      !values ||
      typeof values !== "object" ||
      Array.isArray(values) ||
      Object.keys(values).length === 0
    ) {
      issues.push({
        path: `${path}.values`,
        code: "INVALID_TRANSFORM",
        message: "字面量替换至少需要一组非空映射",
      });
      return;
    }
    for (const [oldValue, newValue] of Object.entries(
      values as Record<string, unknown>,
    )) {
      if (!oldValue) {
        issues.push({
          path: `${path}.values`,
          code: "INVALID_TRANSFORM",
          message: "替换前文本不能为空",
        });
      }
      if (typeof newValue !== "string") {
        issues.push({
          path: `${path}.values`,
          code: "INVALID_TRANSFORM",
          message: "替换后文本必须是字符串",
        });
      }
    }
    return;
  }
  if (op === "strip_prefix" || op === "strip_suffix") {
    const hasValue = "value" in transform;
    const hasValues = "values" in transform;
    if (hasValue === hasValues) {
      issues.push({
        path: `${path}.value`,
        code: "INVALID_TRANSFORM",
        message: "需要 value 或 values 之一",
      });
    } else if (hasValue) {
      if (typeof transform.value !== "string" || !transform.value.trim()) {
        issues.push({
          path: `${path}.value`,
          code: "INVALID_TRANSFORM",
          message: "前后缀不能为空",
        });
      }
    } else if (
      !Array.isArray(transform.values) ||
      transform.values.length < 1 ||
      transform.values.some((item) => typeof item !== "string" || !item.trim())
    ) {
      issues.push({
        path: `${path}.values`,
        code: "INVALID_TRANSFORM",
        message: "每个前后缀都必须是字符串",
      });
    }
    booleanFlag("ignore_case");
    return;
  }
  if (op === "prefix" || op === "suffix") {
    if (typeof transform.value !== "string" || !transform.value.trim()) {
      issues.push({
        path: `${path}.value`,
        code: "INVALID_TRANSFORM",
        message: "前后缀不能为空",
      });
    }
    return;
  }
  if (op === "max_length") {
    const value = transform.value;
    if (
      typeof value !== "number" ||
      !Number.isInteger(value) ||
      value < 1 ||
      value > 100000
    ) {
      issues.push({
        path: `${path}.value`,
        code: "INVALID_TRANSFORM",
        message: "最大长度必须是 1–100000 的整数",
      });
    }
    return;
  }
  if (op === "html_encode") booleanFlag("quote");
  if (op === "js_string_encode") booleanFlag("escape_non_ascii");
  if (op === "url_encode" || op === "url_decode") {
    if (
      "encoding" in transform &&
      (typeof transform.encoding !== "string" || !transform.encoding.trim())
    ) {
      issues.push({
        path: `${path}.encoding`,
        code: "INVALID_TRANSFORM",
        message: "编码名不能为空",
      });
    }
    booleanFlag("plus_as_space");
    if (
      op === "url_encode" &&
      "safe" in transform &&
      typeof transform.safe !== "string"
    ) {
      issues.push({
        path: `${path}.safe`,
        code: "INVALID_TRANSFORM",
        message: "safe 必须是字符串",
      });
    }
  }
  if (op === "base64_encode" || op === "base64_decode") {
    if (
      "encoding" in transform &&
      (typeof transform.encoding !== "string" || !transform.encoding.trim())
    ) {
      issues.push({
        path: `${path}.encoding`,
        code: "INVALID_TRANSFORM",
        message: "编码名不能为空",
      });
    }
    booleanFlag("urlsafe");
  }
}

export const TRANSFORM_OPS = new Set([
  "trim",
  "collapse_whitespace",
  "regex_replace",
  "replace_literals",
  "strip_prefix",
  "strip_suffix",
  "prefix",
  "suffix",
  "reject_if",
  "accept_if",
  "max_length",
  "html_encode",
  "html_decode",
  "decode_entities",
  "url_encode",
  "url_decode",
  "unicode_encode",
  "unicode_decode",
  "js_string_encode",
  "js_string_decode",
  "base64_encode",
  "base64_decode",
]);

function validateSource(
  source: ManualSource,
  path: string,
  issues: ManualValidationIssue[],
): void {
  if (!source || typeof source !== "object") {
    issues.push({ path, code: "INVALID_VALUE", message: "来源必须是对象" });
    return;
  }
  if (!source.type) {
    issues.push({
      path: `${path}.type`,
      code: "REQUIRED",
      message: "来源类型不能为空",
    });
    return;
  }
  if (CSS_SOURCE_TYPES.has(source.type)) {
    if (
      source.type === "css_html" ||
      source.type === "css_text" ||
      source.type === "css_attr"
    ) {
      const selector = source.selector;
      if (selector === undefined) {
        issues.push({
          path: `${path}.selector`,
          code: "REQUIRED",
          message: "选择器不能为空",
        });
      } else {
        validateSelectorShape(selector, `${path}.selector`, issues, {
          allowXPath: false,
          relativeXPath: false,
        });
      }
    }
    if (ATTR_SOURCE_TYPES.has(source.type)) {
      if (typeof source.attr !== "string" || !ATTR_RE.test(source.attr)) {
        issues.push({
          path: `${path}.attr`,
          code: "INVALID_VALUE",
          message: "属性名必须以字母开头，只含字母、数字、下划线和连字符",
        });
      }
    }
    if (HTML_SOURCE_TYPES.has(source.type) && source.exclude_selectors) {
      source.exclude_selectors.forEach((item, index) =>
        validateSelectorShape(item, `${path}.exclude_selectors[${index}]`, issues, {
          allowXPath: true,
          relativeXPath: true,
        }),
      );
    }
  } else if (XPATH_SOURCE_TYPES.has(source.type)) {
    if (source.xpath === undefined) {
      issues.push({
        path: `${path}.xpath`,
        code: "REQUIRED",
        message: "XPath 不能为空",
      });
    } else {
      validateXPath(source.xpath, `${path}.xpath`, issues, true);
    }
    if (ATTR_SOURCE_TYPES.has(source.type)) {
      if (typeof source.attr !== "string" || !ATTR_RE.test(source.attr)) {
        issues.push({
          path: `${path}.attr`,
          code: "INVALID_VALUE",
          message: "属性名必须以字母开头，只含字母、数字、下划线和连字符",
        });
      }
    }
    if (HTML_SOURCE_TYPES.has(source.type) && source.exclude_selectors) {
      source.exclude_selectors.forEach((item, index) =>
        validateSelectorShape(item, `${path}.exclude_selectors[${index}]`, issues, {
          allowXPath: true,
          relativeXPath: true,
        }),
      );
    }
  } else if (source.type === "constant") {
    if (typeof source.value !== "string") {
      issues.push({
        path: `${path}.value`,
        code: "INVALID_VALUE",
        message: "固定值必须是字符串",
      });
    }
  } else {
    issues.push({
      path: `${path}.type`,
      code: "UNKNOWN_SOURCE_TYPE",
      message: `不支持的来源类型：${source.type}`,
    });
  }
}

export function validateManualDocument(
  document: ManualDocument,
): ManualValidationIssue[] {
  const issues: ManualValidationIssue[] = [];
  if (document.fetch.engine !== "static" && document.fetch.engine !== "browser") {
    issues.push({
      path: "fetch.engine",
      code: "INVALID_VALUE",
      message: "抓取引擎只能是 static 或 browser",
    });
  }
  if (document.record?.selector !== undefined) {
    validateSelectorShape(document.record.selector, "record.selector", issues, {
      allowXPath: true,
      relativeXPath: false,
    });
  }
  const entries = fieldEntries(document);
  if (entries.length > 50) {
    issues.push({
      path: "fields",
      code: "TOO_MANY",
      message: "字段数量不能超过 50 个",
    });
  }
  if (document.record?.key_fields !== undefined) {
    const keys = document.record.key_fields;
    if (!Array.isArray(keys) || keys.length < 1 || keys.length > 5) {
      issues.push({
        path: "record.key_fields",
        code: "INVALID_VALUE",
        message: "去重键必须是 1–5 个字段键",
      });
    } else {
      const seen = new Set<string>();
      keys.forEach((key, index) => {
        const path = `record.key_fields[${index}]`;
        if (!key) {
          issues.push({ path, code: "INVALID_VALUE", message: "去重键不能为空" });
        } else if (seen.has(key)) {
          issues.push({ path, code: "DUPLICATE_KEY", message: `去重键 ${key} 重复` });
        } else if (!(key in document.fields)) {
          issues.push({
            path,
            code: "UNKNOWN_FIELD",
            message: `去重键 ${key} 不是已声明字段`,
          });
        }
        seen.add(key);
      });
    }
  }
  const outputs = new Map<string, string>();
  for (const { key, field } of entries) {
    const path = `fields.${key}`;
    if (!FIELD_KEY_RE.test(key) || key.length > 40) {
      issues.push({
        path,
        code: "INVALID_KEY",
        message: "字段键必须以小写字母开头，只含小写字母、数字和下划线，最长 40 字符",
      });
    }
    if (!field.label?.trim()) {
      issues.push({
        path: `${path}.label`,
        code: "REQUIRED",
        message: "显示名不能为空",
      });
    } else if (field.label.length > 100) {
      issues.push({
        path: `${path}.label`,
        code: "INVALID_VALUE",
        message: "显示名不能超过 100 字符",
      });
    }
    if (!FIELD_TYPE_OPTIONS.some((item) => item.value === field.type)) {
      issues.push({
        path: `${path}.type`,
        code: "INVALID_VALUE",
        message: "不支持的字段类型",
      });
    }
    const output = (field.output ?? key).trim();
    if (!output) {
      issues.push({
        path: `${path}.output`,
        code: "REQUIRED",
        message: "输出列名不能为空",
      });
    } else if (output.length > 60) {
      issues.push({
        path: `${path}.output`,
        code: "INVALID_VALUE",
        message: "输出列名不能超过 60 字符",
      });
    } else if (outputs.has(output) && outputs.get(output) !== key) {
      issues.push({
        path: `${path}.output`,
        code: "DUPLICATE_OUTPUT",
        message: `输出列名「${output}」与字段 ${outputs.get(output)} 重复`,
      });
    } else {
      outputs.set(output, key);
    }
    const sources = field.sources ?? [];
    if (sources.length > 10) {
      issues.push({
        path: `${path}.sources`,
        code: "TOO_MANY",
        message: "每个字段最多 10 条来源",
      });
    }
    sources.forEach((source, index) =>
      validateSource(source, `${path}.sources[${index}]`, issues),
    );
    const transforms = field.transforms ?? [];
    if (transforms.length > 20) {
      issues.push({
        path: `${path}.transforms`,
        code: "TOO_MANY",
        message: "每条处理链最多 20 步",
      });
    }
    transforms.forEach((transform, index) => {
      const tpath = `${path}.transforms[${index}]`;
      if (!transform || typeof transform.op !== "string" || !transform.op) {
        issues.push({
          path: `${tpath}.op`,
          code: "INVALID_TRANSFORM",
          message: "处理算子不能为空",
        });
        return;
      }
      if (!TRANSFORM_OPS.has(transform.op)) {
        issues.push({
          path: `${tpath}.op`,
          code: "INVALID_TRANSFORM",
          message: `不支持的处理算子：${transform.op}`,
        });
        return;
      }
      validateTransformFields(transform, tpath, issues);
    });
  }
  const advance = document.advance ?? { type: "none" };
  if (!["none", "next_link", "page_param"].includes(advance.type)) {
    issues.push({
      path: "advance.type",
      code: "INVALID_VALUE",
      message: "不支持的翻页方式",
    });
  } else if (advance.type === "next_link") {
    if (advance.selector !== undefined) {
      validateSelectorShape(advance.selector, "advance.selector", issues, {
        allowXPath: true,
        relativeXPath: false,
      });
    }
    if (advance.rel !== undefined) {
      if (!/^[A-Za-z0-9_-]+$/.test(advance.rel.trim())) {
        issues.push({
          path: "advance.rel",
          code: "INVALID_VALUE",
          message: "rel 只允许字母、数字、下划线和连字符",
        });
      }
    }
    if (advance.selector === undefined && !advance.rel?.trim()) {
      // Drafts may stay unfinished; only a warning-style hint is shown in UI.
    }
  } else if (advance.type === "page_param") {
    const param = (advance.param ?? "page").trim();
    if (!param || param.length > 100 || /[\s&=#?]/.test(param)) {
      issues.push({
        path: "advance.param",
        code: "INVALID_VALUE",
        message: "参数名不能含空白或 &=#? 且最长 100 字符",
      });
    }
    if (
      typeof advance.start !== "number" ||
      !Number.isInteger(advance.start) ||
      advance.start < 0
    ) {
      issues.push({
        path: "advance.start",
        code: "INVALID_VALUE",
        message: "起始页必须是非负整数",
      });
    }
  }
  if (document.output?.format !== "csv" && document.output?.format !== "json") {
    issues.push({
      path: "output.format",
      code: "INVALID_VALUE",
      message: "输出格式只能是 csv 或 json",
    });
  }
  return issues;
}
