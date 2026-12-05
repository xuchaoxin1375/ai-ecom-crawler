import type {
  BuildConfig,
  BuildStatus,
  BuildSummary,
  QualityException,
  RuleValidation,
  SiteRuleCandidate,
  TaskItem,
  TaskSummary,
} from "../../lib/api";
import { descriptionStatusLabel, formatAmount } from "../../lib/format";

const BUILD_ACTIVE_STATES = new Set([
  "QUEUED",
  "CREATED",
  "RUNNING",
  "PAUSING",
  "PAUSED",
  "CANCELLING",
  "VALIDATING",
]);

const TASK_ACTIVE_STATES = new Set([
  "DRAFT",
  "QUEUED",
  "RUNNING",
  "PAUSING",
  "PAUSED",
  "CANCELLING",
]);

type BuildLike = BuildStatus | BuildSummary;

export function buildIsActive(build: BuildLike | null | undefined): boolean {
  return Boolean(build && BUILD_ACTIVE_STATES.has(build.state));
}

export function taskIsActive(task: TaskSummary | null | undefined): boolean {
  return Boolean(task && TASK_ACTIVE_STATES.has(task.state));
}

export interface BuildConfigState {
  loading?: boolean;
  error?: boolean;
}

export function buildServiceBlockReason(
  config: BuildConfig | null,
  state: BuildConfigState = {},
): string | null {
  if (state.loading) return "正在读取构建服务配置…";
  if (state.error) {
    return "无法读取构建服务配置，暂时不能启动或修复构建；请重试。";
  }
  if (config && config.available === false) {
    if (config.unavailable_reason === "read_only") {
      return "只读预览已关闭构建入口，启动构建和修复规则不可用。";
    }
    if (config.unavailable_reason === "disabled") {
      return "构建 Agent 已在服务端关闭，启动构建和修复规则不可用。";
    }
    return "服务端未配置构建 Agent，启动构建和修复规则不可用。";
  }
  return null;
}

export function hasPendingBuildApprovals(
  build: BuildStatus | null | undefined,
): boolean {
  if (!build) return false;
  return (
    (build.pending_dependencies?.length ?? 0) > 0 ||
    (build.pending_permissions?.length ?? 0) > 0
  );
}

export function validationActivationBlockedReason(
  validation: RuleValidation | null | undefined,
): string | null {
  if (!validation) return "缺少验证记录，不能激活";
  if (validation.status === "INCOMPLETE") return "验证证据不完整，不能激活";
  if (validation.status !== "PASSED") return "验证未通过，不能激活";
  if (!validation.candidate_smoke?.executed) {
    return "旧验证缺少候选冒烟／同页回归记录，不能激活";
  }
  const regression = validation.regression;
  if (regression.required) {
    if (!regression.executed) return "缺少新旧规则同页回归，不能激活";
    const expected =
      regression.required_checked ??
      Math.min(3, validation.candidate_smoke.product_samples?.length ?? 0);
    if (expected > 0 && regression.checked < expected) {
      return "同页回归覆盖不足，不能激活";
    }
    if (regression.regressions.length) {
      return "新旧规则回归发现字段退化，不能激活";
    }
  }
  return null;
}

export function candidateActivationBlockedReason(
  candidate: SiteRuleCandidate,
): string | null {
  return validationActivationBlockedReason(candidate.validation);
}

export function productPreview(item: TaskItem): Record<string, unknown> {
  const value = item.result.product_preview;
  return value && typeof value === "object" ? (value as Record<string, unknown>) : {};
}

/**
 * Render HTML-shaped descriptions as plain text for previews. Kept in one
 * place so the product dialog and CSV preview do not drift in how they strip
 * tags or normalize entities.
 */
