import type { Tone } from "../../lib/format";
import type { TaskUrlStatusItemMatch, TaskUrlStatusValue } from "../../lib/api";

const STATUS_LABELS: Record<TaskUrlStatusValue, string> = {
  collected: "已采集",
  failed: "采集失败",
  excluded: "已排除",
  pending: "处理中",
  done_without_row: "工作项完成，无 CSV 行",
  not_found: "本次运行未出现",
  unknown: "无法确认",
  unavailable: "数据不可用",
};

const STATUS_TONES: Record<TaskUrlStatusValue, Tone> = {
  collected: "success",
  failed: "danger",
  excluded: "warning",
  pending: "info",
  done_without_row: "warning",
  not_found: "neutral",
  unknown: "neutral",
  unavailable: "neutral",
};

const NOTE_LABELS: Record<string, string> = {
  results_cleared: "采集结果已清理，CSV 行不可用。",
  details_cleared: "过程数据已清理，失败和排除状态不可用。",
  row_pending: "工作项已完成，实时 CSV 行可能稍后写入。",
  url_normalized: "URL 已按协议、主机和 fragment 规则规范化。",
};

const FAILURE_CLASS_LABELS: Record<string, string> = {
  transient: "临时错误",
  permanent: "永久错误",
  blocked: "被拦截",
  unknown: "未知",
};

export function urlStatusLabel(status: TaskUrlStatusValue): string {
  return STATUS_LABELS[status] ?? status;
}

export function urlStatusTone(status: TaskUrlStatusValue): Tone {
  return STATUS_TONES[status] ?? "neutral";
}

export function urlStatusNoteLabel(note: string): string {
  return NOTE_LABELS[note] ?? note;
}

export function failureClassLabel(value: string | null | undefined): string {
  if (!value) return "—";
  return FAILURE_CLASS_LABELS[value] ?? value;
}

export function isCompleteHttpUrl(value: string): boolean {
  try {
    const parsed = new URL(value.trim());
    return (
      (parsed.protocol === "http:" || parsed.protocol === "https:") &&
      Boolean(parsed.hostname)
    );
  } catch {
    return false;
  }
}

export function itemReasonText(item: TaskUrlStatusItemMatch): string {
  const parts: string[] = [];
  if (item.reason) parts.push(item.reason);
  if (item.reasons.length) parts.push(item.reasons.join("、"));
  if (item.error) parts.push(item.error);
  return parts.join(" · ");
}

function csvSafe(value: string): string {
  if (value && ["=", "+", "-", "@"].includes(value[0])) {
    return `'${value}`;
  }
  return value;
}

function csvEscape(value: string): string {
  if (/[",\r\n]/.test(value)) {
    return `"${value.replaceAll('"', '""')}"`;
  }
  return value;
}

export function copyRowAsCsv(row: Record<string, unknown>, columns: string[]): string {
  return columns
    .map((column) => csvEscape(csvSafe(String(row[column] ?? ""))))
    .join(",");
}
