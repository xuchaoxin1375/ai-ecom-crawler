import type {
  ManualDocument,
  ManualSelectorCheckResult,
  ManualTrial,
  ManualTrialIssue,
} from "../../lib/api";

export type UpdateDocument = (mutator: (draft: ManualDocument) => void) => void;

export type PickMode = "idle" | "row" | "field" | "advance";

export interface SelectorCheckState {
  signature: string;
  result?: ManualSelectorCheckResult;
  error?: string;
  errorIssues?: Array<{ code: string; message: string; path?: string }>;
  busy?: boolean;
}

export interface SourceCheckEntry extends SelectorCheckState {
  fieldKey: string;
  sourceIndex: number;
}

const ADVANCE_STOP_LABELS: Record<string, string> = {
  advance_none: "仅本页",
  no_next_link: "没有下一页链接",
  invalid_next_link: "下一页链接无效",
  url_loop: "URL 循环",
  no_new_rows: "连续无新增行",
  empty_page: "下一页为空",
  not_requested: "未要求验证翻页",
  page_limit: "达到样本页数上限",
  row_limit: "达到样本行数上限",
  time_limit: "达到样本时间上限",
  out_of_scope: "下一页超出任务范围",
  invalid_next_url: "下一页 URL 无效",
  blocked: "被挑战或拦截页阻止",
  too_large: "页面超过大小上限",
  unsupported_type: "响应类型不支持",
  fetch_failed: "下一页抓取失败",
};

export function advanceStopLabel(reason: string | null | undefined): string {
  if (!reason) return "未知原因";
  return ADVANCE_STOP_LABELS[reason] ?? reason;
}

export function trialIsStale(
  trial: ManualTrial | null,
  options: {
    revision: number;
    sampleId: string | null;
    sampleStale: boolean;
    dirty: boolean;
  },
): boolean {
  if (!trial) return false;
  if (trial.stale) return true;
  if (options.dirty) return true;
  if (trial.revision !== options.revision) return true;
  if (!options.sampleId || trial.sample_id !== options.sampleId) return true;
  if (options.sampleStale) return true;
  return false;
}

export function normalizeEntryUrl(value: string): string {
  const text = value.trim();
  if (!text) return "";
  try {
    const url = new URL(text);
    const path = url.pathname.replace(/\/+$/, "") || "/";
    return `${url.protocol}//${url.host.toLowerCase()}${path}${url.search}`;
  } catch {
    return text.replace(/\/+$/, "");
  }
}

export function trialBlockersWithEvidence(
  trial: ManualTrial | null,
  stale: boolean,
  dirty: boolean,
): ManualTrialIssue[] {
  if (!trial) return [];
  if (!stale) return trial.blockers;
  return [
    {
      path: "trial",
      code: "TRIAL_STALE",
      message: dirty
        ? "草稿有未保存修改，旧试跑证据需要重新试跑"
        : "试跑证据已过期，请重新试跑",
      severity: "blocker",
    },
  ];
}

export function issueHelp(code: string): string {
  const help: Record<string, string> = {
    NO_ROWS:
      "没有匹配到任何行。检查行选择器、样本页是否已渲染完整，必要时切换浏览器渲染重新抓取样本。",
    REQUIRED: "必需项为空；草稿保存允许未完成，但发布候选前必须补齐。",
    NO_MATCH: "选择器在当前行或页面内没有命中元素；可按 F12 思路检查 DOM，或重新点选。",
    ATTRIBUTE_MISSING: "命中的元素没有该属性；确认属性名（如 href、src、data-*）。",
    EMPTY_VALUE: "命中了元素但取到的值为空；检查是否取错节点或需要切到属性来源。",
    MULTI_MATCH: "一个来源命中多个元素，系统取文档顺序第一个；可缩小选择器以降低歧义。",
    TYPE_MISMATCH:
      "取到的值不符合字段类型；可在处理链里去掉货币符号、逗号或空格后再试跑。",
    TRANSFORM_REJECTED:
      "处理链拒绝或清空了该来源；检查 reject_if／max_length 等步骤，或补充下一条回退来源。",
    KEY_CONFLICT:
      "相同去重键出现不同输出值，所有行已保留；确认业务是否需要换去重键或清洗字段。",
    KEY_MISSING:
      "部分行的去重键字段缺失；缺失行不会参与按键合并，可补来源或调整去重键。",
    REQUIRED_FIELD_MISSING:
      "必填字段缺失；全部行缺失会阻断发布，部分行缺失会作为警告保留。",
    ADVANCE_NOT_VERIFIED:
      "翻页还没有验证；在左侧「翻页」卡点击「验证翻页」实际请求后续页。",
    ADVANCE_FAILED:
      "翻页试跑未能验证下一页；检查下一页选择器、页码参数或任务站点范围。",
    ADVANCE_SAMPLE_LIMIT:
      "翻页试跑达到样本上限（首页＋最多 2 页、100 行、30 秒）；属于警告，之后可能仍有更多页。",
    SINGLE_PAGE_RESULT: "首页没有找到下一页；确认是否单页列表，否则检查下一页选择器。",
    NEXT_LINK_INVALID: "下一页链接为空或不是 http(s) 地址；检查下一页选择器。",
    PAGE_EMPTY: "后续页没有匹配行；可能是自然结束，或翻页参数指向了空页。",
    TRIAL_REQUIRED: "发布候选需要当前保存修订的可用试跑证据；先保存并试跑。",
    TRIAL_STALE: "草稿或样本自试跑后已变化；重新保存并试跑后再发布。",
    ZERO_ROWS: "试跑没有产生任何行；先修正行选择器与字段来源。",
    PUBLISH_BLOCKED: "发布前检查未通过；按阻断项逐条修正后重新试跑。",
    INVALID_TRANSFORM: "处理步骤参数无效；按就地提示修正后再保存。",
    INVALID_SELECTOR: "选择器语法无效；修改后重新校验。",
    INVALID_VALUE: "字段值不符合规则；按提示修正。",
    DUPLICATE_OUTPUT: "输出列名重复；每个字段的输出列名必须唯一。",
  };
  return help[code] ?? "";
}

export function issuePathFieldKey(path: string | null | undefined): string | null {
  if (!path) return null;
  const match = /^fields\.([a-z][a-z0-9_]*)/.exec(path);
  return match?.[1] ?? null;
}

export function issueSourcePath(path: string | null | undefined): number | null {
  if (!path) return null;
  const match = /^fields\.[a-z][a-z0-9_]*\.sources\[(\d+)\]/.exec(path);
  if (!match) return null;
  const index = Number(match[1]);
  return Number.isInteger(index) ? index : null;
}

export function shortSelector(selector: unknown): string {
  if (typeof selector === "string") return selector;
  if (selector && typeof selector === "object" && "xpath" in selector) {
    return String((selector as { xpath?: unknown }).xpath ?? "");
  }
  return "";
}

export function parseApiIssues(details: Record<string, unknown>): ManualTrialIssue[] {
  const raw = details.issues;
  if (!Array.isArray(raw)) return [];
  return raw
    .filter((item): item is Record<string, unknown> =>
      Boolean(item && typeof item === "object"),
    )
    .map((item) => ({
      path: String(item.path ?? ""),
      code: String(item.code ?? "VALIDATION_ERROR"),
      message: String(item.message ?? "校验失败"),
      severity: item.severity === "warning" ? "warning" : "blocker",
      field: typeof item.field === "string" ? item.field : null,
      source_index: typeof item.source_index === "number" ? item.source_index : null,
      details: (item.details as Record<string, unknown> | undefined) ?? {},
    }));
}