export function htmlToText(value: unknown): string {
  return String(value ?? "")
    .replace(/<br\s*\/?>/gi, "\n")
    .replace(/<\/(p|div|li|h[1-6])>/gi, "\n")
    .replace(/<[^>]+>/g, " ")
    .replace(/&nbsp;/g, " ")
    .replace(/&amp;/g, "&")
    .replace(/&lt;/g, "<")
    .replace(/&gt;/g, ">")
    .replace(/&quot;/g, '"')
    .replace(/&#39;/g, "'")
    .replace(/[ \t]+/g, " ")
    .replace(/\n{3,}/g, "\n\n")
    .trim();
}

export function previewImage(item: TaskItem): string {
  return String(productPreview(item).primary_image_url || "");
}

export function previewName(item: TaskItem): string {
  return String(productPreview(item).name || item.url);
}

export function previewPrice(item: TaskItem): string {
  const product = productPreview(item);
  if (product.price_amount == null) return "价格未提供";
  const amount = formatAmount(product.price_amount);
  return `${amount} ${product.price_currency || ""}`.trim();
}

export function previewMeta(item: TaskItem): string {
  const product = productPreview(item);
  return [product.brand, product.category].filter(Boolean).map(String).join(" · ");
}

export function previewBrand(item: TaskItem): string {
  const value = productPreview(item).brand;
  return value ? String(value) : "";
}

export function previewCategory(item: TaskItem): string {
  const value = productPreview(item).category;
  return value ? String(value) : "";
}

export function previewDescription(item: TaskItem): string {
  const product = productPreview(item);
  return htmlToText(product.description_text || product.description_html || "");
}

export function previewAttributes(item: TaskItem): string {
  const value = productPreview(item).attributes;
  return value ? String(value) : "";
}

export function previewDescriptionStatus(item: TaskItem): string {
  const value = productPreview(item).description_status;
  return value ? descriptionStatusLabel(String(value)) : "";
}

export function previewDescriptionStatusRaw(item: TaskItem): string {
  const value = productPreview(item).description_status;
  return value ? String(value) : "";
}

export function productSummary(item: TaskItem): string {
  const product = productPreview(item);
  const bits: string[] = [];
  if (product.name) bits.push(String(product.name));
  if (product.price_amount != null) {
    bits.push(
      `${formatAmount(product.price_amount)} ${product.price_currency || ""}`.trim(),
    );
  }
  if (product.brand) bits.push(String(product.brand));
  if (product.category) bits.push(String(product.category));
  return bits.join(" · ");
}

export function qualityValue(value: unknown): string {
  if (Array.isArray(value)) return value.length ? value.join("、") : "无";
  if (value && typeof value === "object") {
    return Object.keys(value).length ? JSON.stringify(value) : "无";
  }
  if (value === null || value === undefined || value === "") return "—";
  return String(value);
}

export function missingReasonsText(value: unknown): string {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return qualityValue(value);
  }
  const entries = Object.entries(value as Record<string, unknown>).filter(
    ([, reason]) => reason,
  );
  return entries.length
    ? entries.map(([field, reason]) => `${field}：${String(reason)}`).join("；")
    : "无";
}

const QUALITY_FIELD_LABELS: Record<string, string> = {
  brand: "品牌",
  category: "分类",
  categories: "分类",
  availability: "库存状态",
  options: "选项",
  sales_unit: "销售单位",
};

const FIELD_ISSUE_LABELS: Record<string, string> = {
  looks_like_availability_text: "疑似库存、配送或时效文案",
};

export function fieldIssuesText(value: unknown): string {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return qualityValue(value);
  }
  const entries = Object.entries(value as Record<string, unknown>).filter(
    ([, issue]) => issue,
  );
  return entries.length
    ? entries
        .map(
          ([field, issue]) =>
            `${QUALITY_FIELD_LABELS[field] ?? field}：${
              FIELD_ISSUE_LABELS[String(issue)] ?? String(issue)
            }`,
        )
        .join("；")
    : "无";
}

export function qualityRows(exception: QualityException): Array<[string, string]> {
  const labels: Record<string, string> = {
    source_url: "来源",
    description_status: "描述状态",
    partial_reason: "不完整原因",
    missing_reasons: "缺失字段",
    field_issues: "字段问题",
  };
  return Object.entries(exception).map(([key, value]) => {
    let shown: string;
    if (key === "description_status") {
      shown = descriptionStatusLabel(String(value)) || "—";
    } else if (key === "missing_reasons") {
      shown = missingReasonsText(value);
    } else if (key === "field_issues") {
      shown = fieldIssuesText(value);
    } else {
      shown = qualityValue(value);
    }
    return [labels[key] || key, shown];
  });
}
