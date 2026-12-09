import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  Fragment,
  type CSSProperties,
  type DragEvent as ReactDragEvent,
  type KeyboardEvent as ReactKeyboardEvent,
  type MouseEvent as ReactMouseEvent,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
  type RefObject,
  type UIEvent as ReactUIEvent,
  type WheelEvent as ReactWheelEvent,
} from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { defaultRangeExtractor, useVirtualizer } from "@tanstack/react-virtual";
import {
  Activity,
  ChevronDown,
  ChevronRight,
  ChevronsDownUp,
  ChevronsUpDown,
  CircleAlert,
  ClipboardList,
  Clock3,
  Copy,
  Database,
  Download,
  ExternalLink,
  FileText,
  Folder,
  FolderInput,
  FolderPlus,
  FolderTree,
  Gauge,
  GitBranchPlus,
  Globe2,
  ListChecks,
  ListPlus,
  Maximize2,
  MoreHorizontal,
  Network,
  PackageCheck,
  PanelBottomClose,
  PanelBottomOpen,
  Pause,
  Pencil,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  Rows2,
  Rows3,
  ScrollText,
  ShieldCheck,
  SlidersHorizontal,
  Table2,
  TestTube2,
  Trash2,
  X,
} from "lucide-react";
import {
  attachUnassignedWorkbenchRuns,
  attachWorkbenchRun,
  cancelTask,
  createWorkbenchGroup,
  createWorkbenchTask,
  dismissWorkbenchRecent,
  dismissWorkbenchRecentBulk,
  dissolveWorkbenchGroup,
  getSystemInfo,
  getWorkbenchRecent,
  getWorkbenchProgress,
  getWorkbenchStartPreview,
  getWorkbenchTree,
  moveWorkbenchNode,
  pauseTask,
  renameWorkbenchNode,
  restoreWorkbenchRecent,
  resumeTask,
  startWorkbenchTask,
  taskExportUrl,
  workbenchTaskExportUrl,
  updateWorkbenchTask,
  type TaskItem,
  type WorkbenchAttachUnassignedResult,
  type WorkbenchNode,
  type WorkbenchRecentItem,
  type WorkbenchRunBrief,
  type WorkbenchRunConfigResult,
  type WorkbenchStartPreview,
  type WorkbenchStartResponse,
  type WorkbenchTaskCreateRequest,
  type WorkbenchTaskUpdateRequest,
} from "../../lib/api";
import {
  formatClock,
  formatNumber,
  formatTime,
  stopDetailCodeLabel,
  stopReasonLabel,
  taskRecoveryLabel,
  taskStatusLabel,
  taskStatusTone,
} from "../../lib/format";
import { cn } from "../../lib/cn";
import { taskResultsUnavailable } from "../tasks/taskResults";
import { formatRate } from "../tasks/analysis/analysis";
import { useManualRefresh } from "../../lib/liveRefresh";
import { useMediaQuery } from "../../lib/useMediaQuery";
import { previewAttributes, previewName } from "../sites/site";
import { DescriptionModeToggle } from "../sites/DescriptionModeToggle";
import {
  useDescriptionMode,
  WORKBENCH_DESCRIPTION_MODE_KEY,
} from "../sites/descriptionMode";
import { AttributePreviewDialog } from "../sites/AttributePreviewDialog";
import { ProductPreviewDialog } from "../sites/ProductPreviewDialog";
import { PreviewSettingsButton } from "../sites/PreviewSettingsButton";
import { usePreviewDisplaySettings } from "../../lib/previewSettings";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { DataTable, type DataTableColumn } from "../../components/ui/DataTable";
import { FullscreenTableDialog } from "../../components/ui/FullscreenTableDialog";
import { InfoHint } from "../../components/ui/InfoHint";
import { SearchInput } from "../../components/ui/SearchInput";
import { EmptyState } from "../../components/ui/EmptyState";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { RowActionsMenu, type RowActionItem } from "../../components/ui/DropdownMenu";
import { TableDisplayOptions } from "../../components/ui/TableDisplayOptions";
import {
  TableViewToggle,
  type TableViewOption,
} from "../../components/ui/TableViewToggle";
import { useTablePreferences } from "../../components/ui/tablePreferences";
import { RealtimeProductTable } from "./RealtimeProductTable";
import { useWorkbenchState, WORKBENCH_STATE_KEY } from "./useWorkbenchState";
import {
  mergeWorkbenchProgress,
  mergeWorkbenchRecent,
  mergeWorkbenchTree,
} from "./workbenchLive";
import { Toast, useToast } from "../../components/ui/Toast";
import { WorkbenchContextMenu } from "./WorkbenchContextMenu";
import type { WorkbenchMenuItem } from "./WorkbenchContextMenu";
import {
  WorkbenchCleanupDialog,
  type WorkbenchCleanupOutcome,
  type WorkbenchCleanupTarget,
} from "./WorkbenchCleanupDialog";
import { WorkbenchAttachDialog } from "./WorkbenchAttachDialog";
import {
  WorkbenchCloneDialog,
  type WorkbenchCloneTarget,
} from "./WorkbenchCloneDialog";
import {
  WorkbenchBulkImportDialog,
  type WorkbenchBulkImportRequest,
  type WorkbenchBulkImportResult,
} from "./WorkbenchBulkImportDialog";
import { WorkbenchGroupDialog } from "./WorkbenchGroupDialog";
import { WorkbenchLogView } from "./WorkbenchLogView";
import { useRealtimeProductList } from "./useRealtimeProductList";
import { WorkbenchRunConfigPanel } from "./WorkbenchRunConfigPanel";
import { WorkbenchTaskDialog } from "./WorkbenchTaskDialog";
import { WorkbenchRuleDrawer } from "./WorkbenchRuleDrawer";
import {
  WorkbenchBulkStartDialog,
  WorkbenchStartDialog,
} from "./WorkbenchStartDialogs";
import { WorkbenchTreeToggle } from "./WorkbenchTreeToggle";
import { useWorkbenchTreeCollapsed } from "./workbenchTreeState";
import { planWorkbenchPath, readNestedPathEnabled } from "./workbenchTreePath";
import { taskUrlLockReason } from "./workbenchTaskEdit";
import {
  TREE_TONE_BG,
  TREE_TONE_TEXT,
  workbenchTreeActions,
  workbenchTreeSummary,
  type WorkbenchTreeSummary,
} from "./workbenchTreeStatus";
import {
  readTreeDensity,
  writeTreeDensity,
  type TreeDensity,
} from "./workbenchTreeView";
import {
  WorkbenchConfirmDialog,
  WorkbenchDefaultAttachDialog,
  WorkbenchMoveDialog,
  WorkbenchRenameDialog,
} from "./WorkbenchNodeDialogs";

const ACTIVE_TASK_STATES = new Set([
  "QUEUED",
  "RUNNING",
  "PAUSING",
  "PAUSED",
  "CANCELLING",
]);

type RecentView = "standard" | "fields";

const RECENT_VIEW_KEY = "ecom.table.workbench-recent.view.v1";
const RECENT_VIEW_OPTIONS: readonly TableViewOption<RecentView>[] = [
  { value: "standard", label: "标准", title: "标准视图：多行合并详情" },
  {
    value: "fields",
    label: "字段",
    title: "字段视图：单行、按字段拆列；左右滚动查看更多字段",
  },
];

function readRecentView(): RecentView {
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

const TREE_PANE = { min: 240, max: 460, default: 320, step: 16 };
const TOP_PANE = { min: 35, max: 75, default: 58, step: 4 };
const LAYOUT_KEYS = {
  treeWidth: "ecom.workbench.tree-width.v1",
  topPanePercent: "ecom.workbench.top-pane.v1",
};

const TREE_DENSITY_OPTIONS: readonly TableViewOption<TreeDensity>[] = [
  {
    value: "standard",
    label: "标准视图",
    title: "标准视图：两行，显示域名、异常、进度与数据量",
    icon: <Rows3 size={13} aria-hidden="true" />,
  },
  {
    value: "compact",
    label: "紧凑视图",
    title: "紧凑视图：单行，适合任务较多时快速扫描",
    icon: <Rows2 size={13} aria-hidden="true" />,
  },
];

type BusyKey = string;

function clampNumber(value: number, min: number, max: number): number {
  return Math.min(max, Math.max(min, value));
}

function readStoredNumber(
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

function persistLayout(key: string, value: number): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(key, String(Math.round(value)));
  } catch {
    // Layout persistence is a convenience; private mode must not block resizing.
  }
}

