import type {
  AnalysisPoint,
  AnalysisRequestCounts,
  TaskAnalysis,
} from "../../../lib/api";
import { formatTime } from "../../../lib/format";

export type AnalysisMode = "rate" | "cumulative";
export type ChartMode = "combined" | "split";
export type LineMode = "straight" | "smooth";
export type AxisMode = "zero" | "adaptive";
export type ItemSeriesKey = "processed" | "valid" | "failed";
export type RequestSeriesKey = "requests" | "retries" | "errors" | "rate_limited";

export interface SeriesVisibility {
  processed: boolean;
  valid: boolean;
  failed: boolean;
  requests: boolean;
  retries: boolean;
  errors: boolean;
  rate_limited: boolean;
}

export const DEFAULT_VISIBILITY: SeriesVisibility = {
  processed: true,
  valid: true,
  failed: true,
  requests: false,
  retries: false,
  errors: false,
  rate_limited: false,
};

export const ITEM_SERIES: {
  key: ItemSeriesKey;
  label: string;
  color: string;
  dashed?: boolean;
}[] = [
  { key: "processed", label: "处理", color: "var(--color-chart-processed)" },
  { key: "valid", label: "有效", color: "var(--color-chart-valid)" },
  { key: "failed", label: "失败", color: "var(--color-chart-failed)", dashed: true },
];

export const REQUEST_SERIES: {
  key: RequestSeriesKey;
  label: string;
  color: string;
  dashed?: boolean;
  dotted?: boolean;
}[] = [
  { key: "requests", label: "请求", color: "var(--color-chart-requests)" },
  {
    key: "retries",
    label: "重试",
    color: "var(--color-chart-retries)",
    dashed: true,
  },
  {
    key: "errors",
    label: "错误响应",
    color: "var(--color-chart-errors)",
    dotted: true,
  },
  {
    key: "rate_limited",
    label: "429",
    color: "var(--color-chart-rate-limited)",
    dashed: true,
  },
];

export function isActiveState(state: string): boolean {
  return ["RUNNING", "PAUSING", "PAUSED", "CANCELLING"].includes(state);
}

export function formatRate(value: number, digits = 1): string {
  if (!Number.isFinite(value)) return "—";
  return value.toLocaleString("zh-CN", {
    maximumFractionDigits: digits,
    minimumFractionDigits: 0,
  });
}

export function formatPercent(value: number): string {
  return `${(value * 100).toFixed(1)}%`;
}

export function formatRunDuration(seconds: number): string {
  const total = Math.max(0, Math.floor(Number(seconds || 0)));
  if (total < 60) return `${total} 秒`;
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const remaining = total % 60;
  if (hours > 0) return `${hours} 小时 ${minutes} 分`;
  return `${minutes} 分 ${String(remaining).padStart(2, "0")} 秒`;
}

export function formatPointValue(
  point: AnalysisPoint,
  key: ItemSeriesKey,
  mode: AnalysisMode,
): number {
  if (mode === "cumulative") {
    if (key === "processed") return point.cumulative_processed;
    if (key === "valid") return point.cumulative_valid;
    return point.cumulative_failed;
  }
  return point[key];
}

export function requestCounts(
  point: AnalysisPoint,
  key: RequestSeriesKey,
  mode: AnalysisMode,
): number {
  const counts: AnalysisRequestCounts | undefined =
    mode === "cumulative" ? point.cumulative_requests : point.requests;
  if (key === "requests") return counts?.total ?? 0;
  return counts?.[key] ?? 0;
}

export function itemTotal(analysis: TaskAnalysis, key: ItemSeriesKey): number {
  if (key === "processed") return analysis.summary.processed;
  if (key === "valid") return analysis.summary.valid;
  return analysis.summary.failed;
}

export function requestTotal(analysis: TaskAnalysis, key: RequestSeriesKey): number {
  if (key === "requests") return analysis.requests.total ?? 0;
  return analysis.requests[key] ?? 0;
}

export function requestReasonLabel(reason: string | null): string {
  switch (reason) {
    case "legacy":
      return "该运行来自旧版本，没有请求记录。";
    case "not_started":
      return "运行尚未开始，还没有请求记录。";
    case "empty":
      return "本次运行没有记录到请求尝试。";
    case "read_error":
      return "请求记录暂时无法读取。";
    default:
      return "没有请求记录。";
  }
}

