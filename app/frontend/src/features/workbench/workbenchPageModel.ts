import type { TableViewOption } from "../../components/ui/TableViewToggle";
import {
  createWorkbenchGroup,
  dissolveWorkbenchGroup,
  type WorkbenchNode,
  type WorkbenchRecentItem,
} from "../../lib/api";
import {
  formatClock,
  stopDetailCodeLabel,
  stopReasonLabel,
  taskRecoveryLabel,
  taskStatusLabel,
} from "../../lib/format";

export const ACTIVE_TASK_STATES = new Set([
  "QUEUED",
  "RUNNING",
  "PAUSING",
  "PAUSED",
  "CANCELLING",
]);

export type RecentView = "standard" | "fields";

export const RECENT_VIEW_KEY = "ecom.table.workbench-recent.view.v1";

export const RECENT_VIEW_OPTIONS: readonly TableViewOption<RecentView>[] = [
  { value: "standard", label: "标准", title: "标准视图：多行合并详情" },
  {
    value: "fields",
    label: "字段",
    title: "字段视图：单行、按字段拆列；左右滚动查看更多字段",
  },
];

export function readRecentView(): RecentView {
  try {
    const stored = localStorage.getItem(RECENT_VIEW_KEY);
    if (stored === "standard" || stored === "fields") return stored;
    // Preserve the old compact summary as the field view during migration.
    return localStorage.getItem("ecom.table.workbench-recent.density.v1") === "compact"
      ? "fields"
      : "standard";
  } catch {
    return "standard";
  }
}

export const TREE_PANE = { min: 240, max: 460, default: 320, step: 16 };

export const TOP_PANE = { min: 35, max: 75, default: 58, step: 4 };

export const LAYOUT_KEYS = {
  treeWidth: "ecom.workbench.tree-width.v1",
  topPanePercent: "ecom.workbench.top-pane.v1",
};

export type BusyKey = string;

export function clampNumber(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

export function readStoredNumber(
  key: string,
  fallback: number,
  min: number,
  max: number,
): number {
  if (typeof window === "undefined") return fallback;
  try {
    const raw = window.localStorage.getItem(key);
    if (!raw) return fallback;
    const value = Number(raw);
    return Number.isFinite(value) ? clampNumber(value, min, max) : fallback;
  } catch {
    return fallback;
  }
}

export function persistLayout(key: string, value: number): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(key, String(Math.round(value)));
  } catch {
    // Layout persistence is a convenience; private mode must not block resizing.
  }
}

export async function createPathGroups(
  segments: string[],
  baseParentId: string | null,
  createdIds: string[],
): Promise<string | null> {
  let parentId = baseParentId;
  for (const segment of segments) {
    const response = await createWorkbenchGroup({ name: segment, parent_id: parentId });
    parentId = response.node.node_id;
    createdIds.push(parentId);
  }
  return parentId;
}

export async function removeCreatedPathGroups(ids: string[]): Promise<void> {
  for (const nodeId of [...ids].reverse()) {
    try {
      await dissolveWorkbenchGroup(nodeId);
    } catch {
      // Best effort: a leftover empty group is visible and can be dissolved manually.
    }
  }
}

export function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

export function nodePaths(nodes: WorkbenchNode[]): Map<string, string> {
  const byId = new Map(nodes.map((node) => [node.node_id, node]));
  const paths = new Map<string, string>();
  function resolve(node: WorkbenchNode, seen: Set<string>): string {
    const cached = paths.get(node.node_id);
    if (cached) return cached;
    if (seen.has(node.node_id)) return node.name;
    seen.add(node.node_id);
    const parent = node.parent_id ? byId.get(node.parent_id) : null;
    const path = parent ? `${resolve(parent, seen)} / ${node.name}` : node.name;
    paths.set(node.node_id, path);
    return path;
  }
  for (const node of nodes) {
    if (node.node_type === "group") resolve(node, new Set());
  }
  return paths;
}

export interface WorkbenchProgressCounts {
  processed: number;
  total: number;
  percent: number;
  valid: number;
  failed: number;
  excluded: number;
}

export function progressForCounts(
  counts: Record<string, number | undefined> | null | undefined,
): WorkbenchProgressCounts {
  const value = counts || {};
  const processed = Number(value.processed_products || 0);
  const total = Number(value.product_candidates ?? 0);
  return {
    processed,
    total,
    percent:
      total > 0 ? Math.min(100, Math.max(0, Math.round((processed / total) * 100))) : 0,
    valid: Number(value.valid_products || 0),
    failed: Number(value.failed_products || 0),
    excluded: Number(value.excluded_products || 0),
  };
}