async function createPathGroups(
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

async function removeCreatedPathGroups(ids: string[]): Promise<void> {
  for (const nodeId of [...ids].reverse()) {
    try {
      await dissolveWorkbenchGroup(nodeId);
    } catch {
      // Best effort: a leftover empty group is visible and can be dissolved manually.
    }
  }
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

function nodePaths(nodes: WorkbenchNode[]): Map<string, string> {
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

function progressFor(item: WorkbenchRecentItem): {
  processed: number;
  total: number;
  percent: number;
} {
  const counts = item.counts || {};
  const processed = Number(counts.processed_products || 0);
  const total = Number(counts.product_candidates || counts.discovered_urls || 0);
  return {
    processed,
    total,
    percent: total > 0 ? Math.min(100, Math.round((processed / total) * 100)) : 0,
  };
}

function elapsedLabel(start: string | null | undefined, end?: string | null): string {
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

function definitionTag(item: WorkbenchRecentItem): string {
  if (!item.task_id) return "待启动";
  return item.definition?.collection_mode === "sample" ? "试采" : "产品 · 正式";
}

function compactTime(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return "—";
  const pad = (part: number) => String(part).padStart(2, "0");
  return `${pad(date.getMonth() + 1)}-${pad(date.getDate())} ${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

function isActiveState(state: string | null | undefined): boolean {
  return Boolean(state && ACTIVE_TASK_STATES.has(state));
}
function recentStatusLabel(item: WorkbenchRecentItem): string {
  return item.can_continue ? "可续采" : taskStatusLabel(item.state, item.outcome);
}

function recentStatusHint(item: WorkbenchRecentItem): string {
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

function proxyLabel(value: string | null | undefined): string {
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

const LIVE_RUN_STATES = new Set(["QUEUED", "RUNNING", "PAUSING", "CANCELLING"]);

function lastRequestLabel(item: WorkbenchRecentItem | null | undefined): string {
  const value = item?.requests?.last_request_at;
  return value ? formatClock(value, true) : "—";
}

function recentRequestCount(
  item: WorkbenchRecentItem | null | undefined,
): number | null {
  const stats = item?.requests;
  return stats?.available ? Number(stats.total) : null;
}

function recentRequestRate(
  item: WorkbenchRecentItem | null | undefined,
): number | null {
  if (!item || !LIVE_RUN_STATES.has(item.state)) return null;
  const rate = item.requests?.recent_per_minute;
  return rate == null ? null : Number(rate);
}

function recentProxyLabel(item: WorkbenchRecentItem): string {
  if (!item.definition) return "—";
  return proxyLabel(item.definition.proxy);
}

function dataValidityCopy(value: string | null | undefined): {
  label: string;
  tone: "success" | "warning" | "neutral";
} {
  if (value === "CURRENT") return { label: "当前数据", tone: "success" };
  if (value === "STALE_RULE") return { label: "旧规则数据", tone: "warning" };
  if (value === "PARTIAL") return { label: "部分数据", tone: "warning" };
  if (value === "EMPTY") return { label: "暂无数据", tone: "neutral" };
  return { label: "—", tone: "neutral" };
}

function SummaryGroup({
  icon,
  title,
  children,
  className,
}: {
  icon: ReactNode;
  title: string;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section
      className={cn(
        "min-w-0 overflow-hidden rounded-panel border border-line bg-surface",
        className,
      )}
    >
      <h3 className="flex items-center gap-1.5 border-b border-line bg-surface-muted px-3 py-1.5 text-[11px] font-semibold text-ink-2">
        <span className="text-accent" aria-hidden="true">
          {icon}
        </span>
        {title}
      </h3>
      {children}
    </section>
  );
}

function SummaryFact({
  label,
  value,
  icon,
  title,
  className,
}: {
  label: string;
  value: ReactNode;
  icon?: ReactNode;
  title?: string;
  className?: string;
}) {
  return (
    <div className={cn("min-w-0", className)}>
      <dt className="flex items-center gap-1 text-[10.5px] text-ink-3">
        {icon ? (
          <span className="shrink-0" aria-hidden="true">
            {icon}
          </span>
        ) : null}
        <span className="truncate">{label}</span>
      </dt>
      <dd
        className="mt-0.5 truncate text-[11.5px] text-ink-2"
        title={title ?? (typeof value === "string" ? value : undefined)}
      >
        {value}
      </dd>
    </div>
  );
}

function SummaryMetric({
  label,
  value,
  unit,
  tone = "neutral",
  icon,
}: {
  label: string;
  value: string;
  unit?: string;
  tone?: "success" | "warning" | "danger" | "info" | "neutral";
  icon?: ReactNode;
}) {
  const toneClass = {
    success: "border-success/20 bg-success-soft text-success",
    warning: "border-warning/25 bg-warning-soft text-warning",
    danger: "border-danger/20 bg-danger-soft text-danger",
    info: "border-info/20 bg-info-soft text-info",
    neutral: "border-line bg-surface-muted text-ink-2",
  }[tone];
  return (
    <div className={cn("min-w-0 rounded-control border px-2.5 py-1.5", toneClass)}>
      <div className="flex items-center gap-1 text-[10px] font-medium opacity-80">
        {icon ? (
          <span className="shrink-0" aria-hidden="true">
            {icon}
          </span>
        ) : null}
        <span className="truncate">{label}</span>
      </div>
      <div className="mt-0.5 flex items-baseline gap-1">
        <span className="text-base leading-5 font-semibold tabular">{value}</span>
        {unit ? (
          <span className="truncate text-[10px] font-normal opacity-75">{unit}</span>
        ) : null}
      </div>
    </div>
  );
}

function VirtualWorkbenchTree({
  rows,
  scrollRef,
  enabled,
  compact,
  draggedNodeId,
  renderRow,
}: {
  rows: Array<{ node: WorkbenchNode; depth: number }>;
  scrollRef: RefObject<HTMLDivElement | null>;
  enabled: boolean;
  compact: boolean;
  draggedNodeId: string | null;
  renderRow: (
    node: WorkbenchNode,
    depth: number,
    onNavigate: (event: ReactKeyboardEvent<HTMLButtonElement>) => void,
  ) => ReactNode;
}) {
  const [focusedNodeId, setFocusedNodeId] = useState<string | null>(null);
  const [focusTarget, setFocusTarget] = useState<string | null>(null);
  const rowIndices = useMemo(
    () => new Map(rows.map(({ node }, index) => [node.node_id, index])),
    [rows],
  );
  const rowKey = useCallback((index: number) => rows[index].node.node_id, [rows]);
  // TanStack Virtual owns the scroll subscription for this subtree.
  // eslint-disable-next-line react-hooks/incompatible-library
  const virtualizer = useVirtualizer({
    count: rows.length,
    enabled,
    getScrollElement: () => scrollRef.current,
    getItemKey: rowKey,
    estimateSize: (index) =>
      rows[index].node.node_type === "group" ? (compact ? 25 : 29) : compact ? 27 : 47,
    overscan: 8,
    rangeExtractor: (range) => {
      const indices = new Set(defaultRangeExtractor(range));
      for (const id of [draggedNodeId, focusedNodeId, focusTarget]) {
        const index = id === null ? undefined : rowIndices.get(id);
        if (index !== undefined) indices.add(index);
      }
      return [...indices].sort((left, right) => left - right);
    },
  });
  useEffect(() => {
    if (!focusTarget) return;
    const row = scrollRef.current?.querySelector(
      `[data-tree-node-id="${CSS.escape(focusTarget)}"] [data-tree-select]`,
    );
    if (row instanceof HTMLElement) row.focus();
    setFocusTarget(null);
  }, [focusTarget, scrollRef]);

  function navigate(event: ReactKeyboardEvent, index: number) {
    const destinations: Record<string, number | undefined> = {
      ArrowUp: index - 1,
      ArrowDown: index + 1,
      Home: 0,
      End: rows.length - 1,
    };
    const destination = destinations[event.key];
    if (destination === undefined) return;
    event.preventDefault();
    const target = rows[destination];
    if (target) setFocusTarget(target.node.node_id);
  }

  return (
    <div className="relative" style={{ height: virtualizer.getTotalSize() }}>
      {virtualizer.getVirtualItems().map(({ index, key, start }) => {
        const { node, depth } = rows[index];
        return (
          <div
            key={key}
            data-index={index}
            ref={virtualizer.measureElement}
            className="absolute left-0 top-0 w-full"
            style={{ transform: `translateY(${start}px)` }}
            onFocusCapture={() => setFocusedNodeId(node.node_id)}
            onBlurCapture={(event) => {
              if (!event.currentTarget.contains(event.relatedTarget))
                setFocusedNodeId(null);
            }}
          >
            {renderRow(node, depth, (event) => navigate(event, index))}
          </div>
        );
      })}
    </div>
  );
}

export function WorkbenchPage() {
  const queryClient = useQueryClient();
  const navigate = useNavigate();
  const [searchParams, setSearchParams] = useSearchParams();
  const continueTaskId = searchParams.get("continue");
  const requestedTaskId = searchParams.get("task");
  const requestedNodeId = searchParams.get("node");
  const requestedCreate = searchParams.get("new");
  const openRuleParameter = searchParams.get("rule") === "1";
  const { toast, showToast, dismissToast } = useToast();
  const [collapsed, setCollapsed] = useState<Set<string>>(new Set());
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [ruleDrawerNode, setRuleDrawerNode] = useState<WorkbenchNode | null>(null);
  const [selectedTaskId, setSelectedTaskId] = useState<string | null>(
    continueTaskId ?? requestedTaskId,
  );
  const [groupDialogOpen, setGroupDialogOpen] = useState(false);
  const [taskDialogOpen, setTaskDialogOpen] = useState(false);
  const [bulkImportDialogOpen, setBulkImportDialogOpen] = useState(false);
  const [bulkImportResult, setBulkImportResult] =
    useState<WorkbenchBulkImportResult | null>(null);
  const [dialogParentId, setDialogParentId] = useState<string | null>(null);
  const [dialogError, setDialogError] = useState("");
  const [formBusy, setFormBusy] = useState<
    "group" | "task" | "bulk-import" | "edit-task" | "attach" | ""
  >("");
  const [actionBusy, setActionBusy] = useState<BusyKey>("");
  const [startTarget, setStartTarget] = useState<WorkbenchNode | null>(null);
  const [bulkStartPreviews, setBulkStartPreviews] = useState<
    WorkbenchStartPreview[] | null
  >(null);
  const [bulkStartBusy, setBulkStartBusy] = useState(false);
  const [bulkStartError, setBulkStartError] = useState("");
  const [scope, setScope] = useState<"recent" | "running" | "removed">("recent");
  const [queryDraft, setQueryDraft] = useState("");
  const [queryValue, setQueryValue] = useState("");
  const [treeSearch, setTreeSearch] = useState("");
  const [selectedTaskIds, setSelectedTaskIds] = useState<Set<string>>(new Set());
  const [treeSelectionMode, setTreeSelectionMode] = useState(false);
  const [selectedNodeIds, setSelectedNodeIds] = useState<Set<string>>(new Set());
  const [recentWidthsCustomized, setRecentWidthsCustomized] = useState(false);
  const resetRecentWidthsRef = useRef<(() => void) | null>(null);
  const [treeWidth, setTreeWidth] = useState(() =>
    readStoredNumber(
      LAYOUT_KEYS.treeWidth,
      TREE_PANE.default,
      TREE_PANE.min,
      TREE_PANE.max,
    ),
  );
  const [treeDensity, setTreeDensity] = useState<TreeDensity>(readTreeDensity);

  function changeTreeDensity(next: TreeDensity) {
    setTreeDensity(next);
    writeTreeDensity(next);
  }
  const treeCollapsed = useWorkbenchTreeCollapsed();
  const treePanelHidden = useMediaQuery("(min-width: 1280px)") && treeCollapsed;
  const [topPanePercent, setTopPanePercent] = useState(() =>
    readStoredNumber(
      LAYOUT_KEYS.topPanePercent,
      TOP_PANE.default,
      TOP_PANE.min,
      TOP_PANE.max,
    ),
  );
  const [bottomCollapsed, setBottomCollapsed] = useState(false);
  const [bottomTab, setBottomTab] = useState<
    "logs" | "data" | "detail" | "config" | "files"
  >(continueTaskId ? "config" : "logs");
  const [previewItem, setPreviewItem] = useState<TaskItem | null>(null);
  const [previewOpen, setPreviewOpen] = useState(false);
  const [previewTab, setPreviewTab] = useState<"image" | "description">("image");
  const [attributeItem, setAttributeItem] = useState<TaskItem | null>(null);
  const attributeTriggerRef = useRef<HTMLButtonElement | null>(null);
  const [descriptionMode, setDescriptionMode] = useDescriptionMode(
    WORKBENCH_DESCRIPTION_MODE_KEY,
  );
  const {
    thumbnailsEnabled: previewThumbnailsEnabled,
    realtimeLimit,
    realtimeBatchSize,
    ready: previewSettingsReady,
  } = usePreviewDisplaySettings();
  const showImageLink = previewSettingsReady && !previewThumbnailsEnabled;
  const [treeMenu, setTreeMenu] = useState<{
    x: number;
    y: number;
    kind: "create" | "row";
    node: WorkbenchNode | null;
  } | null>(null);
  const [recentMenu, setRecentMenu] = useState<{
    x: number;
    y: number;
    item: WorkbenchRecentItem;
  } | null>(null);
  const [renameNode, setRenameNode] = useState<WorkbenchNode | null>(null);
  const [moveNode, setMoveNode] = useState<WorkbenchNode | null>(null);
  const [dissolveNode, setDissolveNode] = useState<WorkbenchNode | null>(null);
  const [cleanupTarget, setCleanupTarget] = useState<WorkbenchCleanupTarget | null>(
    null,
  );
  const [cloneTarget, setCloneTarget] = useState<WorkbenchCloneTarget | null>(null);
  const [editNode, setEditNode] = useState<WorkbenchNode | null>(null);
  const [attachRun, setAttachRun] = useState<WorkbenchRecentItem | null>(null);
  const [defaultDialogOpen, setDefaultDialogOpen] = useState(false);
  const [defaultBusy, setDefaultBusy] = useState(false);
  const [defaultError, setDefaultError] = useState("");
  const [defaultResult, setDefaultResult] =
    useState<WorkbenchAttachUnassignedResult | null>(null);
  const [nodeDialogError, setNodeDialogError] = useState("");
  const [nodeActionBusy, setNodeActionBusy] = useState(false);
  const [draggedNodeId, setDraggedNodeId] = useState<string | null>(null);
  const [dropTarget, setDropTarget] = useState<
    { nodeId: string; position: "before" | "after" | "inside" } | "root" | null
  >(null);
  const paneRef = useRef<HTMLDivElement>(null);
  const treeScrollRef = useRef<HTMLDivElement>(null);
  const dataScrollRef = useRef<HTMLDivElement>(null);
  const leftLiveTopRef = useRef(false);
  const [dataFullscreenOpen, setDataFullscreenOpen] = useState(false);

  const treeQuery = useQuery({
    queryKey: ["workbench-tree"],
    queryFn: ({ signal }) => getWorkbenchTree(signal),
    refetchInterval: 30_000,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: true,
  });
  const systemQuery = useQuery({
    queryKey: ["system"],
    queryFn: ({ signal }) => getSystemInfo(signal),
  });
  const readOnly = Boolean(systemQuery.data?.runtime.read_only);
  const recentQuery = useQuery({
    queryKey: ["workbench-recent", scope, queryValue],
    queryFn: ({ signal }) =>
      getWorkbenchRecent({ scope, q: queryValue || undefined }, signal),
    refetchInterval: (query) => {
      const items = query.state.data?.items ?? [];
      return items.some((item) => LIVE_RUN_STATES.has(item.state)) ? 5_000 : 30_000;
    },
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: true,
    placeholderData: (previous) => previous,
  });
  const liveStateQuery = useWorkbenchState();
  const liveState = liveStateQuery.isError ? undefined : liveStateQuery.data;
  const mergedTree = useMemo(
    () =>
      treeQuery.data && liveState
        ? mergeWorkbenchTree(treeQuery.data, liveState)
        : null,
    [treeQuery.data, liveState],
  );
  const mergedRecent = useMemo(
    () =>
      recentQuery.data && liveState
        ? mergeWorkbenchRecent(recentQuery.data, liveState)
        : null,
    [recentQuery.data, liveState],
  );
  const liveRunKey = mergedTree?.runKey ?? "";
  const liveBuildKey = mergedTree?.buildKey ?? "";
  const recentRunKey = recentQuery.isPlaceholderData
    ? ""
    : (mergedRecent?.runKey ?? "");
  const refetchTree = treeQuery.refetch;
  const refetchRecent = recentQuery.refetch;

  useEffect(() => {
    if (liveRunKey || liveBuildKey) void refetchTree();
  }, [liveRunKey, liveBuildKey, refetchTree]);

  useEffect(() => {
    if (liveRunKey || recentRunKey) void refetchRecent();
  }, [liveRunKey, recentRunKey, scope, queryValue, refetchRecent]);

  useEffect(() => {
    if (liveBuildKey)
      void queryClient.invalidateQueries({ queryKey: ["workbench-task-rules"] });
  }, [liveBuildKey, queryClient]);

  const stateTree = mergedTree?.tree ?? treeQuery.data;
  const baseNodes = useMemo(() => stateTree?.nodes ?? [], [stateTree]);
  const paths = useMemo(() => nodePaths(baseNodes), [baseNodes]);
  const searchNeedle = treeSearch.trim().toLowerCase();
  const visibleNodeIds = useMemo(() => {
    if (!searchNeedle) return null;
    const keep = new Set<string>();
    const byId = new Map(baseNodes.map((node) => [node.node_id, node]));
    for (const node of baseNodes) {
      const domain = node.definition?.domain ?? "";
      const haystack =
        `${node.name} ${domain} ${paths.get(node.node_id) ?? ""}`.toLowerCase();
      if (!haystack.includes(searchNeedle)) continue;
      keep.add(node.node_id);
      let parentId = node.parent_id;
      while (parentId && !keep.has(parentId)) {
        keep.add(parentId);
        parentId = byId.get(parentId)?.parent_id ?? null;
      }
    }
    return keep;
  }, [baseNodes, paths, searchNeedle]);
  const progressIds = useMemo(() => {
    if (treePanelHidden) return [];
    const byId = new Map(baseNodes.map((node) => [node.node_id, node]));
    const ids: string[] = [];
    for (const node of baseNodes) {
      const run = node.current_run;
      if (!run || !LIVE_RUN_STATES.has(run.state)) continue;
      if (visibleNodeIds) {
        if (visibleNodeIds.has(node.node_id)) ids.push(run.task_id);
        continue;
      }
      let parentId = node.parent_id;
      const seen = new Set<string>();
      while (parentId && !collapsed.has(parentId) && !seen.has(parentId)) {
        seen.add(parentId);
        parentId = byId.get(parentId)?.parent_id ?? null;
      }
      if (!parentId) ids.push(run.task_id);
    }
    return ids.sort();
  }, [baseNodes, collapsed, treePanelHidden, visibleNodeIds]);
  const progressQuery = useQuery({
    queryKey: ["workbench-progress", progressIds],
    queryFn: ({ signal }) => getWorkbenchProgress(progressIds, signal),
    enabled: progressIds.length > 0,
    refetchInterval: 10_000,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: "always",
    retry: false,
  });
  const progressErrorAt = progressQuery.errorUpdatedAt;
  useEffect(() => {
    if (progressErrorAt) void refetchTree({ cancelRefetch: false });
  }, [progressErrorAt, refetchTree]);

  const visibleTree = useMemo(
    () =>
      stateTree && !progressQuery.isError && progressQuery.data
        ? mergeWorkbenchProgress(stateTree, progressQuery.data)
        : stateTree,
    [stateTree, progressQuery.data, progressQuery.isError],
  );
  const visibleRecent = mergedRecent?.page ?? recentQuery.data;
  const nodes = useMemo(() => visibleTree?.nodes ?? [], [visibleTree]);
  const requestedNodeHandled = useRef(false);

  useEffect(() => {
    if (requestedNodeHandled.current || !requestedNodeId || !nodes.length) {
      return;
    }
    const node = nodes.find(
      (item) => item.node_id === requestedNodeId && item.node_type === "task",
    );
    if (!node) return;
    requestedNodeHandled.current = true;
    // Deep links from run detail use ?node=&rule=1; the tree must load first.
    /* eslint-disable react-hooks/set-state-in-effect */
    setSelectedNodeId(node.node_id);
    if (node.current_run) setSelectedTaskId(node.current_run.task_id);
    if (openRuleParameter) setRuleDrawerNode(node);
    /* eslint-enable react-hooks/set-state-in-effect */
  }, [nodes, openRuleParameter, requestedNodeId]);
  const defaultGroupId = useMemo(
    () =>
      nodes.find((node) => node.node_type === "group" && node.name === "Default")
        ?.node_id ?? null,
    [nodes],
  );
  const requestedCreateHandled = useRef<string | null>(null);

  useEffect(() => {
    if (!requestedCreate) {
      requestedCreateHandled.current = null;
      return;
    }
    if (requestedCreateHandled.current === requestedCreate) return;
    if (treeQuery.isPending || systemQuery.isPending) return;
    requestedCreateHandled.current = requestedCreate;

    const next = new URLSearchParams(searchParams);
    next.delete("new");
    setSearchParams(next, { replace: true });

    if (!["task", "group", "bulk"].includes(requestedCreate)) return;
    if (readOnly) {
      showToast("info", "当前为只读实例，不能新建任务、目录或批量创建。");
      return;
    }
    if (treeQuery.isError) {
      showToast("error", "任务目录读取失败，暂时不能新建。");
      return;
    }

    /* eslint-disable react-hooks/set-state-in-effect */
    setDialogError("");
    setDialogParentId(defaultGroupId);
    if (requestedCreate === "task") {
      setTaskDialogOpen(true);
    } else if (requestedCreate === "group") {
      setGroupDialogOpen(true);
    } else {
      setBulkImportResult(null);
      setBulkImportDialogOpen(true);
    }
    /* eslint-enable react-hooks/set-state-in-effect */
  }, [
    defaultGroupId,
    readOnly,
    requestedCreate,
    searchParams,
    setSearchParams,
    showToast,
    systemQuery.isPending,
    treeQuery.isError,
    treeQuery.isPending,
  ]);
  const recentItems = useMemo(() => visibleRecent?.items ?? [], [visibleRecent]);
  const autoRunSelectionRef = useRef(false);
  const autoSelectionRef = useRef<{ nodeId: string | null; taskId: string } | null>(
    null,
  );
  // 首次加载无显式选择时，底部面板默认跟随第一个未结束运行；显式参数或手动点击优先，且只尝试一次。
  useEffect(() => {
    if (autoRunSelectionRef.current) return;
    if (continueTaskId || requestedTaskId || requestedNodeId) {
      autoRunSelectionRef.current = true;
      return;
    }
    if (selectedTaskId || selectedNodeId) {
      autoRunSelectionRef.current = true;
      return;
    }
    if (!recentQuery.isSuccess || recentQuery.isPlaceholderData) return;
    autoRunSelectionRef.current = true;
    const candidate =
      recentItems.find((item) => ACTIVE_TASK_STATES.has(item.state)) ??
      (recentItems.length === 1 ? recentItems[0] : undefined);
    if (!candidate) return;
    autoSelectionRef.current = { nodeId: candidate.node_id, taskId: candidate.task_id };
    /* eslint-disable react-hooks/set-state-in-effect */
    if (candidate.node_id) setSelectedNodeId(candidate.node_id);
    setSelectedTaskId(candidate.task_id);
    /* eslint-enable react-hooks/set-state-in-effect */
  }, [
    continueTaskId,
    recentItems,
    recentQuery.isPlaceholderData,
    recentQuery.isSuccess,
    requestedNodeId,
    requestedTaskId,
    selectedNodeId,
    selectedTaskId,
  ]);
  const selectedNode = nodes.find((node) => node.node_id === selectedNodeId) ?? null;
  const selectedRecent =
    recentItems.find((item) => item.task_id === selectedTaskId) ?? null;
  const selectedRun = selectedNode?.current_run ?? null;
  const selectedState = selectedRecent?.state ?? selectedRun?.state ?? null;
  const selectedOutcome = selectedRecent?.outcome ?? selectedRun?.outcome ?? null;
  const selectedTaskUrl = selectedTaskId
    ? `/tasks/${encodeURIComponent(selectedTaskId)}`
    : null;
  const activeSelected = isActiveState(selectedState);
  const realtimeData = useRealtimeProductList({
    taskId: selectedTaskId,
    active: activeSelected,
    enabled: bottomTab === "data" && !bottomCollapsed && previewSettingsReady,
    initialLimit: realtimeLimit,
    batchSize: realtimeBatchSize,
  });

  const { refreshing: treeRefreshing, runRefresh: runTreeRefresh } = useManualRefresh();
  const { refreshing: recentRefreshing, runRefresh: runRecentRefresh } =
    useManualRefresh();
  const { refreshing: panelRefreshing, runRefresh: runPanelRefresh } =
    useManualRefresh();

  const recentCounts = visibleRecent?.counts ?? {
    recent: 0,
    running: 0,
    queued: 0,
    removed: 0,
  };
  const unassignedTotal = visibleRecent?.unassigned_total ?? 0;
  const availableRecentItems = recentItems.filter(
    (item) => !taskResultsUnavailable(item),
  );
  const validCount = availableRecentItems.reduce(
    (sum, item) => sum + Number(item.counts?.valid_products || 0),
    0,
  );
  const failedCount = availableRecentItems.reduce(
    (sum, item) => sum + Number(item.counts?.failed_products || 0),
    0,
  );
  const startableNodes = nodes.filter(
    (node) =>
      node.node_type === "task" &&
      Boolean(node.definition?.rule_version) &&
      !(
        node.build &&
        ["QUEUED", "RUNNING", "PAUSED", "CANCEL_REQUESTED"].includes(node.build.state)
      ) &&
      !(node.current_run && isActiveState(node.current_run.state)),
  );
  const exportTaskId = selectedTaskId ?? selectedRun?.task_id ?? null;
  const visibleSelected = recentItems.filter((item) =>
    selectedTaskIds.has(item.task_id),
  );
  const allVisibleSelected =
    recentItems.length > 0 && visibleSelected.length === recentItems.length;
  const someVisibleSelected = visibleSelected.length > 0 && !allVisibleSelected;
  const bulkPauseIds = visibleSelected
    .filter((item) => item.state === "RUNNING")
    .map((item) => item.task_id);
  const bulkRemoveBlocked = visibleSelected.some((item) => !item.can_dismiss);
  const nodesById = useMemo(
    () => new Map(nodes.map((node) => [node.node_id, node])),
    [nodes],
  );
  const children = useMemo(() => {
    const map = new Map<string | null, WorkbenchNode[]>();
    for (const node of nodes) {
      const list = map.get(node.parent_id) ?? [];
      list.push(node);
      map.set(node.parent_id, list);
    }
    for (const list of map.values()) {
      list.sort((left, right) => left.sort_order - right.sort_order);
    }
    return map;
  }, [nodes]);
  const visibleRows = useMemo(() => {
    const rows: Array<{ node: WorkbenchNode; depth: number }> = [];
    function visit(parentId: string | null, depth: number) {
      for (const node of children.get(parentId) ?? []) {
        if (visibleNodeIds && !visibleNodeIds.has(node.node_id)) continue;
        rows.push({ node, depth });
        if (
          node.node_type === "group" &&
          (searchNeedle || !collapsed.has(node.node_id))
        ) {
          visit(node.node_id, depth + 1);
        }
      }
    }
    visit(null, 0);
    return rows;
  }, [children, collapsed, searchNeedle, visibleNodeIds]);
  const virtualTree = visibleRows.length > 100;

  function subtreeHasTasks(nodeId: string): boolean {
    const pending = [...(children.get(nodeId) ?? [])];
    while (pending.length > 0) {
      const node = pending.pop();
      if (!node) continue;
      if (node.node_type === "task") return true;
      pending.push(...(children.get(node.node_id) ?? []));
    }
    return false;
  }
  const groupIds = useMemo(
    () =>
      nodes.filter((node) => node.node_type === "group").map((node) => node.node_id),
    [nodes],
  );
  const taskNodeCount = nodes.length - groupIds.length;
  const treeSummaries = useMemo(() => {
    const map = new Map<string, WorkbenchTreeSummary>();
    for (const node of nodes) {
      if (node.node_type === "task") map.set(node.node_id, workbenchTreeSummary(node));
    }
    return map;
  }, [nodes]);
  const groupAttention = useMemo(() => {
    const result = new Map<string, number>();
    const visiting = new Set<string>();
    function visit(groupId: string): number {
      const cached = result.get(groupId);
      if (cached !== undefined) return cached;
      if (visiting.has(groupId)) return 0;
      visiting.add(groupId);
      let total = 0;
      for (const child of children.get(groupId) ?? []) {
        if (child.node_type === "task") {
          if (treeSummaries.get(child.node_id)?.needsAttention) total += 1;
        } else {
          total += visit(child.node_id);
        }
      }
      visiting.delete(groupId);
      result.set(groupId, total);
      return total;
    }
    for (const node of nodes) {
      if (node.node_type === "group") visit(node.node_id);
    }
    return result;
  }, [children, nodes, treeSummaries]);
  const attentionTotal = useMemo(
    () =>
      nodes.reduce(
        (total, node) =>
          total +
          (node.node_type === "task" && treeSummaries.get(node.node_id)?.needsAttention
            ? 1
            : 0),
        0,
      ),
    [nodes, treeSummaries],
  );
  const allCollapsed =
    groupIds.length > 0 && groupIds.every((nodeId) => collapsed.has(nodeId));
  const selectedTrialRuns = useMemo(() => {
    const runs = new Map<string, WorkbenchRunBrief>();
    for (const node of nodes) {
      if (!selectedNodeIds.has(node.node_id)) continue;
      for (const run of [node.current_run, node.latest_sample_run]) {
        if (!run || !ACTIVE_TASK_STATES.has(run.state)) continue;
        if ((run.collection_mode ?? node.definition?.collection_mode) !== "sample") {
          continue;
        }
        runs.set(run.task_id, run);
      }
    }
    return [...runs.values()];
  }, [nodes, selectedNodeIds]);

  function clearAutoSelection() {
    autoSelectionRef.current = null;
  }

  function autoSelectionIsCurrent(): boolean {
    const auto = autoSelectionRef.current;
    return Boolean(
      auto && selectedNodeId === auto.nodeId && selectedTaskId === auto.taskId,
    );
  }

  function selectNode(node: WorkbenchNode) {
    clearAutoSelection();
    setSelectedNodeId(node.node_id);
    setSelectedTaskId(node.current_run?.task_id ?? null);
  }

  function selectRecent(item: WorkbenchRecentItem) {
    clearAutoSelection();
    if (item.node_id) setSelectedNodeId(item.node_id);
    setSelectedTaskId(item.task_id);
  }

  function openRecentDetail(item: WorkbenchRecentItem) {
    selectRecent(item);
    navigate(`/tasks/${encodeURIComponent(item.task_id)}`);
  }

  function toggleGroupCollapsed(nodeId: string) {
    setCollapsed((current) => {
      const next = new Set(current);
      if (next.has(nodeId)) next.delete(nodeId);
      else next.add(nodeId);
      return next;
    });
  }

  function openRecentMenu(event: ReactMouseEvent, item: WorkbenchRecentItem) {
    event.preventDefault();
    event.stopPropagation();
    selectRecent(item);
    setRecentMenu({ x: event.clientX, y: event.clientY, item });
  }

  function openNodeDetail(node: WorkbenchNode) {
    selectNode(node);
    if (node.node_type === "group") {
      toggleGroupCollapsed(node.node_id);
      return;
    }
    navigate(`/workbench/tasks/${encodeURIComponent(node.node_id)}?view=agent`);
  }

  function recentRowBusy(item: WorkbenchRecentItem): boolean {
    return (
      actionBusy === `pause:${item.task_id}` ||
      actionBusy === `resume:${item.task_id}` ||
      actionBusy === `cancel:${item.task_id}` ||
      actionBusy === `dismiss:${item.task_id}` ||
      actionBusy === `restore:${item.task_id}` ||
      (item.node_id ? actionBusy === `start:${item.node_id}` : false)
    );
  }

  useEffect(() => {
    leftLiveTopRef.current = false;
    if (dataScrollRef.current) dataScrollRef.current.scrollTop = 0;
  }, [selectedTaskId, realtimeLimit]);

  function showLatest() {
    leftLiveTopRef.current = false;
    realtimeData.returnToLatest();
    if (dataScrollRef.current) dataScrollRef.current.scrollTop = 0;
  }

  function handleDataScroll(event: ReactUIEvent<HTMLDivElement>) {
    const element = event.currentTarget;
    const atTop = element.scrollTop <= 8;
    if (!atTop) leftLiveTopRef.current = true;
    if (!realtimeData.browsing && !atTop && realtimeData.hasMore) {
      realtimeData.pauseFollow();
    }
    if (
      realtimeData.hasMore &&
      element.scrollHeight - element.scrollTop - element.clientHeight < 120
    ) {
      void realtimeData.loadOlder();
    }
    if (realtimeData.browsing && leftLiveTopRef.current && atTop) {
      showLatest();
    }
  }

  function handleDataWheel(event: ReactWheelEvent<HTMLDivElement>) {
    if (event.deltaY < 0) {
      if (event.currentTarget.scrollTop <= 8 && realtimeData.browsing) {
        showLatest();
      }
      return;
    }
    if (!realtimeData.browsing && realtimeData.hasMore) {
      realtimeData.pauseFollow();
    }
    const element = event.currentTarget;
    if (
      realtimeData.hasMore &&
      element.scrollHeight - element.scrollTop - element.clientHeight < 120
    ) {
      void realtimeData.loadOlder();
    }
  }

  function openPreview(item: TaskItem, tab: "image" | "description" = "image") {
    setPreviewItem(item);
    setPreviewTab(tab);
    setPreviewOpen(true);
  }

  async function copyImageUrl(url: string) {
    try {
      await navigator.clipboard.writeText(url);
      showToast("success", "图片 URL 已复制");
    } catch {
      showToast("error", "复制图片 URL 失败");
    }
  }

  function openRealtimeAttributes(item: TaskItem, trigger: HTMLButtonElement) {
    attributeTriggerRef.current = trigger;
    setAttributeItem(item);
  }

  function renderRealtimeTable(fillHeight = false) {
    return (
      <RealtimeProductTable
        items={taskDataItems}
        taskId={selectedTaskId}
        descriptionMode={descriptionMode}
        showImageLink={showImageLink}
        onOpenPreview={openPreview}
        onOpenAttributes={openRealtimeAttributes}
        onCopyImageUrl={copyImageUrl}
        scrollerRef={dataScrollRef}
        onScrollerScroll={handleDataScroll}
        onScrollerWheel={handleDataWheel}
        fillHeight={fillHeight}
      />
    );
  }

  function renderRealtimeFooter() {
    return (
      <div className="flex flex-wrap items-center justify-center gap-2 border-t border-line px-3 py-2 text-[11px] text-ink-3">
        {realtimeData.loadingOlder ? (
          <span role="status">正在加载更早的商品…</span>
        ) : realtimeData.loadError ? (
          <>
            <span className="text-danger">
              加载更早商品失败：{realtimeData.loadError}
            </span>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => void realtimeData.loadOlder()}
            >
              重试
            </Button>
          </>
        ) : realtimeData.hasMore ? (
          <>
            <span>向下滚动自动加载更早的商品</span>
            <Button
              size="sm"
              variant="ghost"
              onClick={() => void realtimeData.loadOlder()}
            >
              加载更早的 {realtimeBatchSize} 条
            </Button>
          </>
        ) : (
          <span>已加载全部 {formatNumber(realtimeData.totalAtStart)} 条</span>
        )}
      </div>
    );
  }

  function parentForCreate(): string | null {
    // 自动选中的节点只是为了让底部面板有内容，不改变新建任务的默认目录（Default 兜底）；手动选中后恢复按选中节点推导。
    if (autoSelectionIsCurrent()) {
      return null;
    }
    if (!selectedNode) return null;
    return selectedNode.node_type === "group"
      ? selectedNode.node_id
      : selectedNode.parent_id;
  }

  function openGroupDialogAt(parentId: string | null) {
    setDialogParentId(parentId);
    setDialogError("");
    setGroupDialogOpen(true);
  }

  function openTaskDialog() {
    openTaskDialogAt(parentForCreate());
  }

  function openTaskDialogAt(parentId: string | null) {
    setDialogParentId(parentId ?? defaultGroupId);
    setDialogError("");
    setTaskDialogOpen(true);
  }

  function openBulkImportAt(parentId: string | null) {
    setDialogParentId(parentId ?? defaultGroupId);
    setDialogError("");
    setBulkImportResult(null);
    setBulkImportDialogOpen(true);
  }

  function openEditTask(node: WorkbenchNode) {
    if (node.node_type !== "task") return;
    if (!node.definition) {
      showToast("error", "该任务节点缺少任务配置，暂时不能编辑。");
      return;
    }
    setDialogError("");
    setEditNode(node);
  }

  function openAttachRun(item: WorkbenchRecentItem) {
    setDialogError("");
    setAttachRun(item);
  }

  function openCreateMenu(
    position: { x: number; y: number },
    node: WorkbenchNode | null,
  ) {
    setTreeMenu({ ...position, kind: "create", node });
  }

  function openNodeMenu(event: ReactMouseEvent, node: WorkbenchNode) {
    event.preventDefault();
    event.stopPropagation();
    setSelectedNodeId(node.node_id);
    if (node.node_type === "task") {
      setSelectedTaskId(node.current_run?.task_id ?? null);
    }
    setTreeMenu({
      x: event.clientX,
      y: event.clientY,
      kind: "row",
      node,
    });
  }

  function toggleCollapseAll() {
    setCollapsed(allCollapsed ? new Set() : new Set(groupIds));
  }

  function openRenameDialog(node: WorkbenchNode) {
    setNodeDialogError("");
    setRenameNode(node);
  }

  function openMoveDialog(node: WorkbenchNode) {
    setNodeDialogError("");
    setMoveNode(node);
  }

  function openDissolveDialog(node: WorkbenchNode) {
    setNodeDialogError("");
    setDissolveNode(node);
  }

  async function submitRename(name: string) {
    if (!renameNode || readOnly) return;
    setNodeActionBusy(true);
    setNodeDialogError("");
    try {
      await renameWorkbenchNode(renameNode.node_id, name);
      setRenameNode(null);
      await refreshWorkbench();
      showToast("success", "名称已更新。");
    } catch (error) {
      setNodeDialogError(errorText(error));
    } finally {
      setNodeActionBusy(false);
    }
  }

  async function submitMove(parentId: string | null) {
    if (!moveNode || readOnly) return;
    setNodeActionBusy(true);
    setNodeDialogError("");
    try {
      await moveWorkbenchNode(moveNode.node_id, { parent_id: parentId });
      setMoveNode(null);
      await refreshWorkbench();
      showToast("success", "已移动到目标目录。");
    } catch (error) {
      setNodeDialogError(errorText(error));
    } finally {
      setNodeActionBusy(false);
    }
  }

  async function submitDissolve() {
    if (!dissolveNode || readOnly) return;
    setNodeActionBusy(true);
    setNodeDialogError("");
    try {
      const response = await dissolveWorkbenchGroup(dissolveNode.node_id);
      if (selectedNodeId === dissolveNode.node_id) setSelectedNodeId(null);
      setDissolveNode(null);
      await refreshWorkbench();
      showToast("success", `已解散目录，${response.moved} 个子项已上移到上一级。`);
    } catch (error) {
      setNodeDialogError(errorText(error));
    } finally {
      setNodeActionBusy(false);
    }
  }

  function handleCleanupCompleted(message: string, outcome: WorkbenchCleanupOutcome) {
    if (cleanupTarget?.kind === "runs" || cleanupTarget?.kind === "tasks") {
      setSelectedTaskIds(new Set());
      setSelectedNodeIds(new Set());
      setTreeSelectionMode(false);
    }
    if (!outcome.deleted) {
      setCleanupTarget(null);
      void refreshWorkbench();
      void queryClient.invalidateQueries({ queryKey: ["tasks"] });
      showToast("success", message);
      return;
    }
    if (cleanupTarget?.kind === "group") {
      if (
        selectedNodeId === cleanupTarget.nodeId ||
        (selectedNodeId && outcome.nodeIds?.includes(selectedNodeId))
      ) {
        setSelectedNodeId(null);
      }
      if (selectedTaskId && outcome.taskIds?.includes(selectedTaskId)) {
        setSelectedTaskId(null);
      }
    }
    if (cleanupTarget?.kind === "node" && selectedNodeId === cleanupTarget.nodeId) {
      setSelectedNodeId(null);
    }
    if (cleanupTarget?.kind === "run" && selectedTaskId === cleanupTarget.taskId) {
      setSelectedTaskId(null);
    }
    setCleanupTarget(null);
    void refreshWorkbench();
    void queryClient.invalidateQueries({ queryKey: ["tasks"] });
    showToast("success", message);
  }

  function handleCloneCompleted(message: string) {
    setCloneTarget(null);
    void refreshWorkbench();
    void queryClient.invalidateQueries({ queryKey: ["tasks"] });
    void queryClient.invalidateQueries({ queryKey: ["rules"] });
    showToast("success", message);
  }

  async function moveNodeTo(
    nodeId: string,
    parentId: string | null,
    options: { afterNodeId?: string | null; beforeNodeId?: string | null } = {},
  ) {
    if (readOnly) {
      showToast("error", "只读预览不能移动任务目录。");
      return;
    }
    setActionBusy(`move:${nodeId}`);
    try {
      const body: {
        parent_id: string | null;
        after_node_id?: string | null;
        before_node_id?: string | null;
      } = { parent_id: parentId };
      if (options.afterNodeId !== undefined) body.after_node_id = options.afterNodeId;
      if (options.beforeNodeId !== undefined) {
        body.before_node_id = options.beforeNodeId;
      }
      await moveWorkbenchNode(nodeId, body);
      await refreshWorkbench();
      showToast("success", "已更新目录位置。");
    } catch (error) {
      showToast("error", `移动失败：${errorText(error)}`);
    } finally {
      setActionBusy("");
      setDraggedNodeId(null);
      setDropTarget(null);
    }
  }

  function isDraggingIntoDescendant(target: WorkbenchNode): boolean {
    if (!draggedNodeId) return false;
    let parentId = target.parent_id;
    const seen = new Set<string>();
    while (parentId && !seen.has(parentId)) {
      if (parentId === draggedNodeId) return true;
      seen.add(parentId);
      parentId = nodesById.get(parentId)?.parent_id ?? null;
    }
    return false;
  }

  function resolveDropPosition(
    event: ReactDragEvent<HTMLDivElement>,
    node: WorkbenchNode,
  ): "before" | "after" | "inside" {
    const rect = event.currentTarget.getBoundingClientRect();
    const ratio = rect.height > 0 ? (event.clientY - rect.top) / rect.height : 0.5;
    if (node.node_type === "group" && ratio > 0.25 && ratio < 0.75) {
      return "inside";
    }
    return ratio < 0.5 ? "before" : "after";
  }

  function handleTreeDragStart(
    event: ReactDragEvent<HTMLDivElement>,
    node: WorkbenchNode,
  ) {
    event.dataTransfer.effectAllowed = "move";
    event.dataTransfer.setData("text/plain", node.node_id);
    setDraggedNodeId(node.node_id);
    setDropTarget(null);
  }

  function handleTreeDragEnd() {
    setDraggedNodeId(null);
    setDropTarget(null);
  }

  function handleNodeDragOver(
    event: ReactDragEvent<HTMLDivElement>,
    node: WorkbenchNode,
  ) {
    if (!draggedNodeId || draggedNodeId === node.node_id) return;
    if (isDraggingIntoDescendant(node)) return;
    event.preventDefault();
    event.stopPropagation();
    event.dataTransfer.dropEffect = "move";
    setDropTarget({
      nodeId: node.node_id,
      position: resolveDropPosition(event, node),
    });
  }

  function handleNodeDragLeave(
    event: ReactDragEvent<HTMLDivElement>,
    node: WorkbenchNode,
  ) {
    event.stopPropagation();
    if (event.currentTarget.contains(event.relatedTarget as Node | null)) return;
    if (dropTarget !== "root" && dropTarget?.nodeId === node.node_id) {
      setDropTarget(null);
    }
  }

  function handleNodeDrop(event: ReactDragEvent<HTMLDivElement>, node: WorkbenchNode) {
    event.preventDefault();
    event.stopPropagation();
    const nodeId = draggedNodeId || event.dataTransfer.getData("text/plain") || "";
    const position =
      dropTarget !== "root" && dropTarget?.nodeId === node.node_id
        ? dropTarget.position
        : resolveDropPosition(event, node);
    setDropTarget(null);
    if (!nodeId || nodeId === node.node_id) return;
    if (position === "inside") {
      void moveNodeTo(nodeId, node.node_id);
      return;
    }
    const parentId = node.parent_id;
    if (position === "after") {
      void moveNodeTo(nodeId, parentId, { afterNodeId: node.node_id });
      return;
    }
    const siblings = (children.get(parentId) ?? []).filter(
      (sibling) => sibling.node_id !== nodeId,
    );
    const index = siblings.findIndex((sibling) => sibling.node_id === node.node_id);
    if (index > 0) {
      void moveNodeTo(nodeId, parentId, {
        afterNodeId: siblings[index - 1].node_id,
      });
    } else {
      void moveNodeTo(nodeId, parentId, { beforeNodeId: node.node_id });
    }
  }

  function handleRootDrop(event: ReactDragEvent<HTMLDivElement>) {
    event.preventDefault();
    event.stopPropagation();
    const nodeId = draggedNodeId || event.dataTransfer.getData("text/plain") || "";
    setDropTarget(null);
    if (!nodeId) return;
    void moveNodeTo(nodeId, null);
  }

  function startTreeResize(event: ReactPointerEvent<HTMLElement>) {
    event.preventDefault();
    const startX = event.clientX;
    const startWidth = treeWidth;
    let nextWidth = startWidth;
    function onMove(moveEvent: PointerEvent) {
      nextWidth = clampNumber(
        startWidth + moveEvent.clientX - startX,
        TREE_PANE.min,
        TREE_PANE.max,
      );
      setTreeWidth(nextWidth);
    }
    function onUp() {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      document.body.style.cursor = "";
      document.body.style.userSelect = "";
      persistLayout(LAYOUT_KEYS.treeWidth, nextWidth);
    }
    document.body.style.cursor = "col-resize";
    document.body.style.userSelect = "none";
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  }

  function handleTreeSplitterKey(event: ReactKeyboardEvent<HTMLElement>) {
    let nextWidth: number | null = null;
    if (event.key === "ArrowLeft") {
      nextWidth = treeWidth - TREE_PANE.step;
    } else if (event.key === "ArrowRight") {
      nextWidth = treeWidth + TREE_PANE.step;
    } else if (event.key === "Home") {
      nextWidth = TREE_PANE.min;
    } else if (event.key === "End") {
      nextWidth = TREE_PANE.max;
    }
    if (nextWidth === null) return;
    event.preventDefault();
    const clamped = clampNumber(nextWidth, TREE_PANE.min, TREE_PANE.max);
    setTreeWidth(clamped);
    persistLayout(LAYOUT_KEYS.treeWidth, clamped);
  }

  function resetTreeWidth() {
    setTreeWidth(TREE_PANE.default);
    persistLayout(LAYOUT_KEYS.treeWidth, TREE_PANE.default);
  }

  function startPaneResize(event: ReactPointerEvent<HTMLElement>) {
    event.preventDefault();
    const container = paneRef.current;
    if (!container) return;
    const rect = container.getBoundingClientRect();
    let nextPercent = topPanePercent;
    function onMove(moveEvent: PointerEvent) {
      nextPercent = clampNumber(
        ((moveEvent.clientY - rect.top) / Math.max(1, rect.height)) * 100,
        TOP_PANE.min,
        TOP_PANE.max,
      );
      setTopPanePercent(nextPercent);
    }
    function onUp() {
      window.removeEventListener("pointermove", onMove);
      window.removeEventListener("pointerup", onUp);
      document.body.style.cursor = "";
      document.body.style.userSelect = "";
      persistLayout(LAYOUT_KEYS.topPanePercent, nextPercent);
    }
    document.body.style.cursor = "row-resize";
    document.body.style.userSelect = "none";
    window.addEventListener("pointermove", onMove);
    window.addEventListener("pointerup", onUp);
  }

  function handleSplitterKey(event: ReactKeyboardEvent<HTMLElement>) {
    if (event.key !== "ArrowUp" && event.key !== "ArrowDown") return;
    event.preventDefault();
    const delta = event.key === "ArrowDown" ? TOP_PANE.step : -TOP_PANE.step;
    const nextPercent = clampNumber(topPanePercent + delta, TOP_PANE.min, TOP_PANE.max);
    setTopPanePercent(nextPercent);
    persistLayout(LAYOUT_KEYS.topPanePercent, nextPercent);
  }

  function resetPanePercent() {
    setTopPanePercent(TOP_PANE.default);
    persistLayout(LAYOUT_KEYS.topPanePercent, TOP_PANE.default);
  }

  async function refreshWorkbench() {
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: WORKBENCH_STATE_KEY }),
      queryClient.invalidateQueries({ queryKey: ["workbench-tree"] }),
      queryClient.invalidateQueries({ queryKey: ["workbench-recent"] }),
      queryClient.invalidateQueries({ queryKey: ["workbench-task-runs"] }),
    ]);
  }

  async function createGroup(
    values: { name: string; parentId: string | null },
    options: { nested: boolean },
  ) {
    if (readOnly) {
      showToast("error", "只读预览不能创建目录。");
      return;
    }
    const plan = planWorkbenchPath(nodes, values.name, values.parentId, options.nested);
    if (!plan.ok) {
      setDialogError(plan.error);
      return;
    }
    setFormBusy("group");
    setDialogError("");
    const createdIds: string[] = [];
    let leafCreated = false;
    try {
      const parentId = await createPathGroups(
        plan.missingGroups,
        plan.parentId,
        createdIds,
      );
      const response = await createWorkbenchGroup({
        name: plan.leafName,
        parent_id: parentId,
      });
      leafCreated = true;
      setGroupDialogOpen(false);
      setSelectedNodeId(response.node.node_id);
      await refreshWorkbench();
      showToast(
        "success",
        plan.missingGroups.length
          ? `多级目录「${plan.segments.join(" / ")}」已创建。`
          : "目录已创建。",
      );
    } catch (error) {
      if (!leafCreated && createdIds.length) {
        await removeCreatedPathGroups(createdIds);
      }
      if (createdIds.length) {
        await refreshWorkbench().catch(() => undefined);
      }
      setDialogError(errorText(error));
    } finally {
      setFormBusy("");
    }
  }

  async function createTask(
    values: WorkbenchTaskCreateRequest,
    options: { nested: boolean },
  ) {
    if (readOnly) {
      showToast("error", "只读预览不能创建任务。");
      return;
    }
    let parentId = values.parent_id ?? null;
    let name = values.name;
    const plan = values.name?.trim()
      ? planWorkbenchPath(nodes, values.name, parentId, options.nested)
      : null;
    if (plan && !plan.ok) {
      setDialogError(plan.error);
      return;
    }
    setFormBusy("task");
    setDialogError("");
    const createdIds: string[] = [];
    let leafCreated = false;
    try {
      if (plan?.ok) {
        parentId = await createPathGroups(
          plan.missingGroups,
          plan.parentId,
          createdIds,
        );
        name = plan.leafName;
      }
      const response = await createWorkbenchTask({
        ...values,
        name,
        parent_id: parentId,
      });
      leafCreated = true;
      setTaskDialogOpen(false);
      setSelectedNodeId(response.node.node_id);
      await refreshWorkbench();
      showToast("success", `任务「${response.node.name}」已创建。`);
    } catch (error) {
      if (!leafCreated && createdIds.length) {
        await removeCreatedPathGroups(createdIds);
      }
      if (createdIds.length) {
        await refreshWorkbench().catch(() => undefined);
      }
      setDialogError(errorText(error));
    } finally {
      setFormBusy("");
    }
  }

  async function updateTaskDefinition(values: WorkbenchTaskUpdateRequest) {
    if (!editNode || readOnly) return;
    setFormBusy("edit-task");
    setDialogError("");
    try {
      const response = await updateWorkbenchTask(editNode.node_id, values);
      const savedName = values.name?.trim() || editNode.name;
      setEditNode(null);
      await refreshWorkbench();
      const parts = [`任务「${savedName}」已保存`];
      if (response.url_changed) parts.push("后续接入使用新 URL");
      showToast("success", `${parts.join("；")}。`);
    } catch (error) {
      setDialogError(errorText(error));
    } finally {
      setFormBusy("");
    }
  }

  async function bulkImportToDirectory(values: WorkbenchBulkImportRequest) {
    if (readOnly) {
      showToast("error", "只读预览不能批量创建。");
      return;
    }
    const plan = planWorkbenchPath(
      nodes,
      values.directory_name,
      values.parent_id,
      readNestedPathEnabled(),
    );
    if (!plan.ok) {
      setDialogError(plan.error);
      return;
    }
    setFormBusy("bulk-import");
    setDialogError("");
    setBulkImportResult(null);
    const createdIds: string[] = [];
    let directoryId: string | null = null;
    try {
      const parentId = await createPathGroups(
        plan.missingGroups,
        plan.parentId,
        createdIds,
      );
      const directory = await createWorkbenchGroup({
        name: plan.leafName,
        parent_id: parentId,
      });
      directoryId = directory.node.node_id;
      const limits =
        values.collection_mode === "sample"
          ? { max_urls: 100, max_products: 20, max_seconds: 180 }
          : { max_urls: null, max_products: null, max_seconds: null };
      const failures: WorkbenchBulkImportResult["failures"] = [];
      for (const url of values.urls) {
        try {
          await createWorkbenchTask({
            input_url: url,
            parent_id: directoryId,
            collection_mode: values.collection_mode,
            country: values.country,
            language: values.language,
            market: values.market,
            category: values.category,
            limits,
          });
        } catch (error) {
          failures.push({ url, error: errorText(error) });
        }
      }
      setSelectedNodeId(directoryId);
      const created = values.urls.length - failures.length;
      setBulkImportResult({
        directory_name: plan.leafName,
        created,
        total: values.urls.length,
        skipped_invalid: values.skipped_invalid,
        skipped_duplicate: values.skipped_duplicate,
        failures,
      });
      await refreshWorkbench().catch(() => undefined);
      showToast(
        failures.length ? "error" : "success",
        failures.length
          ? `目录「${plan.leafName}」已创建，${created} 个任务成功，${failures.length} 个失败。`
          : `目录「${plan.leafName}」已创建并添加 ${created} 个任务。`,
      );
    } catch (error) {
      if (!directoryId && createdIds.length) {
        await removeCreatedPathGroups(createdIds);
      }
      if (createdIds.length) {
        await refreshWorkbench().catch(() => undefined);
      }
      setDialogError(errorText(error));
    } finally {
      setFormBusy("");
    }
  }

  function closeBulkImportResult() {
    setBulkImportDialogOpen(false);
    setBulkImportResult(null);
    setDialogError("");
    void refreshWorkbench();
  }

  async function attachExistingRun(values: {
    parent_id: string | null;
    name: string | null;
  }) {
    if (!attachRun || readOnly) return;
    setFormBusy("attach");
    setDialogError("");
    try {
      const response = await attachWorkbenchRun(attachRun.task_id, values);
      setAttachRun(null);
      setSelectedNodeId(response.node_id);
      setSelectedTaskId(attachRun.task_id);
      await refreshWorkbench();
      showToast(
        "success",
        response.created ? "已创建任务并加入任务树。" : "已把运行挂到现有任务。",
      );
    } catch (error) {
      setDialogError(errorText(error));
    } finally {
      setFormBusy("");
    }
  }

  function openDefaultDialog() {
    if (readOnly) return;
    setDefaultError("");
    setDefaultResult(null);
    setDefaultDialogOpen(true);
  }

  async function attachUnassignedToDefault() {
    if (readOnly) return;
    setDefaultBusy(true);
    setDefaultError("");
    try {
      const response = await attachUnassignedWorkbenchRuns();
      setDefaultResult(response);
      await refreshWorkbench();
      const attachedCount = response.attached.filter((item) => item.attached).length;
      const skippedCount = response.skipped.length;
      if (attachedCount > 0) {
        showToast(
          "success",
          `已归入 ${attachedCount} 个运行到 Default${skippedCount ? `，跳过 ${skippedCount} 个` : ""}。`,
        );
      } else if (skippedCount > 0) {
        showToast("error", `没有归入运行；${skippedCount} 个运行需要处理。`);
      } else {
        showToast("info", "没有未加入任务树的运行。");
      }
    } catch (error) {
      setDefaultError(errorText(error));
    } finally {
      setDefaultBusy(false);
    }
  }

  async function startAllReady() {
    if (readOnly || startableNodes.length === 0) return;
    setActionBusy("start:bulk");
    setBulkStartError("");
    try {
      const previews = await Promise.all(
        startableNodes.map((node) => getWorkbenchStartPreview(node.node_id)),
      );
      const startable = previews.filter((preview) => preview.can_start);
      if (startable.length === 0) {
        showToast("error", "没有可启动的任务；请查看阻断原因。");
        return;
      }
      if (startable.some((preview) => preview.requires_confirmation)) {
        setBulkStartPreviews(previews);
        return;
      }
      await launchBulk(startable, {
        acknowledge_stale: false,
        acknowledge_unlimited: false,
      });
    } catch (error) {
      showToast("error", `读取启动预览失败：${errorText(error)}`);
    } finally {
      setActionBusy("");
    }
  }

  async function launchBulk(
    previews: WorkbenchStartPreview[],
    acks: { acknowledge_stale: boolean; acknowledge_unlimited: boolean },
  ) {
    setBulkStartBusy(true);
    setBulkStartError("");
    try {
      const results = await Promise.allSettled(
        previews.map((preview) => startWorkbenchTask(preview.node_id, acks)),
      );
      const started = results.filter((result) => result.status === "fulfilled").length;
      const failed = results.length - started;
      await refreshWorkbench();
      if (started === 0) {
        setBulkStartError(`没有任务启动成功${failed ? `，${failed} 个失败` : ""}。`);
        return;
      }
      setBulkStartPreviews(null);
      showToast(
        failed ? "info" : "success",
        `已开始采集 ${started} 个任务${failed ? `，${failed} 个失败` : ""}。`,
      );
    } finally {
      setBulkStartBusy(false);
    }
  }

  async function pauseAllRunning() {
    if (readOnly || recentCounts.running === 0) return;
    setActionBusy("pause:running");
    try {
      const running = await getWorkbenchRecent({ scope: "running", limit: 200 });
      const taskIds = running.items.map((item) => item.task_id);
      if (taskIds.length === 0) {
        showToast("info", "当前没有正在进行的运行。");
        return;
      }
      const results = await Promise.allSettled(
        taskIds.map((taskId) => pauseTask(taskId)),
      );
      const paused = results.filter((result) => result.status === "fulfilled").length;
      await refreshWorkbench();
      showToast(
        paused === results.length ? "success" : "info",
        `已请求暂停 ${paused} 个运行${paused < results.length ? "，部分失败" : ""}。`,
      );
    } finally {
      setActionBusy("");
    }
  }

  function exportSelectedResult() {
    if (!exportTaskId) return;
    window.location.href = taskExportUrl(exportTaskId);
  }

  async function exportWorkbenchTaskResult(nodeId: string) {
    try {
      const response = await fetch(workbenchTaskExportUrl(nodeId));
      if (!response.ok) {
        const payload = await response.json().catch(() => null);
        const message = payload?.error?.message ?? `服务器返回 ${response.status}`;
        showToast("error", `导出任务结果失败：${message}`);
        return;
      }
      const blob = await response.blob();
      const disposition = response.headers.get("Content-Disposition") ?? "";
      const match = /filename="?([^";]+)"?/i.exec(disposition);
      const filename = match?.[1] || "task-export.zip";
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.appendChild(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      showToast("success", "任务结果已开始下载。");
    } catch (error) {
      showToast("error", `导出任务结果失败：${errorText(error)}`);
    }
  }

  function runNode(node: WorkbenchNode) {
    if (readOnly) {
      showToast("error", "只读预览不能开始采集。");
      return;
    }
    setStartTarget(node);
  }

  async function handleStartFinished(response: WorkbenchStartResponse) {
    const target = startTarget;
    setStartTarget(null);
    if (target) setSelectedNodeId(target.node_id);
    if (response.task) setSelectedTaskId(response.task.task_id);
    await refreshWorkbench();
    if (response.build?.build_id) {
      showToast(
        "success",
        `已启动「${target?.name ?? "任务"}」的接入构建 ${response.build.build_id}。`,
      );
    } else {
      showToast("success", `已启动「${target?.name ?? "任务"}」。`);
    }
  }

  async function controlTask(
    task: { task_id: string },
    action: "pause" | "resume" | "cancel",
  ) {
    if (readOnly) {
      showToast("error", "只读预览不能控制运行。");
      return;
    }
    setActionBusy(`${action}:${task.task_id}`);
    try {
      if (action === "pause") await pauseTask(task.task_id);
      if (action === "resume") await resumeTask(task.task_id);
      if (action === "cancel") await cancelTask(task.task_id);
      await refreshWorkbench();
      showToast(
        "success",
        `运行已${action === "pause" ? "请求暂停" : action === "resume" ? "继续" : "请求取消"}。`,
      );
    } catch (error) {
      showToast("error", `操作失败：${errorText(error)}`);
    } finally {
      setActionBusy("");
    }
  }

  async function handleRunConfigSaved(result: WorkbenchRunConfigResult) {
    await refreshWorkbench();
    const message = result.applied.continued
      ? "已排入队列，保留此前已采结果。"
      : result.applied.definition && !result.applied.run
        ? "已保存到任务；历史运行限额不变。"
        : "运行配置已保存。";
    const warnings = result.warnings.filter(Boolean);
    showToast(
      result.applied.continued || result.applied.run ? "success" : "info",
      warnings.length > 0 ? `${message} ${warnings.join(" ")}` : message,
    );
  }

  async function dismissItem(item: WorkbenchRecentItem) {
    if (readOnly) {
      showToast("error", "只读预览不能隐藏最近运行。");
      return;
    }
    setActionBusy(`dismiss:${item.task_id}`);
    try {
      await dismissWorkbenchRecent(item.task_id);
      if (selectedTaskId === item.task_id) setSelectedTaskId(null);
      await refreshWorkbench();
      showToast("success", "已从最近列表隐藏；任务树不受影响。");
    } catch (error) {
      showToast("error", `隐藏失败：${errorText(error)}`);
    } finally {
      setActionBusy("");
    }
  }

  async function restoreItem(item: WorkbenchRecentItem) {
    if (readOnly) {
      showToast("error", "只读预览不能恢复最近运行。");
      return;
    }
    setActionBusy(`restore:${item.task_id}`);
    try {
      await restoreWorkbenchRecent(item.task_id);
      await refreshWorkbench();
      showToast("success", "已恢复到最近列表。");
    } catch (error) {
      showToast("error", `恢复失败：${errorText(error)}`);
    } finally {
      setActionBusy("");
    }
  }

  function toggleRunSelection(taskId: string) {
    setSelectedTaskIds((current) => {
      const next = new Set(current);
      if (next.has(taskId)) next.delete(taskId);
      else next.add(taskId);
      return next;
    });
  }

  function toggleAllVisibleSelection() {
    setSelectedTaskIds(
      allVisibleSelected ? new Set() : new Set(recentItems.map((item) => item.task_id)),
    );
  }

  function taskNodeIdsUnder(nodeId: string): string[] {
    const result: string[] = [];
    const stack = [nodeId];
    while (stack.length) {
      const current = stack.pop();
      if (!current) continue;
      const node = nodesById.get(current);
      if (node?.node_type === "task") result.push(node.node_id);
      for (const child of children.get(current) ?? []) stack.push(child.node_id);
    }
    return result;
  }

  function toggleTreeSelectionMode() {
    setTreeSelectionMode((current) => !current);
    setSelectedNodeIds(new Set());
  }

  function toggleNodeSelection(nodeId: string) {
    setSelectedNodeIds((current) => {
      const next = new Set(current);
      if (next.has(nodeId)) next.delete(nodeId);
      else next.add(nodeId);
      return next;
    });
  }

  function toggleSubtreeSelection(nodeId: string) {
    const ids = taskNodeIdsUnder(nodeId);
    if (!ids.length) return;
    setSelectedNodeIds((current) => {
      const allSelected = ids.every((id) => current.has(id));
      const next = new Set(current);
      for (const id of ids) {
        if (allSelected) next.delete(id);
        else next.add(id);
      }
      return next;
    });
  }

  function selectAllVisibleTasks() {
    const ids = nodes
      .filter(
        (node) =>
          node.node_type === "task" &&
          (!visibleNodeIds || visibleNodeIds.has(node.node_id)),
      )
      .map((node) => node.node_id);
    setSelectedNodeIds(new Set(ids));
  }

  function openTreeBulkCleanup() {
    if (selectedNodeIds.size === 0) return;
    setCleanupTarget({
      kind: "tasks",
      nodeIds: [...selectedNodeIds],
      name: `${selectedNodeIds.size} 个任务`,
    });
  }

  async function promoteSelectedToFormal() {
    if (readOnly || selectedNodeIds.size === 0) return;
    const nodeIds = [...selectedNodeIds];
    const activeTrialRuns = selectedTrialRuns.length;
    setActionBusy("promote:bulk");
    let failed = 0;
    let firstError = "";
    for (const nodeId of nodeIds) {
      const node = nodes.find((item) => item.node_id === nodeId);
      try {
        await updateWorkbenchTask(nodeId, {
          collection_mode: "formal",
          limits: {
            ...(node?.definition?.limits ?? {}),
            max_urls: null,
            max_products: null,
            max_seconds: null,
          },
        });
      } catch (error) {
        failed += 1;
        if (!firstError) {
          firstError = `${node?.name ?? nodeId}：${errorText(error)}`;
        }
      }
    }
    await refreshWorkbench().catch(() => undefined);
    if (failed) {
      showToast(
        "error",
        `已转为正式采集 ${nodeIds.length - failed} 个任务，${failed} 个失败：${firstError}`,
      );
    } else {
      setSelectedNodeIds(new Set());
      showToast(
        "success",
        `已把 ${nodeIds.length} 个任务转为正式采集；不会自动启动运行。${
          activeTrialRuns
            ? `进行中的 ${activeTrialRuns} 个试采运行仍按原设置完成。`
            : ""
        }`,
      );
    }
    setActionBusy("");
  }

  async function pauseSelected() {
    if (readOnly || bulkPauseIds.length === 0) return;
    setActionBusy("pause:bulk");
    try {
      await Promise.all(bulkPauseIds.map((taskId) => pauseTask(taskId)));
      await refreshWorkbench();
      showToast("success", `已请求暂停 ${bulkPauseIds.length} 个运行。`);
    } catch (error) {
      showToast("error", `批量暂停失败：${errorText(error)}`);
    } finally {
      setActionBusy("");
    }
  }

  async function dismissSelected() {
    if (readOnly || visibleSelected.length === 0) return;
    if (bulkRemoveBlocked) {
      showToast("error", "所选包含未结束运行，结束后才能隐藏。");
      return;
    }
    const taskIds = visibleSelected.map((item) => item.task_id);
    setActionBusy("dismiss:bulk");
    try {
      await dismissWorkbenchRecentBulk(taskIds);
      setSelectedTaskIds(new Set());
      if (selectedTaskId && taskIds.includes(selectedTaskId)) {
        setSelectedTaskId(null);
      }
      await refreshWorkbench();
      showToast("success", `已从最近列表隐藏 ${taskIds.length} 个运行。`);
    } catch (error) {
      showToast("error", `批量隐藏失败：${errorText(error)}`);
    } finally {
      setActionBusy("");
    }
  }

  function openRunConfig(taskId: string) {
    setSelectedTaskId(taskId);
    setBottomTab("config");
    setBottomCollapsed(false);
  }

  type TreeMenuSection = { title: string; items: WorkbenchMenuItem[] };

  function treeMenuContent(sections: TreeMenuSection[]): {
    groups: WorkbenchMenuItem[][];
    titles: string[];
  } {
    const visible = sections.filter((section) => section.items.length > 0);
    return {
      groups: visible.map((section) => section.items),
      titles: visible.map((section) => section.title),
    };
  }

  function createMenuContent(node: WorkbenchNode | null) {
    return treeMenuContent([
      {
        title: "新建",
        items: [
          {
            key: "create-group",
            label: "新建目录",
            icon: <FolderPlus size={14} />,
            disabled: readOnly || formBusy !== "",
            onSelect: () =>
              openGroupDialogAt(node?.node_type === "group" ? node.node_id : null),
          },
          {
            key: "create-task",
            label: "新建单个任务",
            icon: <FileText size={14} />,
            disabled: readOnly || formBusy !== "",
            onSelect: () =>
              openTaskDialogAt(node?.node_type === "group" ? node.node_id : null),
          },
          {
            key: "create-bulk-import",
            label: "批量创建",
            title: "批量创建同类任务",
            icon: <ListPlus size={14} />,
            disabled: readOnly || formBusy !== "",
            onSelect: () =>
              openBulkImportAt(node?.node_type === "group" ? node.node_id : null),
          },
        ],
      },
    ]);
  }

  function groupMenuContent(node: WorkbenchNode) {
    return treeMenuContent([
      {
        title: "新建",
        items: [
          {
            key: "node-group",
            label: "新建子目录",
            icon: <FolderPlus size={14} />,
            disabled: readOnly || formBusy !== "",
            onSelect: () => openGroupDialogAt(node.node_id),
          },
          {
            key: "node-task",
            label: "新建任务",
            icon: <FileText size={14} />,
            disabled: readOnly || formBusy !== "",
            onSelect: () => openTaskDialogAt(node.node_id),
          },
          {
            key: "node-bulk-import",
            label: "批量创建",
            title: "批量创建同类任务",
            icon: <ListPlus size={14} />,
            disabled: readOnly || formBusy !== "",
            onSelect: () => openBulkImportAt(node.node_id),
          },
        ],
      },
      {
        title: "查看",
        items: [
          {
            key: "toggle-subtree",
            label: collapsed.has(node.node_id) ? "展开子树" : "折叠子树",
            icon: collapsed.has(node.node_id) ? (
              <ChevronsUpDown size={14} />
            ) : (
              <ChevronsDownUp size={14} />
            ),
            onSelect: () => toggleGroupCollapsed(node.node_id),
          },
        ],
      },
      {
        title: "编辑",
        items: [
          {
            key: "group-rename",
            label: "重命名",
            icon: <Pencil size={14} />,
            disabled: readOnly,
            onSelect: () => openRenameDialog(node),
          },
          {
            key: "group-move",
            label: "移动到…",
            icon: <FolderInput size={14} />,
            disabled: readOnly,
            onSelect: () => openMoveDialog(node),
          },
          {
            key: "group-dissolve",
            label: "解散目录",
            icon: <Trash2 size={14} />,
            danger: true,
            disabled: readOnly,
            onSelect: () => openDissolveDialog(node),
          },
        ],
      },
      {
        title: "数据",
        items: subtreeHasTasks(node.node_id)
          ? [
              {
                key: "group-cleanup",
                label: "清理数据…",
                hint: "清理目录下全部任务的过程数据、结果或任务",
                icon: <Trash2 size={14} />,
                danger: true,
                disabled: readOnly,
                onSelect: () =>
                  setCleanupTarget({
                    kind: "group" as const,
                    nodeId: node.node_id,
                    name: node.name,
                  }),
              },
            ]
          : [],
      },
    ]);
  }

  function taskMenuContent(node: WorkbenchNode) {
    const run = node.current_run;
    const runState = run?.state ?? null;
    const actions = workbenchTreeActions(node);
    const build = node.build;
    const runItems: WorkbenchMenuItem[] = [
      {
        key: "task-detail",
        label: "打开任务详情",
        icon: <ExternalLink size={14} />,
        onSelect: () =>
          navigate(`/workbench/tasks/${encodeURIComponent(node.node_id)}`),
      },
    ];
    if (
      build &&
      (actions.buildActive || actions.buildCandidate || actions.buildFailed)
    ) {
      runItems.push({
        key: "view-build",
        label: actions.buildActive
          ? "查看接入构建"
          : actions.buildFailed
            ? "查看失败构建"
            : "查看候选规则",
        icon: <GitBranchPlus size={14} />,
        onSelect: () => navigate(`/builds/${encodeURIComponent(build.build_id)}`),
      });
    }
    if (run?.can_continue) {
      runItems.push({
        key: "continue",
        label: "续采此运行",
        icon: <Play size={14} />,
        disabled: readOnly,
        onSelect: () => openRunConfig(run.task_id),
      });
    }
    if (actions.canStart) {
      runItems.push({
        key: "start",
        label: !actions.ruleReady ? "接入并生成规则" : run ? "新建运行" : "开始采集",
        icon: !actions.ruleReady ? <GitBranchPlus size={14} /> : <Play size={14} />,
        disabled: readOnly,
        onSelect: () => void runNode(node),
      });
    }
    if (runState === "RUNNING" || runState === "QUEUED") {
      runItems.push({
        key: "pause",
        label: "暂停运行",
        icon: <Pause size={14} />,
        disabled: readOnly,
        onSelect: () => void controlTask(run!, "pause"),
      });
    }
    if (runState === "PAUSED") {
      runItems.push({
        key: "resume",
        label: "继续运行",
        icon: <Play size={14} />,
        disabled: readOnly,
        onSelect: () => void controlTask(run!, "resume"),
      });
    }
    if (run && isActiveState(runState)) {
      runItems.push({
        key: "cancel",
        label: "取消运行",
        icon: <X size={14} />,
        disabled: readOnly,
        onSelect: () => void controlTask(run, "cancel"),
      });
    }
    if (run) {
      runItems.push(
        {
          key: "run-config",
          label: "运行配置",
          icon: <SlidersHorizontal size={14} />,
          onSelect: () => {
            selectNode(node);
            setBottomTab("config");
            setBottomCollapsed(false);
          },
        },
        {
          key: "open-run",
          label: "打开运行详情",
          icon: <ExternalLink size={14} />,
          onSelect: () => navigate(`/tasks/${encodeURIComponent(run.task_id)}`),
        },
      );
    }
    const editItems: WorkbenchMenuItem[] = [
      {
        key: "task-edit",
        label: "编辑任务",
        icon: <Pencil size={14} />,
        disabled: readOnly,
        onSelect: () => openEditTask(node),
      },
      {
        key: "task-rename",
        label: "重命名",
        icon: <Pencil size={14} />,
        disabled: readOnly,
        onSelect: () => openRenameDialog(node),
      },
      {
        key: "task-move",
        label: "移动到…",
        icon: <FolderInput size={14} />,
        disabled: readOnly,
        onSelect: () => openMoveDialog(node),
      },
      {
        key: "task-clone",
        label: "克隆任务…",
        hint: "可复制规则和运行数据",
        icon: <Copy size={14} />,
        disabled: readOnly,
        onSelect: () => setCloneTarget({ nodeId: node.node_id, name: node.name }),
      },
      {
        key: "task-rule",
        label: "规则与修复…",
        icon: <ShieldCheck size={14} />,
        onSelect: () => setRuleDrawerNode(node),
      },
    ];
    const dataItems: WorkbenchMenuItem[] = [
      {
        key: "task-export",
        label: "导出任务结果",
        icon: <Download size={14} />,
        onSelect: () => {
          void exportWorkbenchTaskResult(node.node_id);
        },
      },
    ];
    if (run) {
      dataItems.push({
        key: "export-run",
        label: "导出本次运行",
        icon: <Download size={14} />,
        onSelect: () => {
          window.location.href = taskExportUrl(run.task_id);
        },
      });
    }
    dataItems.push({
      key: "task-delete",
      label: "清理数据…",
      icon: <Trash2 size={14} />,
      danger: true,
      hint: "清理过程数据、结果或删除任务",
      disabled: readOnly,
      onSelect: () =>
        setCleanupTarget({
          kind: "node",
          nodeId: node.node_id,
          name: node.name,
        }),
    });
    return treeMenuContent([
      { title: "运行", items: runItems },
      { title: "编辑", items: editItems },
      { title: "数据", items: dataItems },
    ]);
  }

  function recentMenuGroups(item: WorkbenchRecentItem): RowActionItem[][] {
    const active = isActiveState(item.state);
    const node = item.node_id ? nodesById.get(item.node_id) : undefined;
    const first: RowActionItem[] = [];

    if (item.state === "RUNNING" || item.state === "QUEUED") {
      first.push({
        key: "pause",
        label: "暂停运行",
        icon: <Pause size={14} />,
        disabled: readOnly,
        onSelect: () => void controlTask(item, "pause"),
      });
    }
    if (item.state === "PAUSED") {
      first.push({
        key: "resume",
        label: "继续运行",
        icon: <Play size={14} />,
        disabled: readOnly,
        onSelect: () => void controlTask(item, "resume"),
      });
    }
    if (active) {
      first.push({
        key: "cancel",
        label: "取消运行",
        icon: <X size={14} />,
        disabled: readOnly,
        onSelect: () => void controlTask(item, "cancel"),
      });
    }
    if (item.can_continue) {
      first.push({
        key: "continue",
        label: "续采此运行",
        hint: "保留已采数据",
        icon: <Play size={14} />,
        disabled: readOnly,
        onSelect: () => openRunConfig(item.task_id),
      });
    } else if (item.outcome === "PARTIAL" && item.counts.failed_products) {
      first.push({
        key: "failures",
        label: "查看失败项",
        icon: <ExternalLink size={14} />,
        onSelect: () =>
          navigate(
            `/tasks/${encodeURIComponent(item.task_id)}?items=failed#task-items`,
          ),
      });
    }
    if (node && !active) {
      const retry = item.outcome === "FAILED";
      first.push({
        key: retry ? "retry" : "start",
        label: "新建运行",
        hint: "按任务重新采集",
        icon: retry ? <RotateCcw size={14} /> : <Play size={14} />,
        disabled: readOnly,
        onSelect: () => void runNode(node),
      });
    }

    return [
      first,
      [
        {
          key: "run-config",
          label: "运行配置",
          icon: <SlidersHorizontal size={14} />,
          onSelect: () => {
            selectRecent(item);
            openRunConfig(item.task_id);
          },
        },
        ...(item.node_id
          ? [
              {
                key: "edit-definition",
                label: "编辑任务",
                icon: <Pencil size={14} />,
                disabled: readOnly,
                onSelect: () => {
                  const target = nodesById.get(item.node_id ?? "");
                  if (target) openEditTask(target);
                },
              },
              {
                key: "clone-definition",
                label: "克隆任务…",
                hint: "可复制规则和运行数据",
                icon: <Copy size={14} />,
                disabled: readOnly,
                onSelect: () => {
                  const target = nodesById.get(item.node_id ?? "");
                  if (target) {
                    setCloneTarget({
                      nodeId: target.node_id,
                      name: target.name,
                    });
                  }
                },
              },
            ]
          : [
              {
                key: "attach-run",
                label: "加入任务树",
                icon: <GitBranchPlus size={14} />,
                disabled: readOnly,
                onSelect: () => openAttachRun(item),
              },
            ]),
        {
          key: "export",
          label: "导出本次运行",
          icon: <Download size={14} />,
          onSelect: () => {
            window.location.href = taskExportUrl(item.task_id);
          },
        },
        {
          key: "detail",
          label: "打开运行详情",
          icon: <ExternalLink size={14} />,
          onSelect: () => navigate(`/tasks/${encodeURIComponent(item.task_id)}`),
        },
      ],
      [
        ...(item.can_dismiss
          ? [
              {
                key: "purge",
                label: "清理数据…",
                icon: <Trash2 size={14} />,
                hint: "可只清理过程数据",
                danger: true,
                disabled: readOnly,
                onSelect: () =>
                  setCleanupTarget({
                    kind: "run" as const,
                    taskId: item.task_id,
                    name: item.definition_name || item.site_key || item.task_id,
                  }),
              },
            ]
          : []),
        scope === "removed"
          ? {
              key: "restore",
              label: "恢复到最近列表",
              icon: <RotateCcw size={14} />,
              disabled: readOnly,
              onSelect: () => void restoreItem(item),
            }
          : {
              key: "dismiss",
              label: item.can_dismiss ? "从最近列表隐藏" : "结束后才能隐藏",
              icon: <X size={14} />,
              danger: item.can_dismiss,
              disabled: readOnly || !item.can_dismiss,
              onSelect: () => void dismissItem(item),
            },
      ],
    ].filter((group) => group.length > 0);
  }

  const standardRecentColumns: DataTableColumn<WorkbenchRecentItem>[] = [
    {
      key: "select",
      label: "选择",
      header: (
        <input
          type="checkbox"
          className="h-3.5 w-3.5 cursor-pointer accent-accent"
          checked={allVisibleSelected}
          aria-label="选择全部最近运行"
          onChange={toggleAllVisibleSelection}
          ref={(element) => {
            if (element) element.indeterminate = someVisibleSelected;
          }}
        />
      ),
      width: 48,
      resizable: false,
      sticky: "left",
      hideable: false,
      skeleton: false,
      headerClassName: "px-3",
      cellClassName: "px-3",
      cell: (item) => (
        <input
          type="checkbox"
          className="h-3.5 w-3.5 cursor-pointer accent-accent"
          checked={selectedTaskIds.has(item.task_id)}
          aria-label={`选择运行 ${item.task_id}`}
          onChange={() => toggleRunSelection(item.task_id)}
        />
      ),
    },
    {
      key: "status",
      header: "状态",
      label: "状态",
      width: 118,
      minWidth: 96,
      maxWidth: 220,
      hideable: true,
      sortable: true,
      sortValue: (item) => recentStatusLabel(item),
      cell: (item) => {
        const statusLabel = recentStatusLabel(item);
        const statusHint = recentStatusHint(item);
        return (
          <div className="flex items-center gap-1">
            <Badge tone={taskStatusTone(item.state, item.outcome)}>{statusLabel}</Badge>
            {statusHint ? (
              <InfoHint
                content={statusHint}
                label={`查看运行 ${item.task_id} 的${statusLabel}说明`}
              />
            ) : null}
          </div>
        );
      },
    },
    {
      key: "task",
      header: "任务 / 站点",
      compactHeader: "任务",
      label: "任务",
      width: 300,
      minWidth: 180,
      maxWidth: 720,
      hideable: false,
      sortable: true,
      sortValue: (item) =>
        (item.definition_name || item.site_key || item.task_id).toLocaleLowerCase(),
      cell: (item, { compact }) => {
        const title = item.definition_name || item.site_key || item.task_id;
        const location = item.path || (item.node_id ? "根目录" : "未加入任务树");
        return (
          <div className="min-w-0" title={`${title} · ${location} · ${item.task_id}`}>
            <div className="flex min-w-0 items-center gap-1.5">
              <span className="truncate font-semibold text-ink">{title}</span>
              <span className="shrink-0 rounded border border-line bg-surface-muted px-1 text-[10px] leading-4 text-ink-3">
                {definitionTag(item)}
              </span>
            </div>
            {compact ? null : (
              <p className="mt-0.5 truncate text-xs text-ink-3">
                {location} · {item.task_id}
              </p>
            )}
          </div>
        );
      },
    },
    {
      key: "proxy",
      header: "代理",
      compactHeader: "代理",
      label: "代理",
      width: 148,
      minWidth: 104,
      maxWidth: 260,
      hideable: true,
      sortable: true,
      sortValue: (item) => recentProxyLabel(item).toLocaleLowerCase(),
      cell: (item) => {
        const label = recentProxyLabel(item);
        const configured = Boolean(item.definition?.proxy);
        const title = configured
          ? `任务代理 ${label}`
          : item.definition
            ? "未配置代理，使用直连"
            : "运行未加入任务树，无法确定任务代理";
        return (
          <span
            className={cn(
              "block truncate text-xs",
              label === "直连" || label === "—" ? "text-ink-3" : "text-ink-2",
            )}
            title={title}
          >
            {label}
          </span>
        );
      },
    },
    {
      key: "progress",
      header: "进度",
      label: "进度",
      width: 150,
      minWidth: 120,
      maxWidth: 280,
      hideable: true,
      sortable: true,
      sortValue: (item) => progressFor(item).percent,
      cell: (item, { compact }) => {
        const progress = progressFor(item);
        const processed = formatNumber(progress.processed);
        const total = progress.total ? formatNumber(progress.total) : "—";
        // The bar carries the run's status colour so paused, failed and
        // finished runs read differently at a glance; the status badge
        // remains the text/icon source per the design system rules.
        const barTone = TREE_TONE_BG[taskStatusTone(item.state, item.outcome)];
        if (compact) {
          return (
            <div
              className="flex items-center gap-2"
              title={`进度 ${progress.percent}% · ${processed} / ${total}`}
            >
              <span className="h-1.5 min-w-0 flex-1 overflow-hidden rounded-full bg-surface-sunken">
                <span
                  className={cn("block h-full rounded-full", barTone)}
                  style={{ width: `${progress.percent}%` }}
                />
              </span>
              <span className="w-9 shrink-0 text-right text-xs tabular text-ink-3">
                {progress.percent}%
              </span>
            </div>
          );
        }
        return (
          <div>
            <div className="flex items-center gap-2">
              <span className="h-1.5 min-w-0 flex-1 overflow-hidden rounded-full bg-surface-sunken">
                <span
                  className={cn("block h-full rounded-full", barTone)}
                  style={{ width: `${progress.percent}%` }}
                />
              </span>
              <span className="w-9 shrink-0 text-right text-xs tabular text-ink-3">
                {progress.percent}%
              </span>
            </div>
            <p className="mt-1 text-xs tabular text-ink-3">
              {processed} / {total}
            </p>
          </div>
        );
      },
    },
    {
      key: "results",
      header: "有效 / 失败",
      compactHeader: "有效/失败",
      label: "有效 / 失败",
      width: 104,
      minWidth: 88,
      maxWidth: 200,
      align: "right",
      hideable: true,
      sortable: true,
      sortValue: (item) => Number(item.counts?.valid_products || 0),
      cell: (item, { compact }) => {
        const valid = Number(item.counts?.valid_products || 0);
        const failed = Number(item.counts?.failed_products || 0);
        const label = `有效 ${formatNumber(valid)}、失败 ${formatNumber(failed)}`;
        if (compact) {
          return (
            <span
              className="text-xs tabular whitespace-nowrap"
              title={label}
              aria-label={label}
            >
              <span className="font-medium text-ink">{formatNumber(valid)}</span>
              <span className="text-ink-3"> / {formatNumber(failed)}</span>
            </span>
          );
        }
        return (
          <div>
            <p className="text-sm font-medium tabular text-ink">
              {formatNumber(valid)}
            </p>
            <p className="text-xs text-ink-3">失败 {formatNumber(failed)}</p>
          </div>
        );
      },
    },
    {
      key: "requests",
      header: "请求",
      label: "请求",
      width: 96,
      minWidth: 76,
      maxWidth: 160,
      align: "right",
      hideable: true,
      sortable: true,
      sortValue: (item) => (item.requests?.available ? Number(item.requests.total) : 0),
      cell: (item, { compact }) => {
        const stats = item.requests;
        const total = stats?.available ? Number(stats.total) : null;
        const live = LIVE_RUN_STATES.has(item.state);
        const rate = live ? stats?.recent_per_minute : null;
        const title =
          total === null
            ? "旧运行没有请求记录"
            : `总请求 ${formatNumber(total)}${rate != null ? ` · 最近 ${formatRate(rate)} 请求/分钟` : ""}`;
        if (total === null) {
          return (
            <span className="text-xs text-ink-3" title={title}>
              —
            </span>
          );
        }
        if (compact) {
          return (
            <span
              className="text-xs tabular whitespace-nowrap text-ink-2"
              title={title}
            >
              {formatNumber(total)}
              {rate != null ? (
                <span className="text-ink-3"> · {formatRate(rate)}/分</span>
              ) : null}
            </span>
          );
        }
        return (
          <div title={title}>
            <p className="text-sm font-medium tabular text-ink">
              {formatNumber(total)}
            </p>
            <p className="text-xs tabular text-ink-3">
              {rate != null ? `${formatRate(rate)}/分` : "请求"}
            </p>
          </div>
        );
      },
    },
    {
      key: "started",
      header: "启动",
      label: "启动",
      width: 100,
      minWidth: 84,
      maxWidth: 180,
      hideable: true,
      sortable: true,
      sortValue: (item) => item.started_at || item.created_at,
      cell: (item, { compact }) => {
        const live =
          item.state === "RUNNING" ||
          item.state === "PAUSING" ||
          item.state === "CANCELLING";
        const startedAt = item.started_at || item.created_at;
        const started = compactTime(startedAt);
        const full = formatTime(startedAt);
        if (compact) {
          return (
            <span className="text-xs tabular whitespace-nowrap text-ink-2" title={full}>
              {started}
            </span>
          );
        }
        return (
          <div className="text-xs text-ink-3" title={full}>
            <p className="tabular text-ink-2">{started}</p>
            <p className="tabular">
              {elapsedLabel(
                startedAt,
                live ? null : item.finished_at || item.updated_at,
              )}
            </p>
          </div>
        );
      },
    },
    {
      key: "actions",
      label: "操作",
      header: <span className="sr-only">操作</span>,
      width: 104,
      resizable: false,
      sticky: "right",
      hideable: false,
      align: "right",
      headerClassName: "px-2",
      cellClassName: "px-2",
      skeleton: false,
      cell: (item) => {
        const busy = recentRowBusy(item);
        const rowMenuGroups = recentMenuGroups(item);
        return (
          <div className="flex items-center justify-end gap-0.5">
            {item.state === "RUNNING" ? (
              <Button
                size="sm"
                variant="ghost"
                className="h-7 w-7 px-0"
                aria-label={`暂停 ${item.task_id}`}
                title="暂停"
                disabled={readOnly || busy}
                onClick={() => void controlTask(item, "pause")}
              >
                <Pause size={14} aria-hidden="true" />
              </Button>
            ) : item.state === "PAUSED" ? (
              <Button
                size="sm"
                variant="ghost"
                className="h-7 w-7 px-0"
                aria-label={`继续 ${item.task_id}`}
                title="继续"
                disabled={readOnly || busy}
                onClick={() => void controlTask(item, "resume")}
              >
                <Play size={14} aria-hidden="true" />
              </Button>
            ) : item.state === "QUEUED" ? (
              <Button
                size="sm"
                variant="ghost"
                className="h-7 w-7 px-0"
                aria-label={`取消 ${item.task_id}`}
                title="取消运行"
                disabled={readOnly || busy}
                onClick={() => void controlTask(item, "cancel")}
              >
                <X size={14} aria-hidden="true" />
              </Button>
            ) : item.can_continue ? (
              <Button
                size="sm"
                variant="ghost"
                disabled={readOnly || busy}
                aria-label={`续采此运行 ${item.task_id}`}
                onClick={() => openRunConfig(item.task_id)}
              >
                <Play size={14} aria-hidden="true" />
                续采
              </Button>
            ) : item.outcome === "FAILED" && item.node_id ? (
              <Button
                size="sm"
                variant="ghost"
                className="h-7 w-7 px-0"
                aria-label={`再次采集 ${item.task_id}`}
                title="按任务新建一次运行"
                disabled={readOnly || busy}
                onClick={() => {
                  const node = nodes.find(
                    (candidate) => candidate.node_id === item.node_id,
                  );
                  if (node) void runNode(node);
                }}
              >
                <RotateCcw size={14} aria-hidden="true" />
              </Button>
            ) : (
              <a
                className="inline-flex h-7 w-7 items-center justify-center rounded-control text-ink-2 hover:bg-surface-muted"
                href={taskExportUrl(item.task_id)}
                aria-label={`导出 ${item.task_id}`}
                title="导出当前运行结果"
              >
                <Download size={14} aria-hidden="true" />
              </a>
            )}
            <RowActionsMenu
              label={`更多 ${item.task_id} 操作`}
              groups={rowMenuGroups}
              busy={busy}
              trigger={
                <button
                  type="button"
                  className="flex h-7 w-7 items-center justify-center rounded-control text-ink-3 transition-colors hover:bg-surface-muted hover:text-ink data-[state=open]:bg-surface-muted data-[state=open]:text-ink disabled:pointer-events-none disabled:opacity-40"
                  aria-label={`更多 ${item.task_id} 操作`}
                  title="更多操作"
                >
                  <MoreHorizontal size={15} aria-hidden="true" />
                </button>
              }
            />
          </div>
        );
      },
    },
  ];

  function recentColumn(key: string): DataTableColumn<WorkbenchRecentItem> {
    const column = standardRecentColumns.find((item) => item.key === key);
    if (!column) throw new Error(`unknown recent column: ${key}`);
    return column;
  }

  const fieldTaskColumn: DataTableColumn<WorkbenchRecentItem> = {
    key: "task",
    header: "任务",
    label: "任务",
    width: 220,
    minWidth: 140,
    maxWidth: 420,
    hideable: false,
    sortable: true,
    sortValue: (item) =>
      (item.definition_name || item.site_key || item.task_id).toLocaleLowerCase(),
    cell: (item) => {
      const title = item.definition_name || item.site_key || item.task_id;
      return (
        <span
          className="block truncate font-semibold text-ink"
          title={`${title} · ${item.task_id}`}
        >
          {title}
        </span>
      );
    },
  };
  const fieldModeColumn: DataTableColumn<WorkbenchRecentItem> = {
    key: "mode",
    header: "模式",
    label: "模式",
    width: 88,
    minWidth: 70,
    maxWidth: 140,
    hideable: true,
    sortable: true,
    sortValue: (item) => definitionTag(item),
    cell: (item) => (
      <span className="whitespace-nowrap text-xs text-ink-3">
        {definitionTag(item)}
      </span>
    ),
  };
  const fieldLocationColumn: DataTableColumn<WorkbenchRecentItem> = {
    key: "location",
    header: "目录",
    label: "目录",
    width: 160,
    minWidth: 100,
    maxWidth: 280,
    hideable: true,
    sortable: true,
    sortValue: (item) =>
      (item.path || (item.node_id ? "根目录" : "未加入任务树")).toLocaleLowerCase(),
    cell: (item) => {
      const location = item.path || (item.node_id ? "根目录" : "未加入任务树");
      return (
        <span className="block truncate text-xs text-ink-3" title={location}>
          {location}
        </span>
      );
    },
  };
  const fieldProxyColumn: DataTableColumn<WorkbenchRecentItem> = {
    key: "proxy",
    header: "代理",
    label: "代理",
    width: 148,
    minWidth: 104,
    maxWidth: 260,
    hideable: true,
    sortable: true,
    sortValue: (item) => recentProxyLabel(item).toLocaleLowerCase(),
    cell: (item) => {
      const label = recentProxyLabel(item);
      return (
        <span
          className={cn(
            "block truncate text-xs",
            label === "直连" || label === "—" ? "text-ink-3" : "text-ink-2",
          )}
          title={label}
        >
          {label}
        </span>
      );
    },
  };
  const fieldRunColumn: DataTableColumn<WorkbenchRecentItem> = {
    key: "run",
    header: "运行",
    label: "运行",
    width: 150,
    minWidth: 110,
    maxWidth: 240,
    hideable: true,
    sortable: true,
    sortValue: (item) => item.task_id,
    cell: (item) => (
      <span
        className="block truncate font-mono text-[11px] text-ink-3"
        title={item.task_id}
      >
        {item.task_id}
      </span>
    ),
  };
  const fieldProcessedColumn: DataTableColumn<WorkbenchRecentItem> = {
    key: "processed",
    header: "已处理",
    label: "已处理",
    width: 84,
    minWidth: 68,
    maxWidth: 160,
    align: "right",
    hideable: true,
    sortable: true,
    sortValue: (item) => progressFor(item).processed,
    cell: (item) => (
      <span className="text-sm tabular text-ink">
        {formatNumber(progressFor(item).processed)}
      </span>
    ),
  };
  const fieldCandidatesColumn: DataTableColumn<WorkbenchRecentItem> = {
    key: "candidates",
    header: "候选",
    label: "候选",
    width: 84,
    minWidth: 68,
    maxWidth: 160,
    align: "right",
    hideable: true,
    sortable: true,
    sortValue: (item) => progressFor(item).total,
    cell: (item) => {
      const total = progressFor(item).total;
      return (
        <span className="text-sm tabular text-ink-2">
          {total ? formatNumber(total) : "—"}
        </span>
      );
    },
  };
  const fieldValidColumn: DataTableColumn<WorkbenchRecentItem> = {
    key: "valid",
    header: "有效",
    label: "有效",
    width: 76,
    minWidth: 60,
    maxWidth: 140,
    align: "right",
    hideable: true,
    sortable: true,
    sortValue: (item) => Number(item.counts?.valid_products || 0),
    cell: (item) => {
      const valid = Number(item.counts?.valid_products || 0);
      const failed = Number(item.counts?.failed_products || 0);
      if (taskResultsUnavailable(item)) {
        return (
          <span
            className="text-sm text-ink-3"
            title={`清理前：有效 ${formatNumber(valid)}，失败 ${formatNumber(failed)}`}
          >
            已清理
          </span>
        );
      }
      return (
        <span className="text-sm font-medium tabular text-ink">
          {formatNumber(valid)}
        </span>
      );
    },
  };
  const fieldFailedColumn: DataTableColumn<WorkbenchRecentItem> = {
    key: "failed",
    header: "失败",
    label: "失败",
    width: 76,
    minWidth: 60,
    maxWidth: 140,
    align: "right",
    hideable: true,
    sortable: true,
    sortValue: (item) => Number(item.counts?.failed_products || 0),
    cell: (item) => {
      if (taskResultsUnavailable(item)) {
        return <span className="text-sm text-ink-3">—</span>;
      }
      const failed = Number(item.counts?.failed_products || 0);
      return (
        <span
          className={cn(
            "text-sm tabular",
            failed > 0 ? "font-medium text-warning" : "text-ink-3",
          )}
        >
          {formatNumber(failed)}
        </span>
      );
    },
  };
  const fieldRequestsColumn: DataTableColumn<WorkbenchRecentItem> = {
    key: "requests",
    header: "请求",
    label: "请求",
    width: 96,
    minWidth: 76,
    maxWidth: 160,
    align: "right",
    hideable: true,
    sortable: true,
    sortValue: (item) => (item.requests?.available ? Number(item.requests.total) : 0),
    cell: (item) => {
      const stats = item.requests;
      const total = stats?.available ? Number(stats.total) : null;
      const rate = LIVE_RUN_STATES.has(item.state) ? stats?.recent_per_minute : null;
      if (total === null) {
        return (
          <span className="text-sm text-ink-3" title="旧运行没有请求记录">
            —
          </span>
        );
      }
      return (
        <span
          className="text-sm tabular whitespace-nowrap text-ink-2"
          title={`总请求 ${formatNumber(total)}${rate != null ? ` · 最近 ${formatRate(rate)} 请求/分钟` : ""}`}
        >
          {formatNumber(total)}
          {rate != null ? (
            <span className="text-ink-3"> · {formatRate(rate)}/分</span>
          ) : null}
        </span>
      );
    },
  };
  const fieldElapsedColumn: DataTableColumn<WorkbenchRecentItem> = {
    key: "elapsed",
    header: "用时",
    label: "用时",
    width: 88,
    minWidth: 72,
    maxWidth: 160,
    align: "right",
    hideable: true,
    sortable: true,
    sortValue: (item) => {
      const start = item.started_at || item.created_at;
      if (!start) return 0;
      const startMs = Date.parse(start);
      const endMs = Date.parse(item.finished_at || item.updated_at || start);
      if (!Number.isFinite(startMs) || !Number.isFinite(endMs)) return 0;
      return Math.max(0, Math.floor((endMs - startMs) / 1000));
    },
    cell: (item) => {
      const live =
        item.state === "RUNNING" ||
        item.state === "PAUSING" ||
        item.state === "CANCELLING";
      return (
        <span className="text-xs tabular whitespace-nowrap text-ink-3">
          {elapsedLabel(
            item.started_at || item.created_at,
            live ? null : item.finished_at || item.updated_at,
          )}
        </span>
      );
    },
  };

  const fieldRecentColumns: DataTableColumn<WorkbenchRecentItem>[] = [
    recentColumn("select"),
    recentColumn("status"),
    fieldTaskColumn,
    fieldModeColumn,
    fieldLocationColumn,
    fieldProxyColumn,
    fieldRunColumn,
    recentColumn("progress"),
    fieldProcessedColumn,
    fieldCandidatesColumn,
    fieldValidColumn,
    fieldFailedColumn,
    fieldRequestsColumn,
    recentColumn("started"),
    fieldElapsedColumn,
    recentColumn("actions"),
  ];

  const [recentView, setRecentView] = useState<RecentView>(readRecentView);
  const standardRecentTable = useTablePreferences({
    tableKey: "workbench-recent",
    columns: standardRecentColumns,
    defaultDensity: "default",
  });
  const fieldRecentTable = useTablePreferences({
    tableKey: "workbench-recent-fields",
    columns: fieldRecentColumns,
    defaultDensity: "compact",
  });
  const recentTable = recentView === "fields" ? fieldRecentTable : standardRecentTable;
  const recentSort = recentTable.sort;
  const recentSortColumn = recentSort
    ? recentTable.allColumns.find((column) => column.key === recentSort.key)
    : undefined;
  const recentSortBadge = recentSort
    ? `${recentSortColumn?.label ?? "自定义"} ${
        recentSort.direction === "asc" ? "↑" : "↓"
      }`
    : "按启动时间";

  function changeRecentView(next: RecentView) {
    setRecentView(next);
    try {
      localStorage.setItem(RECENT_VIEW_KEY, next);
    } catch {
      // The in-memory view still works when storage is unavailable.
    }
    standardRecentTable.setSort(null);
    fieldRecentTable.setSort(null);
  }

  function renderNode(
    node: WorkbenchNode,
    depth: number,
    onNavigate?: (event: ReactKeyboardEvent<HTMLButtonElement>) => void,
  ): ReactNode {
    if (visibleNodeIds && !visibleNodeIds.has(node.node_id)) return null;
    const childNodes = children.get(node.node_id) ?? [];
    const isGroup = node.node_type === "group";
    const open = searchNeedle ? true : !collapsed.has(node.node_id);
    const selected = selectedNodeId === node.node_id;
    const subtreeTaskIds = isGroup ? taskNodeIdsUnder(node.node_id) : [];
    const checked =
      treeSelectionMode &&
      (isGroup
        ? subtreeTaskIds.length > 0 &&
          subtreeTaskIds.every((id) => selectedNodeIds.has(id))
        : selectedNodeIds.has(node.node_id));
    const indeterminate =
      treeSelectionMode &&
      isGroup &&
      !checked &&
      subtreeTaskIds.some((id) => selectedNodeIds.has(id));
    const summary = isGroup
      ? null
      : (treeSummaries.get(node.node_id) ?? workbenchTreeSummary(node));
    const actions = workbenchTreeActions(node);
    const run = node.current_run;
    const definition = node.definition;
    const domain = definition?.domain?.trim() ?? "";
    const showDomain =
      Boolean(domain) && !node.name.toLowerCase().includes(domain.toLowerCase());
    const modeLabel = definition?.collection_mode === "sample" ? "试采" : "正式";
    const compact = treeDensity === "compact";
    const groupTaskCount = node.task_count ?? 0;
    const groupRunning = node.running_count ?? 0;
    const groupAttentionCount = groupAttention.get(node.node_id) ?? 0;
    const infoBits = [
      paths.get(node.node_id) ?? node.name,
      isGroup
        ? `${groupTaskCount} 个任务${
            groupRunning ? ` · ${groupRunning} 个运行中` : ""
          }${groupAttentionCount ? ` · ${groupAttentionCount} 个需关注` : ""}`
        : `${modeLabel} · ${node.run_count ?? 0} 次运行`,
      definition?.rule_version
        ? `规则 v${definition.rule_version}`
        : isGroup
          ? ""
          : "无规则",
      ...(summary ? [summary.detail, ...summary.flags.map((flag) => flag.label)] : []),
    ].filter((part): part is string => Boolean(part));
    const metaEntries: Array<{ key: string; content: ReactNode }> = [];
    if (summary) {
      if (showDomain) {
        metaEntries.push({
          key: "domain",
          content: (
            <span
              className="max-w-[58%] shrink-0 truncate font-mono text-[9.5px]"
              title={domain}
            >
              {domain}
            </span>
          ),
        });
      }
      for (const flag of summary.flags) {
        metaEntries.push({
          key: `flag-${flag.key}`,
          content: (
            <span className={cn("shrink-0 font-medium", TREE_TONE_TEXT[flag.tone])}>
              {flag.label}
            </span>
          ),
        });
      }
      if (summary.detail) {
        metaEntries.push({
          key: "detail",
          content: (
            <span className="min-w-0 flex-1 truncate" title={summary.detail}>
              {summary.detail}
            </span>
          ),
        });
      }
    }
    const dropPosition =
      dropTarget !== "root" && dropTarget?.nodeId === node.node_id
        ? dropTarget.position
        : null;
    return (
      <div key={node.node_id} data-tree-node-id={node.node_id}>
        <div
          data-tree-row
          draggable={!readOnly && !treeSelectionMode}
          onDragStart={(event) => handleTreeDragStart(event, node)}
          onDragEnd={handleTreeDragEnd}
          onDragOver={(event) => handleNodeDragOver(event, node)}
          onDragLeave={(event) => handleNodeDragLeave(event, node)}
          onDrop={(event) => handleNodeDrop(event, node)}
          onContextMenu={(event) => {
            if (!treeSelectionMode) openNodeMenu(event, node);
          }}
          className={cn(
            "group relative flex min-w-0 items-center rounded-control pr-0.5",
            isGroup && "gap-[3px]",
            isGroup
              ? compact
                ? "h-[25px]"
                : "h-[29px]"
              : compact
                ? "h-[27px]"
                : summary?.showProgress
                  ? "min-h-[47px] pb-[3px]"
                  : "min-h-[47px]",
            selected || (treeSelectionMode && checked)
              ? "bg-accent-soft"
              : "hover:bg-surface-muted",
            draggedNodeId === node.node_id && "opacity-50",
            dropPosition === "inside" && "bg-accent-soft ring-1 ring-accent ring-inset",
            dropPosition === "before" && "shadow-[inset_0_2px_0_var(--color-accent)]",
            dropPosition === "after" && "shadow-[inset_0_-2px_0_var(--color-accent)]",
          )}
          style={{ paddingLeft: 2 + depth * 14 }}
        >
          {selected ? (
            <span
              aria-hidden="true"
              className={cn(
                "pointer-events-none absolute left-0 w-0.5 rounded-[2px] bg-accent",
                compact ? "inset-y-1" : "inset-y-1.5",
              )}
            />
          ) : null}
          {treeSelectionMode ? (
            <input
              type="checkbox"
              className="ml-1 h-3.5 w-3.5 shrink-0 cursor-pointer accent-accent"
              aria-label={
                isGroup ? `选择 ${node.name} 下全部任务` : `选择任务 ${node.name}`
              }
              checked={checked}
              onChange={() => {
                if (isGroup) toggleSubtreeSelection(node.node_id);
                else toggleNodeSelection(node.node_id);
              }}
              ref={(element) => {
                if (element) element.indeterminate = indeterminate;
              }}
            />
          ) : null}
          {depth > 0
            ? Array.from({ length: depth }, (_, index) => (
                <span
                  key={`guide-${index}`}
                  aria-hidden="true"
                  className="pointer-events-none absolute inset-y-0 border-l border-dashed border-line-strong/70"
                  style={{ left: 11 + index * 14 }}
                />
              ))
            : null}
          {isGroup ? (
            <button
              type="button"
              className="flex h-6 w-[18px] shrink-0 items-center justify-center rounded-control text-ink-3 hover:text-ink disabled:opacity-40"
              aria-label={open ? "收起目录" : "展开目录"}
              aria-expanded={open}
              onClick={() => {
                toggleGroupCollapsed(node.node_id);
              }}
              disabled={childNodes.length === 0}
            >
              {childNodes.length ? (
                open ? (
                  <ChevronDown size={13} aria-hidden="true" />
                ) : (
                  <ChevronRight size={13} aria-hidden="true" />
                )
              ) : (
                <span className="h-1 w-1 rounded-full bg-line-strong" />
              )}
            </button>
          ) : null}
          <button
            type="button"
            data-tree-select
            onKeyDown={onNavigate}
            className={cn(
              "flex min-w-0 flex-1 text-left",
              isGroup
                ? "h-[26px] items-center gap-[5px] p-0"
                : compact
                  ? "items-center gap-1.5 py-0.5 pr-[48px]"
                  : "items-start py-[3px]",
            )}
            onClick={() => {
              if (treeSelectionMode) {
                if (isGroup) toggleSubtreeSelection(node.node_id);
                else toggleNodeSelection(node.node_id);
              } else {
                selectNode(node);
              }
            }}
            onDoubleClick={() => {
              if (!treeSelectionMode) openNodeDetail(node);
            }}
            title={`${infoBits.join(" · ")}${
              treeSelectionMode
                ? isGroup
                  ? " · 点击选择整棵子树"
                  : " · 点击切换选择"
                : isGroup
                  ? " · 双击展开或收起"
                  : " · 双击打开任务详情"
            }`}
          >
            {isGroup ? (
              <>
                <Folder
                  size={14}
                  className={cn("shrink-0", selected ? "text-accent" : "text-ink-3")}
                  aria-hidden="true"
                />
                <span
                  className={cn(
                    "truncate font-semibold tracking-[0.005em]",
                    compact ? "text-[11.5px]" : "text-[12px]",
                    selected ? "text-accent" : "text-ink-2",
                  )}
                >
                  {node.name}
                </span>
                <span
                  className={cn(
                    "ml-auto flex shrink-0 items-center gap-1.5 pl-[3px] text-ink-3",
                    compact ? "text-[9px]" : "text-[10px]",
                  )}
                >
                  <span className="tabular" title={`${groupTaskCount} 个任务`}>
                    {groupTaskCount ? `${groupTaskCount} 任务` : "空目录"}
                  </span>
                  {groupRunning ? (
                    <span
                      className="inline-flex items-center gap-0.5 text-info"
                      title={`${groupRunning} 个任务运行中`}
                    >
                      <Activity size={10} aria-hidden="true" />
                      <span className="tabular">{groupRunning} 运行</span>
                    </span>
                  ) : null}
                  {groupAttentionCount ? (
                    <span
                      className="inline-flex items-center gap-0.5 text-warning"
                      title={`${groupAttentionCount} 个任务需关注`}
                    >
                      <CircleAlert size={10} aria-hidden="true" />
                      <span className="tabular">{groupAttentionCount} 关注</span>
                    </span>
                  ) : null}
                </span>
              </>
            ) : summary ? (
              <>
                {!compact ? (
                  <span aria-hidden="true" className="w-[18px] shrink-0" />
                ) : null}
                <span
                  className={cn(
                    "flex shrink-0 items-center justify-center",
                    compact ? "w-[14px]" : "w-[18px] pt-px",
                  )}
                >
                  {summary.status.icon}
                </span>
                <span
                  className={cn(
                    "flex min-w-0 flex-1",
                    compact ? "flex-row items-center gap-1.5" : "flex-col gap-0.5 pl-1",
                  )}
                >
                  {compact ? (
                    <>
                      <span className="min-w-0 flex-1 truncate text-[11.5px] font-medium">
                        {node.name}
                      </span>
                      <span
                        className={cn(
                          "shrink-0 whitespace-nowrap text-[9px] font-semibold",
                          TREE_TONE_TEXT[summary.status.tone],
                        )}
                      >
                        <span
                          aria-hidden="true"
                          className={cn(
                            "mr-1 inline-block h-1 w-1 rounded-full align-middle",
                            TREE_TONE_BG[summary.status.tone],
                            run?.state === "RUNNING" && "animate-pulse",
                          )}
                        />
                        {summary.status.label}
                      </span>
                      <span
                        className="w-[38px] shrink-0 overflow-hidden text-right font-mono text-[9px] text-ink-2 tabular"
                        title={summary.volumeTitle}
                      >
                        {summary.volume == null ? "—" : formatNumber(summary.volume)}
                      </span>
                    </>
                  ) : (
                    <>
                      <span className="flex min-w-0 items-center pr-[46px]">
                        <span className="truncate text-[12.5px] font-semibold leading-[1.35]">
                          {node.name}
                        </span>
                      </span>
                      <span className="flex min-w-0 items-center gap-1.5 pr-[5px] text-[10px] leading-[1.3] text-ink-3">
                        <span className="flex min-w-0 flex-1 items-center gap-1 overflow-hidden">
                          {metaEntries.map((entry, index) => (
                            <Fragment key={entry.key}>
                              {index > 0 ? (
                                <span
                                  aria-hidden="true"
                                  className="shrink-0 text-line-strong"
                                >
                                  ·
                                </span>
                              ) : null}
                              {entry.content}
                            </Fragment>
                          ))}
                        </span>
                        <span
                          className={cn(
                            "flex shrink-0 items-center gap-1 whitespace-nowrap",
                            TREE_TONE_TEXT[summary.status.tone],
                          )}
                        >
                          <span
                            aria-hidden="true"
                            className={cn(
                              "h-1 w-1 shrink-0 rounded-full",
                              TREE_TONE_BG[summary.status.tone],
                              run?.state === "RUNNING" && "animate-pulse",
                            )}
                          />
                          <span className="text-[11px] font-semibold leading-[1.2]">
                            {summary.status.label}
                          </span>
                          {summary.sub ? (
                            <span className="text-[10px] font-normal leading-[1.2] text-ink-3 tabular">
                              {summary.sub}
                            </span>
                          ) : null}
                        </span>
                      </span>
                    </>
                  )}
                </span>
              </>
            ) : null}
          </button>
          {isGroup ? (
            <>
              {!treeSelectionMode ? (
                <button
                  type="button"
                  className="flex h-[21px] w-[21px] shrink-0 items-center justify-center rounded-control text-ink-3 opacity-0 transition-opacity hover:bg-surface-sunken hover:text-ink focus-visible:opacity-100 group-hover:opacity-100 group-focus-within:opacity-100"
                  aria-label={`${node.name} 操作`}
                  title="更多操作"
                  onClick={(event) => {
                    event.stopPropagation();
                    setSelectedNodeId(node.node_id);
                    const rect = event.currentTarget.getBoundingClientRect();
                    setTreeMenu({
                      x: rect.right - 12,
                      y: rect.bottom + 2,
                      kind: "row",
                      node,
                    });
                  }}
                >
                  <MoreHorizontal size={13} aria-hidden="true" />
                </button>
              ) : null}
            </>
          ) : null}
          {!isGroup && !treeSelectionMode ? (
            <span
              className={cn(
                "absolute right-0.5 flex h-[22px] w-[44px] items-center justify-end transition-opacity",
                compact
                  ? "top-0.5 opacity-0 group-focus-within:opacity-100 group-hover:opacity-100"
                  : "top-1 opacity-35 group-focus-within:opacity-100 group-hover:opacity-100 max-sm:opacity-100",
                selected && "opacity-100",
              )}
            >
              {node.build &&
              (actions.buildActive || actions.buildCandidate || actions.buildFailed) ? (
                <Link
                  to={`/builds/${encodeURIComponent(node.build.build_id)}`}
                  className={cn(
                    "flex h-[22px] w-[22px] shrink-0 items-center justify-center rounded-control hover:bg-surface-muted",
                    actions.buildFailed
                      ? "text-danger hover:text-danger"
                      : "text-ink-3 hover:text-accent",
                  )}
                  aria-label={`查看「${node.name}」的构建`}
                  title={
                    actions.buildActive
                      ? "接入构建进行中"
                      : actions.buildFailed
                        ? "构建失败；打开构建详情继续原会话或重新构建"
                        : "构建已完成，待激活规则"
                  }
                >
                  <GitBranchPlus size={12} aria-hidden="true" />
                </Link>
              ) : actions.canStart ? (
                <button
                  type="button"
                  className={cn(
                    "flex h-[22px] w-[22px] shrink-0 items-center justify-center rounded-control text-ink-3 transition-opacity hover:bg-surface-muted hover:text-accent",
                    compact
                      ? "opacity-0 group-hover:opacity-100"
                      : "opacity-0 group-focus-within:opacity-100 group-hover:opacity-100",
                    selected && "opacity-100",
                  )}
                  aria-label={
                    !actions.ruleReady
                      ? `接入并生成规则 ${node.name}`
                      : `${run?.can_continue ? "续采" : run ? "新建运行" : "启动"} ${node.name}`
                  }
                  title={
                    !actions.ruleReady
                      ? "接入并生成该任务自己的规则"
                      : run?.can_continue
                        ? "续采此运行"
                        : run
                          ? "新建运行"
                          : "开始采集"
                  }
                  disabled={readOnly || actionBusy === `start:${node.node_id}`}
                  onClick={() => {
                    if (run?.can_continue) openRunConfig(run.task_id);
                    else void runNode(node);
                  }}
                >
                  {!actions.ruleReady ? (
                    <GitBranchPlus size={12} aria-hidden="true" />
                  ) : (
                    <Play size={12} aria-hidden="true" />
                  )}
                </button>
              ) : null}
              <button
                type="button"
                className="flex h-[22px] w-[22px] shrink-0 items-center justify-center rounded-control text-ink-3 transition-opacity hover:bg-surface-muted hover:text-ink"
                aria-label={`${node.name} 操作`}
                title="更多操作"
                onClick={(event) => {
                  event.stopPropagation();
                  setSelectedNodeId(node.node_id);
                  setSelectedTaskId(run?.task_id ?? null);
                  const rect = event.currentTarget.getBoundingClientRect();
                  setTreeMenu({
                    x: rect.right - 12,
                    y: rect.bottom + 2,
                    kind: "row",
                    node,
                  });
                }}
              >
                <MoreHorizontal size={12} aria-hidden="true" />
              </button>
            </span>
          ) : null}
          {summary?.showProgress && !compact ? (
            <span
              aria-hidden="true"
              className="pointer-events-none absolute bottom-0.5 h-0.5 overflow-hidden rounded-full bg-surface-sunken"
              style={{ left: 2 + depth * 14 + 40, right: 6 }}
            >
              <span
                className={cn(
                  "block h-full rounded-full",
                  TREE_TONE_BG[summary.status.tone],
                )}
                style={{ width: `${summary.percent ?? 0}%` }}
              />
            </span>
          ) : null}
        </div>
        {!onNavigate && isGroup && open && childNodes.length ? (
          <div role="group">
            {childNodes.map((child) => renderNode(child, depth + 1))}
          </div>
        ) : null}
      </div>
    );
  }

  const rootNodes = children.get(null) ?? [];
  const headerCreateParent = autoSelectionIsCurrent()
    ? null
    : selectedNode?.node_type === "group"
      ? selectedNode
      : selectedNode?.parent_id
        ? (nodesById.get(selectedNode.parent_id) ?? null)
        : null;
  const matchingTaskCount = visibleNodeIds
    ? nodes.filter(
        (node) => node.node_type === "task" && visibleNodeIds.has(node.node_id),
      ).length
    : taskNodeCount;
  const treeError = treeQuery.isError ? errorText(treeQuery.error) : "";
  const recentError = recentQuery.isError ? errorText(recentQuery.error) : "";
  const taskDataItems: TaskItem[] = realtimeData.items;
  const selectedLabel = selectedTaskId
    ? selectedRecent?.definition_name || selectedNode?.name || `运行 ${selectedTaskId}`
    : (selectedNode?.name ?? "");
  const selectedDefinition =
    selectedRecent?.definition ?? selectedNode?.definition ?? null;
  const selectedPath =
    selectedRecent?.path ??
    selectedNode?.path ??
    (selectedRecent?.node_id || selectedNode ? "根目录" : "未加入任务树");
  const detailCounts =
    selectedRecent?.counts ?? selectedNode?.current_run?.counts ?? {};
  const selectedValidCount = Number(detailCounts.valid_products || 0);
  const selectedFailedCount = Number(detailCounts.failed_products || 0);
  const selectedValidity = dataValidityCopy(selectedNode?.data_validity);
  const selectedRequestTotal = recentRequestCount(selectedRecent);
  const selectedRequestRate = recentRequestRate(selectedRecent);
  const selectedLive = Boolean(selectedState && LIVE_RUN_STATES.has(selectedState));
  const selectedProxy = proxyLabel(
    selectedDefinition?.proxy || selectedRecent?.definition?.proxy,
  );

  const treeMenuSections = treeMenu
    ? treeMenu.kind === "create"
      ? createMenuContent(treeMenu.node)
      : treeMenu.node?.node_type === "group"
        ? groupMenuContent(treeMenu.node)
        : treeMenu.node
          ? taskMenuContent(treeMenu.node)
          : { groups: [], titles: [] }
    : { groups: [], titles: [] };

  return (
    <div className="flex min-h-[calc(100vh-3.5rem)] flex-col xl:h-[calc(100vh-3.5rem)]">
      {readOnly ? (
        <p className="border-b border-line bg-info-soft px-2.5 py-1.5 text-xs text-info">
          只读预览：只能查看任务目录、最近运行和运行事件；新建、开始采集、控制和隐藏入口已禁用。
        </p>
      ) : null}

      <div
        className="flex min-h-0 flex-1 flex-col xl:flex-row"
        style={{ "--tree-width": `${treeWidth}px` } as CSSProperties}
      >
        <aside
          id="workbench-tree-panel"
          className={cn(
            "flex max-h-[46vh] w-full shrink-0 flex-col border-b border-line bg-surface xl:max-h-none xl:min-h-0 xl:w-[var(--tree-width)] xl:border-b-0",
            treeCollapsed && "xl:hidden",
          )}
          aria-label="任务目录"
        >
          <div className="border-b border-line bg-surface-muted">
            <div className="flex min-w-0 items-center gap-1.5 px-2 pb-1.5 pt-[7px]">
              <div className="flex min-w-0 items-center gap-1.5">
                <h2 className="truncate text-[13px] font-semibold tracking-[0.01em] text-ink">
                  任务目录
                </h2>
                <span
                  className="inline-flex h-[17px] shrink-0 items-center rounded-full border border-line bg-surface px-1.5 text-[10px] font-medium text-ink-3 tabular"
                  title={`${taskNodeCount} 个任务 · ${groupIds.length} 个目录`}
                >
                  {taskNodeCount}
                </span>
              </div>
              <div className="ml-auto flex shrink-0 items-center gap-0.5">
                <Button
                  size="sm"
                  variant="primary"
                  className="h-[25px] gap-1 px-[7px] text-[10px]"
                  onClick={(event) => {
                    const rect = event.currentTarget.getBoundingClientRect();
                    openCreateMenu(
                      { x: rect.left, y: rect.bottom + 4 },
                      headerCreateParent,
                    );
                  }}
                  disabled={readOnly || formBusy !== ""}
                  aria-haspopup="menu"
                  aria-expanded={treeMenu?.kind === "create"}
                  title={readOnly ? "只读预览不能新建" : "新建或批量创建"}
                >
                  <Plus size={13} aria-hidden="true" />
                  新建
                </Button>
                <TableViewToggle
                  value={treeDensity}
                  options={TREE_DENSITY_OPTIONS}
                  onChange={changeTreeDensity}
                  label="任务树视图"
                  showLabels={false}
                  size="sm"
                />
                {!readOnly ? (
                  <Button
                    size="sm"
                    variant={treeSelectionMode ? "secondary" : "ghost"}
                    className="h-[25px] w-[25px] shrink-0 px-0"
                    onClick={toggleTreeSelectionMode}
                    aria-label={treeSelectionMode ? "退出选择模式" : "选择任务"}
                    aria-pressed={treeSelectionMode}
                    title={treeSelectionMode ? "退出选择模式" : "选择任务"}
                  >
                    <ListChecks size={13} aria-hidden="true" />
                  </Button>
                ) : null}
                <RowActionsMenu
                  label="更多任务目录操作"
                  trigger={
                    <Button
                      size="sm"
                      variant="ghost"
                      className="h-[25px] w-[25px] shrink-0 px-0 text-ink-3"
                      aria-label="更多任务目录操作"
                      title="更多任务目录操作"
                    >
                      <MoreHorizontal size={13} aria-hidden="true" />
                    </Button>
                  }
                  groups={[
                    [
                      {
                        key: "refresh-tree",
                        label: treeRefreshing ? "正在刷新…" : "刷新任务目录",
                        icon: (
                          <RefreshCw
                            size={13}
                            className={treeRefreshing ? "animate-spin" : undefined}
                            aria-hidden="true"
                          />
                        ),
                        disabled: treeRefreshing,
                        onSelect: () =>
                          void runTreeRefresh(() =>
                            queryClient.invalidateQueries({
                              queryKey: ["workbench-tree"],
                            }),
                          ),
                      },
                      {
                        key: "toggle-collapse",
                        label: allCollapsed ? "展开全部目录" : "折叠全部目录",
                        icon: allCollapsed ? (
                          <ChevronsUpDown size={13} aria-hidden="true" />
                        ) : (
                          <ChevronsDownUp size={13} aria-hidden="true" />
                        ),
                        disabled: groupIds.length === 0,
                        onSelect: toggleCollapseAll,
                      },
                    ],
                  ]}
                />
              </div>
            </div>
            <div className="px-2 pb-[7px]">
              <SearchInput
                density="sm"
                value={treeSearch}
                onChange={(event) => setTreeSearch(event.target.value)}
                onClear={() => setTreeSearch("")}
                clearLabel="清除任务树搜索"
                placeholder="搜索任务、域名或目录"
                aria-label="搜索任务树"
              />
            </div>
          </div>
          {treeSelectionMode ? (
            <div className="flex flex-wrap items-center gap-2 border-b border-line bg-accent-soft px-2 py-1.5 text-[11px] text-ink-2">
              <span>
                已选 <b className="tabular">{selectedNodeIds.size}</b> 个任务
              </span>
              <Button
                size="sm"
                className="h-6 px-2 text-[11px]"
                onClick={selectAllVisibleTasks}
                disabled={matchingTaskCount === 0}
              >
                全选当前列表
              </Button>
              <Button
                size="sm"
                className="h-6 px-2 text-[11px]"
                onClick={openTreeBulkCleanup}
                disabled={selectedNodeIds.size === 0}
              >
                清理数据…
              </Button>
              <Button
                size="sm"
                className="h-6 px-2 text-[11px]"
                onClick={() => void promoteSelectedToFormal()}
                disabled={readOnly || selectedNodeIds.size === 0 || actionBusy !== ""}
              >
                {actionBusy === "promote:bulk" ? "转换中…" : "转为正式采集"}
              </Button>
              {selectedTrialRuns.length > 0 ? (
                <span className="w-full text-[11px] leading-4 text-warning">
                  所选任务中有 {selectedTrialRuns.length}{" "}
                  个试采运行仍在进行；转为正式只影响下一次新建运行，当前运行仍按试采完成。
                </span>
              ) : null}
              <button
                type="button"
                className="ml-auto rounded-control px-2 py-1 text-ink-3 hover:bg-surface-muted hover:text-ink"
                onClick={() => setSelectedNodeIds(new Set())}
              >
                清除选择
              </button>
            </div>
          ) : null}
          {treeError ? (
            <div className="p-2">
              <ErrorNotice
                title="读取任务目录失败"
                message={treeError}
                onRetry={() => void treeQuery.refetch()}
                compact
              />
            </div>
          ) : null}
          {treeDensity === "compact" ? (
            <div
              aria-hidden="true"
              className="flex shrink-0 items-center gap-2 border-b border-line bg-surface-muted px-2 pb-[3px] pl-[42px] pt-[3px] text-[9px] font-semibold tracking-[0.03em] text-ink-3"
            >
              <span>任务</span>
              <span className="ml-auto">状态 / 数据量</span>
            </div>
          ) : null}
          <div
            ref={treeScrollRef}
            className={cn(
              "min-h-0 flex-1 overflow-x-hidden overflow-y-auto pb-2 pl-1.5 pr-1.5 [scrollbar-gutter:stable]",
              treeDensity === "compact" ? "pt-[3px]" : "pt-1.5",
            )}
            onContextMenu={(event) => {
              if ((event.target as HTMLElement).closest("[data-tree-row]")) return;
              event.preventDefault();
              openCreateMenu({ x: event.clientX, y: event.clientY }, null);
            }}
          >
            {treeQuery.isPending ? (
              <p className="px-2 py-3 text-xs text-ink-3" role="status">
                正在读取任务目录…
              </p>
            ) : searchNeedle && matchingTaskCount === 0 ? (
              <EmptyState
                title="没有匹配的目录或任务"
                description={`没有名称或路径包含「${treeSearch.trim()}」的节点。`}
                action={
                  <Button size="sm" onClick={() => setTreeSearch("")}>
                    清除搜索
                  </Button>
                }
              />
            ) : rootNodes.length === 0 ? (
              <EmptyState
                title="任务目录为空"
                description="先新建目录、批量创建同类任务，或创建一个独立任务。"
                action={
                  <div className="flex flex-wrap justify-center gap-2">
                    <Button
                      size="sm"
                      onClick={() => openGroupDialogAt(null)}
                      disabled={readOnly}
                    >
                      新建目录
                    </Button>
                    <Button
                      size="sm"
                      onClick={() => openBulkImportAt(null)}
                      disabled={readOnly}
                      title="批量创建同类任务"
                    >
                      批量创建
                    </Button>
                    <Button
                      size="sm"
                      variant="primary"
                      onClick={openTaskDialog}
                      disabled={readOnly}
                    >
                      新建任务
                    </Button>
                  </div>
                }
              />
            ) : (
              <>
                <div role="tree" aria-label="任务目录">
                  {virtualTree ? (
                    <VirtualWorkbenchTree
                      rows={visibleRows}
                      scrollRef={treeScrollRef}
                      enabled={!treePanelHidden}
                      compact={treeDensity === "compact"}
                      draggedNodeId={draggedNodeId}
                      renderRow={renderNode}
                    />
                  ) : (
                    rootNodes.map((node) => renderNode(node, 0))
                  )}
                </div>
                {draggedNodeId ? (
                  <div
                    className={cn(
                      "mt-1 rounded-control border border-dashed border-line-strong px-2 py-2 text-center text-[10.5px] text-ink-3",
                      dropTarget === "root" &&
                        "border-accent bg-accent-soft text-accent",
                    )}
                    onDragOver={(event) => {
                      event.preventDefault();
                      event.stopPropagation();
                      event.dataTransfer.dropEffect = "move";
                      setDropTarget("root");
                    }}
                    onDragLeave={(event) => {
                      event.stopPropagation();
                      if (dropTarget === "root") setDropTarget(null);
                    }}
                    onDrop={handleRootDrop}
                  >
                    拖到这里移到根目录
                  </div>
                ) : null}
              </>
            )}
          </div>
          <div className="flex flex-wrap items-center justify-between gap-x-2 gap-y-0.5 border-t border-line bg-surface-muted px-[9px] py-1 text-[10px] text-ink-3">
            <span>
              {taskNodeCount} 个任务 · {groupIds.length} 个目录
              {attentionTotal ? ` · ${attentionTotal} 需关注` : ""}
            </span>
            <span>
              {searchNeedle ? (
                `匹配 ${matchingTaskCount} 个任务`
              ) : (
                <>
                  <span className="hidden sm:inline">双击详情 · 右键编辑</span>
                  <span className="sm:hidden">用 + 新建</span>
                </>
              )}
            </span>
          </div>
        </aside>

        {treeCollapsed ? (
          <div className="relative hidden w-4 shrink-0 border-r border-line bg-surface xl:block">
            <WorkbenchTreeToggle className="right-0 translate-x-1/2" />
          </div>
        ) : (
          /* Window splitter pattern: separator must be focusable to support keyboard resize. */
          <div className="relative hidden w-px shrink-0 xl:block">
            {/* eslint-disable jsx-a11y/no-noninteractive-element-interactions, jsx-a11y/no-noninteractive-tabindex */}
            <div
              role="separator"
              tabIndex={0}
              aria-orientation="vertical"
              aria-label="调整任务目录宽度"
              aria-controls="workbench-tree-panel"
              aria-valuemin={TREE_PANE.min}
              aria-valuemax={TREE_PANE.max}
              aria-valuenow={Math.round(treeWidth)}
              className="absolute inset-y-0 left-0 w-px cursor-col-resize bg-line focus-visible:bg-accent focus-visible:outline-none"
              onPointerDown={startTreeResize}
              onKeyDown={handleTreeSplitterKey}
              onDoubleClick={resetTreeWidth}
            >
              <span
                className="absolute -left-2 top-0 h-full w-3 cursor-col-resize"
                aria-hidden="true"
              />
            </div>
            {/* eslint-enable jsx-a11y/no-noninteractive-element-interactions, jsx-a11y/no-noninteractive-tabindex */}
            <WorkbenchTreeToggle className="left-1/2 -translate-x-1/2" />
          </div>
        )}

        <div
          ref={paneRef}
          className="flex min-h-0 min-w-0 flex-1 flex-col"
          style={{ "--top-pane": `${topPanePercent}%` } as CSSProperties}
        >
          <section
            className={cn(
              "flex min-h-[320px] flex-col overflow-hidden bg-surface xl:min-h-[220px]",
              bottomCollapsed ? "flex-1" : "flex-1 xl:flex-[0_0_var(--top-pane)]",
            )}
            aria-label="最近运行"
          >
            <div className="border-b border-line">
              <div className="flex flex-wrap items-start justify-between gap-2 px-2.5 py-2">
                <div className="min-w-0">
                  <h2 className="flex items-center gap-2 text-sm leading-5 font-semibold text-ink">
                    {scope === "removed" ? "已隐藏的运行" : "最近运行"}
                    <Badge
                      tone={scope === "removed" ? "neutral" : "info"}
                      className="px-1.5 py-0 text-[10px] font-medium"
                    >
                      {scope === "removed" ? "仅本列表" : recentSortBadge}
                    </Badge>
                  </h2>
                  <p
                    className="mt-0.5 flex flex-wrap items-center gap-x-3 gap-y-0.5 text-[11px] text-ink-3"
                    role="status"
                  >
                    <span>
                      最近添加/启动 ·{" "}
                      <b className="font-semibold text-ink-2 tabular">
                        {recentQuery.isPending
                          ? "—"
                          : formatNumber(recentCounts.recent)}
                      </b>{" "}
                      个运行
                    </span>
                    <span>
                      运行中{" "}
                      <b className="font-semibold text-ink-2 tabular">
                        {formatNumber(recentCounts.running)}
                      </b>
                    </span>
                    <span>
                      排队中{" "}
                      <b className="font-semibold text-ink-2 tabular">
                        {formatNumber(recentCounts.queued)}
                      </b>
                    </span>
                    <span title="当前列表有效商品合计；已清理结果不计入">
                      有效商品{" "}
                      <b className="font-semibold text-ink-2 tabular">
                        {recentQuery.isPending ? "—" : formatNumber(validCount)}
                      </b>
                    </span>
                    <span title="当前列表失败商品合计；已清理结果不计入">
                      失败{" "}
                      <b
                        className={cn(
                          "font-semibold tabular",
                          failedCount > 0 ? "text-warning" : "text-ink-2",
                        )}
                      >
                        {recentQuery.isPending ? "—" : formatNumber(failedCount)}
                      </b>
                    </span>
                  </p>
                </div>
                <div className="ml-auto flex shrink-0 flex-wrap items-center justify-end gap-1.5">
                  <Button
                    size="sm"
                    variant="primary"
                    className="h-7 gap-1 px-2 text-[11px]"
                    onClick={() => void startAllReady()}
                    disabled={
                      readOnly ||
                      startableNodes.length === 0 ||
                      actionBusy === "start:bulk"
                    }
                    aria-label="开始采集可采任务"
                    title={
                      readOnly
                        ? "只读预览不能开始采集"
                        : startableNodes.length
                          ? `开始采集 ${startableNodes.length} 个没有进行中运行的任务`
                          : "当前没有可开始采集的任务"
                    }
                  >
                    <Play size={12} aria-hidden="true" />
                    <span className="hidden sm:inline">开始采集</span>
                    <span className="tabular">{startableNodes.length}</span>
                  </Button>
                  <Button
                    size="sm"
                    className="h-7 gap-1 px-2 text-[11px]"
                    onClick={() => void pauseAllRunning()}
                    disabled={
                      readOnly ||
                      recentCounts.running === 0 ||
                      actionBusy === "pause:running"
                    }
                    aria-label="暂停运行中"
                    title={`暂停 ${recentCounts.running} 个运行`}
                  >
                    <Pause size={12} aria-hidden="true" />
                    <span className="hidden lg:inline">暂停运行中</span>
                    <span className="tabular">{recentCounts.running}</span>
                  </Button>
                  <Button
                    size="sm"
                    className="h-7 gap-1 px-2 text-[11px]"
                    onClick={exportSelectedResult}
                    disabled={!exportTaskId}
                    aria-label="导出本次运行"
                    title={
                      exportTaskId ? "导出所选运行的当前结果" : "先选择一个运行后再导出"
                    }
                  >
                    <Download size={12} aria-hidden="true" />
                    <span className="hidden lg:inline">导出本次运行</span>
                  </Button>
                  <Link
                    to="/settings/trash"
                    className="inline-flex h-7 items-center gap-1 rounded-control border border-line-strong bg-surface px-2 text-[11px] font-medium text-ink transition-colors hover:bg-surface-muted"
                    aria-label="打开回收站"
                    title="打开回收站，还原删除的运行、任务或规则版本"
                  >
                    <Trash2 size={12} aria-hidden="true" />
                    <span className="hidden lg:inline">回收站</span>
                  </Link>
                </div>
              </div>

              <div className="flex flex-wrap items-center gap-2 px-2.5 py-1.5">
                <div className="flex rounded-control border border-line bg-surface-muted p-0.5">
                  {(
                    [
                      ["recent", "最近", recentCounts.recent],
                      ["running", "运行中", recentCounts.running],
                      ["removed", "已隐藏", recentCounts.removed],
                    ] as const
                  ).map(([value, label, count]) => (
                    <button
                      key={value}
                      type="button"
                      className={cn(
                        "flex h-6 items-center gap-1 rounded-control px-2 text-[11px]",
                        scope === value
                          ? "bg-surface font-semibold text-ink shadow-raised"
                          : "text-ink-3 hover:text-ink",
                      )}
                      onClick={() => setScope(value)}
                    >
                      {label}
                      <span className="tabular text-[10.5px] opacity-75">
                        {recentQuery.isPending ? "—" : formatNumber(count)}
                      </span>
                    </button>
                  ))}
                </div>
                <span className="hidden text-[10.5px] text-ink-3 sm:inline">
                  双击打开运行详情 · 右键或 ⋯ 操作
                </span>
                <div className="ml-auto flex flex-wrap items-center gap-1.5">
                  <TableViewToggle
                    value={recentView}
                    options={RECENT_VIEW_OPTIONS}
                    onChange={changeRecentView}
                  />
                  <TableDisplayOptions
                    columns={recentTable.allColumns}
                    visible={recentTable.visible}
                    onToggleColumn={recentTable.toggleColumn}
                    onResetWidths={() => resetRecentWidthsRef.current?.()}
                    widthsDefault={!recentWidthsCustomized}
                  />
                  <SearchInput
                    className="w-44 sm:w-56"
                    density="sm"
                    value={queryDraft}
                    placeholder="搜索运行、站点或位置"
                    aria-label="搜索最近运行"
                    onChange={(event) => setQueryDraft(event.target.value)}
                    onBlur={() => setQueryValue(queryDraft.trim())}
                    onKeyDown={(event) => {
                      if (event.key === "Enter") setQueryValue(queryDraft.trim());
                    }}
                    onClear={() => {
                      setQueryDraft("");
                      setQueryValue("");
                    }}
                    clearLabel="清除最近运行搜索"
                  />
                  <Button
                    size="sm"
                    variant="ghost"
                    className="h-7 w-7 shrink-0 px-0"
                    onClick={() => void runRecentRefresh(() => recentQuery.refetch())}
                    disabled={recentRefreshing}
                    aria-label="刷新最近运行"
                    title="刷新最近运行"
                  >
                    <RefreshCw
                      size={13}
                      className={recentRefreshing ? "animate-spin" : undefined}
                      aria-hidden="true"
                    />
                  </Button>
                </div>
              </div>
            </div>

            {visibleSelected.length ? (
              <div className="flex flex-wrap items-center gap-2 border-b border-line bg-accent-soft px-2.5 py-1.5 text-[11px] text-ink-2">
                <span>
                  已选 <b className="tabular">{visibleSelected.length}</b> 个运行
                </span>
                <Button
                  size="sm"
                  className="h-6 px-2 text-[11px]"
                  disabled={
                    readOnly || bulkPauseIds.length === 0 || actionBusy === "pause:bulk"
                  }
                  title={
                    bulkPauseIds.length === 0 ? "所选没有正在进行的运行" : undefined
                  }
                  onClick={() => void pauseSelected()}
                >
                  暂停所选
                </Button>
                <Button
                  size="sm"
                  className="h-6 px-2 text-[11px]"
                  disabled={readOnly || visibleSelected.length === 0}
                  onClick={() =>
                    setCleanupTarget({
                      kind: "runs",
                      taskIds: visibleSelected.map((item) => item.task_id),
                      name: `${visibleSelected.length} 个运行`,
                    })
                  }
                >
                  清理所选…
                </Button>
                <Button
                  size="sm"
                  className="h-6 px-2 text-[11px]"
                  disabled={
                    readOnly || bulkRemoveBlocked || actionBusy === "dismiss:bulk"
                  }
                  title={
                    bulkRemoveBlocked
                      ? "所选包含未结束运行，结束后才能隐藏"
                      : "只从最近列表隐藏，任务仍在任务树中"
                  }
                  onClick={() => void dismissSelected()}
                >
                  从最近隐藏
                </Button>
                <Button
                  size="sm"
                  variant="ghost"
                  className="ml-auto h-6 px-2 text-[11px]"
                  onClick={() => setSelectedTaskIds(new Set())}
                >
                  清除选择
                </Button>
              </div>
            ) : null}

            {scope !== "removed" && unassignedTotal > 0 ? (
              <div className="flex flex-wrap items-center gap-2 border-b border-line bg-info-soft px-2.5 py-1.5 text-[11px] text-info">
                <FolderInput size={13} aria-hidden="true" />
                <span>
                  <b className="tabular">{formatNumber(unassignedTotal)}</b>{" "}
                  个运行未加入任务树
                </span>
                <Button
                  size="sm"
                  variant="secondary"
                  className="ml-auto h-6 px-2 text-[11px]"
                  disabled={readOnly}
                  title={
                    readOnly
                      ? "只读预览不能归入目录"
                      : "创建或复用 Default，把未加入任务树的运行挂进去"
                  }
                  onClick={openDefaultDialog}
                >
                  归入 Default
                </Button>
              </div>
            ) : null}

            {recentError ? (
              <div className="p-4">
                <ErrorNotice
                  title="读取最近运行失败"
                  message={recentError}
                  onRetry={() => void recentQuery.refetch()}
                  compact
                />
              </div>
            ) : null}

            <div className="min-h-0 flex-1">
              <DataTable
                key={recentView}
                caption="最近运行列表"
                columns={recentTable.visibleColumns}
                rows={recentTable.sortRows(recentItems)}
                rowKey={(item) => item.task_id}
                density={recentView === "fields" ? "compact" : "default"}
                sort={recentTable.sort}
                onSort={recentTable.toggleSort}
                onSortChange={recentTable.setSort}
                resizeKey={
                  recentView === "fields"
                    ? "workbench-recent-fields"
                    : "workbench-recent"
                }
                fillWidth={recentView !== "fields"}
                mobileCards
                cardTitleKey="task"
                headerTopClassName="top-0"
                scrollerClassName="h-full overflow-auto [scrollbar-gutter:stable]"
                cellPaddingClassName="py-1.5"
                rowClassName={(item) =>
                  selectedTaskId === item.task_id ? "bg-accent-soft" : ""
                }
                rowAriaLabel={(item) =>
                  `运行 ${item.task_id}，${recentStatusLabel(item)}`
                }
                onRowClick={selectRecent}
                onRowDoubleClick={openRecentDetail}
                onRowContextMenu={openRecentMenu}
                onResetWidthsReady={(reset) => {
                  resetRecentWidthsRef.current = reset;
                }}
                onWidthsCustomizedChange={setRecentWidthsCustomized}
                loading={recentQuery.isPending}
                empty={
                  recentError ? null : (
                    <EmptyState
                      title={
                        scope === "removed"
                          ? "没有已隐藏的运行"
                          : scope === "running"
                            ? "当前没有正在进行的运行"
                            : "最近还没有运行"
                      }
                      description={
                        scope === "removed"
                          ? "隐藏过的已结束运行会在这里出现，可随时恢复。"
                          : "从左侧任务目录开始采集后，运行会出现在这里。"
                      }
                    />
                  )
                }
              />
            </div>
          </section>

          {!bottomCollapsed ? (
            <>
              {/* Window splitter pattern: separator must be focusable to support keyboard resize. */}
              {/* eslint-disable jsx-a11y/no-noninteractive-element-interactions, jsx-a11y/no-noninteractive-tabindex */}
              <div
                role="separator"
                tabIndex={0}
                aria-orientation="horizontal"
                aria-label="调整上下窗格高度"
                aria-controls="workbench-run-panel"
                aria-valuemin={TOP_PANE.min}
                aria-valuemax={TOP_PANE.max}
                aria-valuenow={Math.round(topPanePercent)}
                className="group relative hidden h-px shrink-0 cursor-row-resize bg-line focus-visible:bg-accent focus-visible:outline-none xl:block"
                onPointerDown={startPaneResize}
                onKeyDown={handleSplitterKey}
                onDoubleClick={resetPanePercent}
              >
                <span
                  className="absolute inset-x-0 -top-2 h-5 cursor-row-resize"
                  aria-hidden="true"
                />
                <span className="absolute left-1/2 top-1/2 h-1 w-12 -translate-x-1/2 -translate-y-1/2 rounded-full bg-line-strong opacity-60 transition-colors group-hover:bg-accent group-hover:opacity-100" />
              </div>
              {/* eslint-enable jsx-a11y/no-noninteractive-element-interactions, jsx-a11y/no-noninteractive-tabindex */}
            </>
          ) : null}

          <section
            id="workbench-run-panel"
            className={cn(
              "flex flex-col overflow-hidden bg-surface",
              bottomCollapsed
                ? "flex-none border-t border-line"
                : "min-h-[200px] flex-1 border-t border-line xl:border-t-0",
            )}
            aria-label="运行信息"
          >
            <div className="flex min-w-0 items-center border-b border-line bg-surface-muted">
              <div
                className="flex min-w-0 flex-1 items-center overflow-x-auto px-1.5"
                role="tablist"
                aria-label="运行信息视图"
              >
                {(
                  [
                    {
                      value: "logs",
                      label: "运行日志",
                      shortLabel: "日志",
                      icon: ScrollText,
                    },
                    {
                      value: "data",
                      label: "实时数据",
                      shortLabel: "数据",
                      icon: Table2,
                    },
                    {
                      value: "detail",
                      label: "运行摘要",
                      shortLabel: "摘要",
                      icon: ClipboardList,
                    },
                    {
                      value: "config",
                      label: "运行配置",
                      shortLabel: "配置",
                      icon: SlidersHorizontal,
                    },
                    {
                      value: "files",
                      label: "文件与导出",
                      shortLabel: "文件",
                      icon: Download,
                    },
                  ] as const
                ).map(({ value, label, shortLabel, icon: Icon }) => (
                  <button
                    key={value}
                    type="button"
                    role="tab"
                    aria-label={label}
                    aria-selected={bottomTab === value}
                    className={cn(
                      "flex h-8 shrink-0 items-center gap-1.5 border-b-2 px-2 text-[11px] font-medium transition-colors",
                      bottomTab === value
                        ? "border-accent text-ink"
                        : "border-transparent text-ink-3 hover:text-ink",
                    )}
                    onClick={() => {
                      setBottomTab(value);
                      setBottomCollapsed(false);
                    }}
                  >
                    <Icon size={12} aria-hidden="true" className="shrink-0" />
                    <span className="sm:hidden">{shortLabel}</span>
                    <span className="hidden sm:inline">{label}</span>
                    {value === "logs" && activeSelected ? (
                      <span
                        className="h-1.5 w-1.5 rounded-full bg-success"
                        aria-hidden="true"
                      />
                    ) : null}
                  </button>
                ))}
              </div>
              <div className="flex shrink-0 items-center gap-1.5 px-1.5">
                <span className="hidden max-w-[220px] truncate text-[10.5px] text-ink-3 lg:inline">
                  {selectedLabel || "未选择运行"}
                  {selectedState
                    ? ` · ${taskStatusLabel(selectedState, selectedOutcome)}`
                    : ""}
                </span>
                {bottomTab === "data" ? (
                  <>
                    <Button
                      size="sm"
                      variant="ghost"
                      className="h-7 w-7 shrink-0 px-0"
                      disabled={!selectedTaskId || !taskDataItems.length}
                      onClick={() => setDataFullscreenOpen(true)}
                      aria-label="全屏查看实时数据"
                      title="全屏查看实时数据"
                    >
                      <Maximize2 size={13} aria-hidden="true" />
                    </Button>
                    <Button
                      size="sm"
                      variant="ghost"
                      className="hidden h-7 w-7 shrink-0 px-0 sm:inline-flex"
                      disabled={!selectedTaskId || panelRefreshing}
                      onClick={() =>
                        void runPanelRefresh(async () => {
                          showLatest();
                          await realtimeData.refetch();
                        })
                      }
                      aria-label="刷新实时数据"
                      title="刷新实时数据"
                    >
                      <RefreshCw
                        size={13}
                        className={panelRefreshing ? "animate-spin" : undefined}
                        aria-hidden="true"
                      />
                    </Button>
                  </>
                ) : null}
                <Button
                  size="sm"
                  variant="ghost"
                  className="h-7 w-7 shrink-0 px-0"
                  onClick={() => setBottomCollapsed((value) => !value)}
                  aria-label={bottomCollapsed ? "展开运行信息" : "收起运行信息"}
                  title={bottomCollapsed ? "展开运行信息" : "收起运行信息"}
                >
                  {bottomCollapsed ? (
                    <PanelBottomOpen size={14} aria-hidden="true" />
                  ) : (
                    <PanelBottomClose size={14} aria-hidden="true" />
                  )}
                </Button>
              </div>
            </div>

            {bottomCollapsed ? null : bottomTab === "logs" ? (
              <WorkbenchLogView
                key={selectedTaskId ?? "none"}
                taskId={selectedTaskId}
                active={activeSelected}
                showToast={showToast}
              />
            ) : bottomTab === "data" ? (
              <div
                role="tabpanel"
                aria-label="实时数据"
                className="flex min-h-0 flex-1 flex-col"
              >
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-line px-2.5 py-1.5 text-[11px] text-ink-3">
                  <span>
                    {realtimeData.browsing ? (
                      <>
                        已加载{" "}
                        <b className="text-ink-2 tabular">
                          {formatNumber(taskDataItems.length)}
                        </b>{" "}
                        / {formatNumber(realtimeData.totalAtStart)} 条
                      </>
                    ) : (
                      <>
                        最近{" "}
                        <b className="text-ink-2 tabular">
                          {formatNumber(taskDataItems.length)}
                        </b>{" "}
                        条有效商品
                      </>
                    )}
                  </span>
                  <span>
                    共{" "}
                    <b className="text-ink-2 tabular">
                      {formatNumber(realtimeData.total)}
                    </b>{" "}
                    条
                  </span>
                  <span>
                    {activeSelected
                      ? realtimeData.browsing
                        ? "已暂停跟随"
                        : "运行中每 3 秒刷新"
                      : selectedTaskId
                        ? "已停止刷新"
                        : "未选择运行"}
                  </span>
                  {!realtimeData.browsing && realtimeData.hasMore ? (
                    <span className="hidden sm:inline">向下滚动加载更早商品</span>
                  ) : null}
                  {realtimeData.browsing ? (
                    <button
                      type="button"
                      className="rounded-control px-1 py-0.5 text-accent hover:bg-accent-soft focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40"
                      onClick={showLatest}
                    >
                      {realtimeData.newCount
                        ? `${formatNumber(realtimeData.newCount)} 条新商品 · 回到最新`
                        : "回到最新"}
                    </button>
                  ) : null}
                  {selectedTaskUrl ? (
                    <Link
                      className="inline-flex h-7 items-center gap-1 rounded-control border border-line-strong bg-surface px-2 text-xs font-medium text-ink transition-colors hover:bg-surface-muted"
                      to={selectedTaskUrl}
                    >
                      <ExternalLink size={13} aria-hidden="true" />
                      运行详情
                    </Link>
                  ) : null}
                  <DescriptionModeToggle
                    value={descriptionMode}
                    onChange={setDescriptionMode}
                  />
                  <PreviewSettingsButton />
                </div>
                {!selectedTaskId ? (
                  <p className="px-2.5 py-4 text-xs text-ink-3">
                    从左侧或最近运行选择一条运行，查看已采集商品。
                  </p>
                ) : realtimeData.error && taskDataItems.length === 0 ? (
                  <div className="p-2">
                    <ErrorNotice
                      title="读取实时数据失败"
                      message={realtimeData.error}
                      onRetry={() => void realtimeData.refetch()}
                      compact
                    />
                  </div>
                ) : realtimeData.loading ? (
                  <p className="px-2.5 py-4 text-xs text-ink-3" role="status">
                    正在读取商品记录…
                  </p>
                ) : taskDataItems.length === 0 ? (
                  <p className="px-2.5 py-4 text-xs text-ink-3">
                    {activeSelected
                      ? "还没有有效商品；运行中数据会自动刷新。"
                      : "这次运行没有有效商品。"}
                  </p>
                ) : dataFullscreenOpen ? (
                  <p className="px-2.5 py-4 text-xs text-ink-3">全屏查看中…</p>
                ) : (
                  <div className="flex min-h-0 flex-1 flex-col">
                    {renderRealtimeTable()}
                    {renderRealtimeFooter()}
                  </div>
                )}
              </div>
            ) : bottomTab === "detail" ? (
              <div
                role="tabpanel"
                aria-label="运行摘要"
                className="min-h-0 flex-1 overflow-y-auto"
              >
                {!selectedTaskId && !selectedNode ? (
                  <p className="px-2.5 py-4 text-xs text-ink-3">
                    选择一个任务或运行查看任务配置、路径和计数。
                  </p>
                ) : (
                  <div className="space-y-2 px-2.5 py-2">
                    <div className="grid gap-2 lg:grid-cols-2 xl:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)_minmax(0,1fr)]">
                      <SummaryGroup icon={<Play size={13} />} title="运行">
                        <dl className="grid grid-cols-2 gap-x-4 gap-y-2 px-3 py-2.5 sm:grid-cols-3 xl:grid-cols-2">
                          <SummaryFact
                            label="任务"
                            icon={<Folder size={11} />}
                            value={selectedLabel || selectedDefinition?.site_key || "—"}
                          />
                          <SummaryFact
                            label="状态"
                            icon={<Activity size={11} />}
                            value={
                              selectedState ? (
                                <Badge
                                  tone={taskStatusTone(selectedState, selectedOutcome)}
                                >
                                  {taskStatusLabel(selectedState, selectedOutcome)}
                                </Badge>
                              ) : (
                                <span className="text-ink-3">未开始采集</span>
                              )
                            }
                          />
                          <SummaryFact
                            label="运行编号"
                            icon={<FileText size={11} />}
                            value={
                              <span className="font-mono text-[11px]">
                                {selectedTaskId || "—"}
                              </span>
                            }
                          />
                          <SummaryFact
                            label="开始"
                            icon={<Clock3 size={11} />}
                            value={compactTime(
                              selectedRecent?.started_at ||
                                selectedRecent?.created_at ||
                                selectedNode?.current_run?.started_at,
                            )}
                          />
                          <SummaryFact
                            label="位置"
                            icon={<FolderTree size={11} />}
                            value={selectedPath}
                          />
                          <SummaryFact
                            label="规则"
                            icon={<ShieldCheck size={11} />}
                            value={
                              selectedDefinition
                                ? selectedDefinition.rule_version
                                  ? `${selectedDefinition.rule_id} · 已就绪`
                                  : `${selectedDefinition.rule_id}（待接入）`
                                : "—"
                            }
                          />
                        </dl>
                      </SummaryGroup>

                      <SummaryGroup icon={<Database size={13} />} title="采集结果">
                        <div className="grid grid-cols-2 gap-2 px-3 pt-2.5">
                          <SummaryMetric
                            label="有效"
                            value={formatNumber(selectedValidCount)}
                            unit="件"
                            tone="success"
                            icon={<PackageCheck size={11} />}
                          />
                          <SummaryMetric
                            label="失败"
                            value={formatNumber(selectedFailedCount)}
                            unit="件"
                            tone={selectedFailedCount ? "warning" : "neutral"}
                            icon={<CircleAlert size={11} />}
                          />
                        </div>
                        <dl className="grid grid-cols-2 gap-x-4 gap-y-2 px-3 py-2.5">
                          <SummaryFact
                            label="当前数据"
                            icon={<Database size={11} />}
                            value={`${formatNumber(Number(selectedNode?.data_count ?? 0))} 条`}
                          />
                          <SummaryFact
                            label="数据状态"
                            value={
                              <Badge tone={selectedValidity.tone} dot={false}>
                                {selectedValidity.label}
                              </Badge>
                            }
                          />
                          <SummaryFact
                            label="模式"
                            value={
                              selectedDefinition
                                ? selectedDefinition.collection_mode === "sample"
                                  ? "试采"
                                  : "正式"
                                : "—"
                            }
                          />
                          <SummaryFact
                            label="市场 / 品类"
                            value={
                              selectedDefinition
                                ? `${selectedDefinition.market || "—"} · ${selectedDefinition.category || "—"}`
                                : "—"
                            }
                          />
                          <SummaryFact
                            label="最近样本"
                            icon={<TestTube2 size={11} />}
                            value={selectedNode?.latest_sample_run?.task_id ?? "—"}
                            className="col-span-2"
                          />
                        </dl>
                      </SummaryGroup>

                      <SummaryGroup icon={<Network size={13} />} title="请求与出口">
                        <div className="grid grid-cols-2 gap-2 px-3 pt-2.5">
                          <SummaryMetric
                            label="请求"
                            value={
                              selectedRequestTotal == null
                                ? "—"
                                : formatNumber(selectedRequestTotal)
                            }
                            unit="次"
                            tone="info"
                            icon={<Activity size={11} />}
                          />
                          <SummaryMetric
                            label={selectedLive ? "当前速度" : "请求速度"}
                            value={
                              selectedRequestRate == null
                                ? "—"
                                : formatRate(selectedRequestRate)
                            }
                            unit={selectedLive ? "请求/分钟" : undefined}
                            tone="neutral"
                            icon={<Gauge size={11} />}
                          />
                        </div>
                        <dl className="grid grid-cols-1 gap-y-2 px-3 py-2.5">
                          <SummaryFact
                            label="出口"
                            icon={<Globe2 size={11} />}
                            value={selectedProxy}
                            title={selectedProxy}
                          />
                          <SummaryFact
                            label="最后请求"
                            icon={<Clock3 size={11} />}
                            value={lastRequestLabel(selectedRecent)}
                          />
                        </dl>
                      </SummaryGroup>
                    </div>
                    {selectedTaskUrl || selectedNode?.node_type === "task" ? (
                      <div className="mt-3 flex flex-wrap gap-2">
                        {selectedNode?.node_type === "task" ? (
                          <>
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => {
                                void exportWorkbenchTaskResult(selectedNode.node_id);
                              }}
                            >
                              <Download size={14} aria-hidden="true" />
                              导出任务结果
                            </Button>
                            <Button
                              size="sm"
                              variant="secondary"
                              onClick={() => setRuleDrawerNode(selectedNode)}
                            >
                              <ShieldCheck size={14} aria-hidden="true" />
                              规则与修复
                            </Button>
                            <Button asChild size="sm" variant="secondary">
                              <Link
                                to={`/workbench/tasks/${encodeURIComponent(
                                  selectedNode.node_id,
                                )}`}
                              >
                                <ExternalLink size={14} aria-hidden="true" />
                                任务详情
                              </Link>
                            </Button>
                          </>
                        ) : null}
                        {selectedTaskUrl ? (
                          <Button asChild size="sm" variant="secondary">
                            <Link to={selectedTaskUrl}>
                              <ExternalLink size={14} aria-hidden="true" />
                              打开完整运行详情
                            </Link>
                          </Button>
                        ) : null}
                      </div>
                    ) : null}
                  </div>
                )}
              </div>
            ) : bottomTab === "config" ? (
              <WorkbenchRunConfigPanel
                key={selectedTaskId ?? "none"}
                taskId={selectedTaskId}
                readOnly={readOnly}
                onSaved={(result) => void handleRunConfigSaved(result)}
              />
            ) : (
              <div
                role="tabpanel"
                aria-label="文件与导出"
                className="min-h-0 flex-1 overflow-y-auto px-2.5 py-2"
              >
                {selectedNode?.node_type === "task" ? (
                  <div className="mb-2 flex flex-col gap-1 text-xs text-ink-2">
                    <button
                      type="button"
                      className="inline-flex w-fit items-center gap-1.5 font-medium text-accent hover:underline"
                      onClick={() => {
                        void exportWorkbenchTaskResult(selectedNode.node_id);
                      }}
                    >
                      <Download size={13} aria-hidden="true" />
                      下载任务结果（当前交付／最近生产）
                    </button>
                    <p className="text-[11px] leading-5 text-ink-3">
                      任务导出自动选择当前交付运行；没有交付时使用最近一次终态生产运行。
                    </p>
                  </div>
                ) : null}
                {selectedTaskId ? (
                  <div className="flex flex-col gap-2 text-xs text-ink-2">
                    <a
                      className="inline-flex w-fit items-center gap-1.5 font-medium text-accent hover:underline"
                      href={taskExportUrl(selectedTaskId)}
                    >
                      <Download size={13} aria-hidden="true" />
                      下载当前运行导出包
                    </a>
                    <p className="text-[11px] leading-5 text-ink-3">
                      导出包包含 products.csv、task-result.json、records.jsonl 和
                      diagnostics；旧版批量 ZIP 导出已随对应页面退役。
                    </p>
                    {selectedTaskUrl ? (
                      <Link
                        className="inline-flex w-fit items-center gap-1 text-xs font-medium text-accent hover:underline"
                        to={selectedTaskUrl}
                      >
                        <ExternalLink size={12} aria-hidden="true" />
                        打开运行详情查看文件记录
                      </Link>
                    ) : null}
                  </div>
                ) : (
                  <p className="text-xs text-ink-3">选择一个运行后可下载运行导出包。</p>
                )}
              </div>
            )}
          </section>
        </div>
      </div>

      {treeMenu ? (
        <WorkbenchContextMenu
          open
          position={{ x: treeMenu.x, y: treeMenu.y }}
          label={treeMenu.kind === "create" ? "新建或批量创建" : "任务目录操作"}
          header={
            treeMenu.kind === "create"
              ? treeMenu.node
                ? `在「${treeMenu.node.name}」新建或批量创建`
                : "在根目录新建或批量创建"
              : treeMenu.node?.name
          }
          groups={treeMenuSections.groups}
          groupTitles={treeMenuSections.titles}
          onClose={() => setTreeMenu(null)}
        />
      ) : null}

      {recentMenu ? (
        <WorkbenchContextMenu
          open
          position={{ x: recentMenu.x, y: recentMenu.y }}
          label="最近运行操作"
          header={`${
            recentMenu.item.definition_name ||
            recentMenu.item.site_key ||
            recentMenu.item.task_id
          } · ${recentMenu.item.task_id} · ${taskStatusLabel(
            recentMenu.item.state,
            recentMenu.item.outcome,
          )}`}
          busy={recentRowBusy(recentMenu.item)}
          groups={recentMenuGroups(recentMenu.item)}
          onClose={() => setRecentMenu(null)}
        />
      ) : null}

      {defaultDialogOpen ? (
        <WorkbenchDefaultAttachDialog
          open
          unassignedTotal={unassignedTotal}
          result={defaultResult}
          busy={defaultBusy}
          error={defaultError}
          onOpenChange={(open) => {
            setDefaultDialogOpen(open);
            if (!open) {
              setDefaultError("");
              setDefaultResult(null);
            }
          }}
          onConfirm={() => void attachUnassignedToDefault()}
        />
      ) : null}

      {groupDialogOpen ? (
        <WorkbenchGroupDialog
          open
          nodes={nodes}
          initialParentId={dialogParentId}
          busy={formBusy === "group"}
          error={dialogError}
          onOpenChange={(open) => {
            setGroupDialogOpen(open);
            if (!open) setDialogError("");
          }}
          onSubmit={(values, options) => void createGroup(values, options)}
        />
      ) : null}
      {taskDialogOpen ? (
        <WorkbenchTaskDialog
          open
          nodes={nodes}
          initialParentId={dialogParentId}
          busy={formBusy === "task"}
          error={dialogError}
          onOpenChange={(open) => {
            setTaskDialogOpen(open);
            if (!open) setDialogError("");
          }}
          onSubmit={(values, options) => void createTask(values, options)}
        />
      ) : null}
      {editNode ? (
        <WorkbenchTaskDialog
          key={editNode.node_id}
          open
          mode="edit"
          definition={editNode.definition ?? null}
          activeRuns={[editNode.current_run, editNode.latest_sample_run].filter(
            (run): run is WorkbenchRunBrief => Boolean(run),
          )}
          nodes={nodes}
          nodeName={editNode.name}
          initialParentId={editNode.parent_id}
          nodeParentId={editNode.parent_id}
          urlLockedReason={taskUrlLockReason(
            editNode.definition,
            editNode.build,
            editNode.url_lock_reason,
          )}
          busy={formBusy === "edit-task"}
          error={dialogError}
          onOpenChange={(open) => {
            if (!open) {
              setEditNode(null);
              setDialogError("");
            }
          }}
          onSubmit={() => undefined}
          onSubmitUpdate={(values) => void updateTaskDefinition(values)}
        />
      ) : null}
      {bulkImportDialogOpen ? (
        <WorkbenchBulkImportDialog
          open
          nodes={nodes}
          initialParentId={dialogParentId}
          busy={formBusy === "bulk-import"}
          error={dialogError}
          result={bulkImportResult}
          onOpenChange={(open) => {
            setBulkImportDialogOpen(open);
            if (!open) {
              setDialogError("");
              setBulkImportResult(null);
            }
          }}
          onSubmit={(values) => void bulkImportToDirectory(values)}
          onDone={closeBulkImportResult}
        />
      ) : null}
      {attachRun ? (
        <WorkbenchAttachDialog
          open
          item={attachRun}
          nodes={nodes}
          initialParentId={defaultGroupId}
          busy={formBusy === "attach"}
          error={dialogError}
          onOpenChange={(open) => {
            if (!open) {
              setAttachRun(null);
              setDialogError("");
            }
          }}
          onSubmit={(values) => void attachExistingRun(values)}
        />
      ) : null}
      {renameNode ? (
        <WorkbenchRenameDialog
          open
          node={renameNode}
          busy={nodeActionBusy}
          error={nodeDialogError}
          onOpenChange={(open) => {
            if (!open) {
              setRenameNode(null);
              setNodeDialogError("");
            }
          }}
          onSubmit={(name) => void submitRename(name)}
        />
      ) : null}
      {moveNode ? (
        <WorkbenchMoveDialog
          open
          node={moveNode}
          nodes={nodes}
          busy={nodeActionBusy}
          error={nodeDialogError}
          onOpenChange={(open) => {
            if (!open) {
              setMoveNode(null);
              setNodeDialogError("");
            }
          }}
          onSubmit={(parentId) => void submitMove(parentId)}
        />
      ) : null}
      {cloneTarget ? (
        <WorkbenchCloneDialog
          key={cloneTarget.nodeId}
          open
          target={cloneTarget}
          nodes={nodes}
          onOpenChange={(open) => {
            if (!open) setCloneTarget(null);
          }}
          onCompleted={handleCloneCompleted}
        />
      ) : null}
      {cleanupTarget ? (
        <WorkbenchCleanupDialog
          key={
            cleanupTarget.kind === "runs"
              ? `runs:${cleanupTarget.taskIds.join(",")}`
              : cleanupTarget.kind === "tasks"
                ? `tasks:${cleanupTarget.nodeIds.join(",")}`
                : cleanupTarget.kind === "run"
                  ? `run:${cleanupTarget.taskId}`
                  : `${cleanupTarget.kind}:${cleanupTarget.nodeId}`
          }
          open
          target={cleanupTarget}
          onOpenChange={(open) => {
            if (!open) setCleanupTarget(null);
          }}
          onExcludeBlocked={(ids) => {
            if (cleanupTarget.kind === "runs") {
              setSelectedTaskIds((current) => {
                const next = new Set(current);
                for (const id of ids) next.delete(id);
                return next;
              });
            } else if (cleanupTarget.kind === "tasks") {
              setSelectedNodeIds((current) => {
                const next = new Set(current);
                for (const id of ids) next.delete(id);
                return next;
              });
            }
            showToast(
              "info",
              `已排除 ${ids.length} 个阻断项；请重新打开清理确认剩余对象。`,
            );
          }}
          onCompleted={handleCleanupCompleted}
        />
      ) : null}

      {dissolveNode ? (
        <WorkbenchConfirmDialog
          open
          title={`解散「${dissolveNode.name}」`}
          description="目录本身会解散，子目录和任务上移到上一级。"
          confirmLabel="解散目录"
          busy={nodeActionBusy}
          error={nodeDialogError}
          onOpenChange={(open) => {
            if (!open) {
              setDissolveNode(null);
              setNodeDialogError("");
            }
          }}
          onConfirm={() => void submitDissolve()}
        />
      ) : null}
      <WorkbenchRuleDrawer
        key={ruleDrawerNode?.node_id ?? "none"}
        open={Boolean(ruleDrawerNode)}
        node={ruleDrawerNode}
        readOnly={readOnly}
        onClose={() => setRuleDrawerNode(null)}
        onChanged={() => void refreshWorkbench()}
      />
      <FullscreenTableDialog
        open={dataFullscreenOpen}
        onOpenChange={setDataFullscreenOpen}
        title="实时数据"
        description={
          <>
            {selectedLabel || "未选择运行"} · 最近 {formatNumber(taskDataItems.length)}{" "}
            条有效商品 / 共 {formatNumber(realtimeData.total)} 条
            {activeSelected
              ? realtimeData.browsing
                ? " · 已暂停跟随"
                : " · 运行中每 3 秒刷新"
              : selectedTaskId
                ? " · 已停止刷新"
                : ""}
          </>
        }
        actions={
          <>
            <DescriptionModeToggle
              value={descriptionMode}
              onChange={setDescriptionMode}
            />
            <PreviewSettingsButton />
            <Button
              size="sm"
              variant="ghost"
              className="h-7 w-7 shrink-0 px-0"
              disabled={!selectedTaskId || panelRefreshing}
              onClick={() =>
                void runPanelRefresh(async () => {
                  showLatest();
                  await realtimeData.refetch();
                })
              }
              aria-label="刷新实时数据"
              title="刷新实时数据"
            >
              <RefreshCw
                size={13}
                className={panelRefreshing ? "animate-spin" : undefined}
                aria-hidden="true"
              />
            </Button>
          </>
        }
        footer={renderRealtimeFooter()}
        closeLabel="关闭全屏实时数据"
      >
        {renderRealtimeTable(true)}
      </FullscreenTableDialog>
      <ProductPreviewDialog
        key={`${previewItem?.item_id ?? "none"}-${previewTab}-${previewOpen}`}
        open={previewOpen}
        item={previewItem}
        items={taskDataItems}
        taskId={selectedTaskId}
        initialTab={previewTab}
        onOpenChange={setPreviewOpen}
      />
      <AttributePreviewDialog
        key={`${attributeItem?.item_id ?? "none"}-${Boolean(attributeItem)}`}
        open={Boolean(attributeItem)}
        attributes={attributeItem ? previewAttributes(attributeItem) : ""}
        productName={attributeItem ? previewName(attributeItem) : undefined}
        sourceUrl={attributeItem?.url}
        taskId={selectedTaskId}
        returnFocusTo={attributeTriggerRef}
        onOpenChange={(open) => {
          if (!open) setAttributeItem(null);
        }}
      />
      <WorkbenchStartDialog
        open={Boolean(startTarget)}
        nodeId={startTarget?.node_id ?? null}
        readOnly={readOnly}
        onOpenChange={(open) => {
          if (!open) setStartTarget(null);
        }}
        onStarted={handleStartFinished}
      />
      <WorkbenchBulkStartDialog
        open={Boolean(bulkStartPreviews)}
        previews={bulkStartPreviews ?? []}
        busy={bulkStartBusy}
        error={bulkStartError}
        onOpenChange={(open) => {
          if (!open) {
            setBulkStartPreviews(null);
            setBulkStartError("");
          }
        }}
        onConfirm={(acks) =>
          void launchBulk(
            (bulkStartPreviews ?? []).filter((preview) => preview.can_start),
            acks,
          )
        }
      />
      <Toast toast={toast} onDismiss={dismissToast} />
    </div>
  );
}