export function pointLabel(point: AnalysisPoint): string {
  // 数据表用完整日期时间：跨天运行只写时分会在午夜回绕而无法定位行。
  return formatTime(point.start, true);
}

export function toLocalDateTimeInput(value: string | null | undefined): string {
  if (!value) return "";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "";
  const pad = (part: number) => String(part).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(
    date.getDate(),
  )}T${pad(date.getHours())}:${pad(date.getMinutes())}:${pad(date.getSeconds())}`;
}

export function localDateTimeToIso(value: string): string | null {
  if (!value) return null;
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return null;
  return date.toISOString();
}

export type AnySeriesKey = ItemSeriesKey | RequestSeriesKey;

/**
 * 合图轴归属（严格对应）：一条可见曲线对应一条纵轴，按产出在前、请求在后的固定
 * 顺序排列；关掉一条曲线即收起其轴，轴数始终等于可见系列数。
 */
export function axisSeriesOrder(visibility: SeriesVisibility): AnySeriesKey[] {
  return [...ITEM_SERIES, ...REQUEST_SERIES]
    .filter((s) => visibility[s.key])
    .map((s) => s.key);
}

export const MIN_WINDOW_SECONDS = 60;
export const MAX_WINDOW_SECONDS = 30 * 24 * 3600;
export const MIN_BUCKET_SECONDS = 60;
export const MAX_BUCKET_SECONDS = 3600;
export const MAX_ANALYSIS_POINTS = 720;

export type WindowUnit = "second" | "minute" | "hour" | "day";

export const DURATION_UNIT_SECONDS: Record<WindowUnit, number> = {
  second: 1,
  minute: 60,
  hour: 3600,
  day: 86400,
};

export const DURATION_UNIT_LABELS: Record<WindowUnit, string> = {
  second: "秒",
  minute: "分钟",
  hour: "小时",
  day: "天",
};

export const DURATION_UNITS: WindowUnit[] = ["second", "minute", "hour", "day"];

function trimDecimal(value: number): string {
  return Number(value.toFixed(2)).toString();
}

export function durationSeconds(amount: number, unit: WindowUnit): number {
  const safe = Number.isFinite(amount) ? amount : 1;
  const sec = Math.round(safe * DURATION_UNIT_SECONDS[unit]);
  // 上限与后端 window_seconds 的 30 天上限对齐，长运行可一次看完整个跨度。
  return Math.min(MAX_WINDOW_SECONDS, Math.max(MIN_WINDOW_SECONDS, sec));
}

export function durationValueLabel(seconds: number, unit: WindowUnit): string {
  const value = seconds / DURATION_UNIT_SECONDS[unit];
  if (!Number.isFinite(value) || value <= 0) return "";
  return Number.isInteger(value) ? String(value) : trimDecimal(value);
}

export function parseDurationInput(raw: string, unit: WindowUnit): number | null {
  const parsed = Number(String(raw).replace(",", ".").trim());
  if (!Number.isFinite(parsed) || parsed <= 0) return null;
  return Math.round(parsed * DURATION_UNIT_SECONDS[unit]);
}

export function naturalDurationUnit(
  seconds: number,
  units: readonly WindowUnit[] = DURATION_UNITS,
): WindowUnit {
  if (units.includes("day") && seconds >= 86400 && seconds % 86400 === 0) {
    return "day";
  }
  if (units.includes("hour") && seconds >= 3600 && seconds % 3600 === 0) {
    return "hour";
  }
  if (units.includes("minute") && seconds >= 60 && seconds % 60 === 0) {
    return "minute";
  }
  return units.includes("second") ? "second" : units[0];
}

export function formatWindowDuration(seconds: number): string {
  if (!Number.isFinite(seconds) || seconds <= 0) return "—";
  if (seconds >= 86400) {
    return `${trimDecimal(seconds / 86400)} 天`;
  }
  if (seconds >= 3600) {
    return `${trimDecimal(seconds / 3600)} 小时`;
  }
  if (seconds >= 60) {
    return `${trimDecimal(seconds / 60)} 分钟`;
  }
  return `${trimDecimal(seconds)} 秒`;
}

export function bucketLabel(seconds: number): string {
  return formatWindowDuration(seconds);
}

export function countBuckets(
  durationSecondsValue: number,
  bucketSeconds: number,
): number {
  if (!Number.isFinite(durationSecondsValue) || durationSecondsValue <= 0) return 0;
  if (!Number.isFinite(bucketSeconds) || bucketSeconds <= 0) return 0;
  return Math.max(1, Math.ceil(durationSecondsValue / bucketSeconds));
}

export type PresetGroup = "秒" | "分钟" | "小时" | "天";

export interface DurationPreset {
  sec: number;
  label: string;
  group: PresetGroup;
}

export const PRESET_GROUPS: readonly PresetGroup[] = ["秒", "分钟", "小时", "天"];

function presetGroupOf(sec: number): PresetGroup {
  if (sec < 60 || sec % 60 !== 0) return "秒";
  if (sec < 3600) return "分钟";
  if (sec < 86400) return "小时";
  return "天";
}

const RANGE_PRESET_SECONDS = [
  60, 90, 300, 900, 1800, 3600, 10800, 21600, 43200, 86400, 259200, 604800, 1209600,
  2592000,
] as const;

export const RANGE_PRESETS: readonly DurationPreset[] = RANGE_PRESET_SECONDS.map(
  (sec) => ({
    sec,
    label: sec === 90 ? "90 秒" : formatWindowDuration(sec),
    group: presetGroupOf(sec),
  }),
);

const BUCKET_PRESET_SECONDS = [60, 300, 900, 1800, 3600] as const;

export const BUCKET_PRESETS: readonly DurationPreset[] = BUCKET_PRESET_SECONDS.map(
  (sec) => ({
    sec,
    label: formatWindowDuration(sec),
    group: sec >= 3600 ? "小时" : "分钟",
  }),
);

export function formatShortDateTime(
  value: string | null | undefined,
  withSeconds = false,
): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  const pad = (part: number) => String(part).padStart(2, "0");
  const base = `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(
    date.getHours(),
  )}:${pad(date.getMinutes())}`;
  return withSeconds ? `${base}:${pad(date.getSeconds())}` : base;
}

export type ChartAnimationStyle = "drop" | "draw" | "fade";

export const CHART_ANIMATION_STYLES: readonly ChartAnimationStyle[] = [
  "drop",
  "draw",
  "fade",
];

export const ANIMATION_STYLE_LABELS: Record<ChartAnimationStyle, string> = {
  drop: "落线",
  draw: "绘制",
  fade: "淡入",
};

export const ANIMATION_STYLE_HINTS: Record<ChartAnimationStyle, string> = {
  drop: "落线：曲线从顶部落入；实时更新仍保留平滑过渡",
  draw: "绘制：从左向右展开；实时更新仍保留平滑过渡",
  fade: "淡入：整图渐显；实时更新仍保留平滑过渡",
};

export const LINE_WIDTH_MIN = 1;
export const LINE_WIDTH_MAX = 5;
export const LINE_WIDTH_STEP = 0.5;
export const WHEEL_STEP_MIN = 0.5;
export const WHEEL_STEP_MAX = 0.95;
export const WHEEL_STEP_STEP = 0.05;
export const WHEEL_STEP_DEFAULT = 0.8;

export function normalizeAnimationStyle(value: unknown): ChartAnimationStyle {
  return value === "draw" || value === "fade" || value === "drop" ? value : "drop";
}

export function normalizeLineWidth(value: unknown): number {
  const raw = typeof value === "number" && Number.isFinite(value) ? value : 2.5;
  const stepped = Math.round(raw / LINE_WIDTH_STEP) * LINE_WIDTH_STEP;
  return Math.min(LINE_WIDTH_MAX, Math.max(LINE_WIDTH_MIN, stepped));
}

export function normalizeWheelStep(value: unknown): number {
  const raw =
    typeof value === "number" && Number.isFinite(value) ? value : WHEEL_STEP_DEFAULT;
  const stepped = Math.round(raw / WHEEL_STEP_STEP) * WHEEL_STEP_STEP;
  const normalized = Math.round(stepped * 100) / 100;
  return Math.min(WHEEL_STEP_MAX, Math.max(WHEEL_STEP_MIN, normalized));
}

export function movingAverage(values: number[], window: number): number[] {
  const size = Math.max(1, Math.floor(window));
  if (size <= 1) return values;
  return values.map((_, index) => {
    const start = Math.max(0, index - size + 1);
    const slice = values.slice(start, index + 1);
    return slice.reduce((sum, value) => sum + value, 0) / slice.length;
  });
}