export function progressFor(item: WorkbenchRecentItem): {
  processed: number;
  total: number;
  percent: number;
} {
  const progress = progressForCounts(item.counts);
  return {
    processed: progress.processed,
    total: progress.total,
    percent: progress.percent,
  };
}

export function elapsedLabel(
  start: string | null | undefined,
  end?: string | null,
): string {
  if (!start) return "—";
  const startMs = Date.parse(start);
  const endMs = end ? Date.parse(end) : Date.now();
  if (!Number.isFinite(startMs) || !Number.isFinite(endMs)) return "—";
  const seconds = Math.max(0, Math.floor((endMs - startMs) / 1000));
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);
  const rest = seconds % 60;
  if (hours) {
    return `${hours}:${String(minutes).padStart(2, "0")}:${String(rest).padStart(2, "0")}`;
  }
  return `${minutes}:${String(rest).padStart(2, "0")}`;
}

export function definitionTag(item: WorkbenchRecentItem): string {
  if (!item.task_id) return "待启动";
  const sample = item.definition?.collection_mode === "sample";
  if (item.task_type === "manual") {
    return sample ? "通用采集 · 试采" : "通用采集 · 正式";
  }
  return sample ? "试采" : "产品 · 正式";
}

export function compactTime(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  const pad = (part: number) => String(part).padStart(2, "0");
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

export function isActiveState(state: string | null | undefined): boolean {
  return Boolean(state && ACTIVE_TASK_STATES.has(state));
}

export function recentStatusLabel(item: WorkbenchRecentItem): string {
  return item.can_continue ? "可续采" : taskStatusLabel(item.state, item.outcome);
}

export function recentStatusHint(item: WorkbenchRecentItem): string {
  if (!item.can_continue && !item.recovery_state && !item.cross_mode) return "";
  if (item.cross_mode && item.continue_hint) return item.continue_hint;
  const details: string[] = [];
  const recovery = taskRecoveryLabel(item.recovery_state);
  const reason = item.stop_detail_code
    ? stopDetailCodeLabel(item.stop_detail_code)
    : item.stop_reason
      ? stopReasonLabel(item.stop_reason)
      : "";
  if (recovery) details.push(recovery);
  if (reason) details.push(reason);
  if (item.stop_detail) details.push(item.stop_detail);
  const explanation = details.join(" · ");
  if (!item.can_continue) return explanation;
  const continuation = "可打开运行配置，保留已采数据继续采集。";
  if (!explanation) return continuation;
  const separator = /[。！？!?]$/.test(explanation) ? "" : "。";
  return `${explanation}${separator}${continuation}`;
}

export function proxyLabel(value: string | null | undefined): string {
  const text = String(value ?? "").trim();
  if (!text) return "直连";
  try {
    const parsed = new URL(text);
    const auth = parsed.username || parsed.password ? "***@" : "";
    return `${parsed.protocol}//${auth}${parsed.host}`;
  } catch {
    return text;
  }
}

export const LIVE_RUN_STATES = new Set(["QUEUED", "RUNNING", "PAUSING", "CANCELLING"]);

export function lastRequestLabel(item: WorkbenchRecentItem | null | undefined): string {
  const value = item?.requests?.last_request_at;
  return value ? formatClock(value, true) : "—";
}

export function recentRequestCount(
  item: WorkbenchRecentItem | null | undefined,
): number | null {
  const stats = item?.requests;
  return stats?.available ? Number(stats.total) : null;
}

export function recentRequestRate(
  item: WorkbenchRecentItem | null | undefined,
): number | null {
  if (!item || !LIVE_RUN_STATES.has(item.state)) return null;
  const rate = item.requests?.recent_per_minute;
  return rate == null ? null : Number(rate);
}

export function recentProxyLabel(item: WorkbenchRecentItem): string {
  if (!item.definition) return "—";
  return proxyLabel(item.definition.proxy);
}

export function dataValidityCopy(value: string | null | undefined): {
  label: string;
  tone: "success" | "warning" | "neutral";
} {
  if (value === "CURRENT") return { label: "当前数据", tone: "success" };
  if (value === "STALE_RULE") return { label: "旧规则数据", tone: "warning" };
  if (value === "PARTIAL") return { label: "部分数据", tone: "warning" };
  if (value === "EMPTY") return { label: "暂无数据", tone: "neutral" };
  return { label: "—", tone: "neutral" };
}
