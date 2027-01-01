import {
  useCallback,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type DragEvent as ReactDragEvent,
  type KeyboardEvent as ReactKeyboardEvent,
  type MouseEvent as ReactMouseEvent,
  type PointerEvent as ReactPointerEvent,
  type ReactNode,
  type UIEvent as ReactUIEvent,
  type WheelEvent as ReactWheelEvent,
} from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ChevronsDownUp,
  ChevronsUpDown,
  ClipboardList,
  Download,
  ExternalLink,
  FolderInput,
  ListChecks,
  Maximize2,
  MoreHorizontal,
  PanelBottomClose,
  PanelBottomOpen,
  Pause,
  Play,
  Plus,
  RefreshCw,
  RotateCcw,
  Rows2,
  Rows3,
  ScrollText,
  SlidersHorizontal,
  Table2,
  Trash2,
} from "lucide-react";
import {
  attachUnassignedWorkbenchRuns,
  attachWorkbenchRun,
  createWorkbenchGroup,
  createWorkbenchTask,
  dismissWorkbenchRecent,
  dismissWorkbenchRecentBulk,
  dissolveWorkbenchGroup,
  getSystemInfo,
  getTask,
  getWorkbenchRecent,
  getWorkbenchStartPreview,
  getWorkbenchTree,
  moveWorkbenchNode,
  renameWorkbenchNode,
  restoreWorkbenchRecent,
  startWorkbenchTask,
  taskExportUrl,
  workbenchTaskExportUrl,
  updateWorkbenchTask,
  type TaskItem,
  type WorkbenchAttachUnassignedResult,
  type WorkbenchNode,
  type WorkbenchRecentItem,
  type WorkbenchRecentPage,
  type WorkbenchRunBrief,
  type WorkbenchRunConfigResult,
  type WorkbenchStartPreview,
  type WorkbenchStartResponse,
  type WorkbenchTaskCreateRequest,
  type WorkbenchTaskUpdateRequest,
  type WorkbenchTreePayload,
} from "../../lib/api";
import { formatNumber, taskStatusLabel } from "../../lib/format";
import { cn } from "../../lib/cn";
import { isManualRunType, manualRunStats } from "../../lib/runCounts";
import { ManualRecordsPreview } from "../manual/ManualRecordsPreview";
import { taskResultsUnavailable } from "../tasks/taskResults";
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
import { DataTable } from "../../components/ui/DataTable";
import { FullscreenTableDialog } from "../../components/ui/FullscreenTableDialog";
import { SearchInput } from "../../components/ui/SearchInput";
import { EmptyState } from "../../components/ui/EmptyState";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { InlineNotice } from "../../components/ui/InlineNotice";
import { RowActionsMenu } from "../../components/ui/DropdownMenu";
import { Select } from "../../components/ui/Input";
import { TableDisplayOptions } from "../../components/ui/TableDisplayOptions";
import {
  TableViewToggle,
  type TableViewOption,
} from "../../components/ui/TableViewToggle";
import { useTablePreferences } from "../../components/ui/tablePreferences";
import { BulkActionBar, type BulkAction } from "../../components/ui/BulkActionBar";
import { CardDisplayModeToggle } from "../../components/ui/CardDisplayModeToggle";
import {
  SelectionScopeMenu,
  type SelectionScopeItem,
} from "../../components/ui/SelectionScopeMenu";
import { TableCards } from "../../components/ui/TableCards";
import { TableFooter } from "../../components/ui/TableFooter";
import { TablePagination } from "../../components/ui/TablePagination";
import { TableScrollbar } from "../../components/ui/TableScrollbar";
import { ToolbarInlineAction } from "../../components/ui/ToolbarInlineAction";
import {
  ToolbarMoreSheet,
  type ToolbarMoreSheetItem,
} from "../../components/ui/ToolbarMoreSheet";
import { RowContextMenu } from "../../components/ui/RowContextMenu";
import { ViewModeToggle } from "../../components/ui/ViewModeToggle";
import { useRowSelection } from "../../components/ui/useRowSelection";
import { useColumnAutoFit } from "../../components/ui/useColumnAutoFit";
import { useColumnOrderDrag } from "../../components/ui/useColumnOrderDrag";
import { useStickyFooterHeight } from "../../components/ui/useStickyFooterHeight";
import { useToolbarTier } from "../../components/ui/useToolbarTier";
import { useCardDisplayMode } from "../../components/ui/useCardDisplayMode";
import { useViewMode } from "../../components/ui/useViewMode";
import {
  tableCardDisplayModeKey,
  tableViewModeKey,
} from "../../components/ui/viewMode";
import { planToolbarOverflow } from "../../components/ui/toolbarOverflow";
import { clampPage } from "../../components/ui/pagination";
import { summarizeSelection } from "../../components/ui/selection";
import { shouldYieldNativeContextMenu } from "../../components/ui/rowActions";
import { RealtimeProductTable } from "./RealtimeProductTable";
import { useWorkbenchState, WORKBENCH_STATE_KEY } from "./useWorkbenchState";
import {
  applyWorkbenchControlToRecent,
  applyWorkbenchControlToTree,
  applyWorkbenchProgressToRecent,
  applyWorkbenchProgressToTree,
  controlHintForEntry,
  mergeWorkbenchRecent,
  selectedNodeRun,
  mergeWorkbenchTree,
  workbenchProgressTaskIds,
} from "./workbenchLive";
import { useWorkbenchProgress } from "./useWorkbenchProgress";
import { collectRunningTaskIds, useWorkbenchControl } from "./useWorkbenchControl";
import {
  WORKBENCH_POLL,
  activeFastConfirmUntil,
  workbenchRecentPollMs,
} from "./workbenchPolling";
import { Toast, useToast } from "../../components/ui/Toast";
import { WorkbenchContextMenu } from "./WorkbenchContextMenu";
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
  WorkbenchRunFilesPanel,
  WorkbenchRunSummaryPanel,
} from "./WorkbenchRunTabPanels";
import {
  WorkbenchBulkStartDialog,
  WorkbenchStartDialog,
} from "./WorkbenchStartDialogs";
import { WorkbenchTreeToggle } from "./WorkbenchTreeToggle";
import { useWorkbenchTreeCollapsed } from "./workbenchTreeState";
import { planWorkbenchPath, readNestedPathEnabled } from "./workbenchTreePath";
import { taskUrlLockReason } from "./workbenchTaskEdit";
import { workbenchTreeSummary, type WorkbenchTreeSummary } from "./workbenchTreeStatus";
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

import { VirtualWorkbenchTree } from "./VirtualWorkbenchTree";
import {
  ACTIVE_TASK_STATES,
  BusyKey,
  clampNumber,
  createPathGroups,
  dataValidityCopy,
  errorText,
  isActiveState,
  LAYOUT_KEYS,
  LIVE_RUN_STATES,
  nodePaths,
  persistLayout,
  progressForCounts,
  proxyLabel,
  readRecentView,
  readStoredNumber,
  RECENT_VIEW_KEY,
  RECENT_VIEW_OPTIONS,
  recentRequestCount,
  recentRequestRate,
  recentStatusLabel,
  RecentView,
  removeCreatedPathGroups,
  TOP_PANE,
  TREE_PANE,
} from "./workbenchPageModel";
import { WorkbenchControlResults } from "./WorkbenchControlResults";
import { createWorkbenchRecentColumns } from "./workbenchRecentColumns";
import { createWorkbenchMenus } from "./workbenchMenus";
import {
  renderWorkbenchTreeNode,
  type WorkbenchTreeRowContext,
} from "./workbenchTreeRow";

// Cached query data outlives a page mount. Never restart its ordering clock on navigation.
let sourceSeq = 0;
const nextSourceRequestSeq = () => ++sourceSeq;
const workbenchResponseSeq = new WeakMap<object, number>();

function abortedRequestError(): Error {
  const error = new Error("请求已取消");
  error.name = "AbortError";
  return error;
}

const RECENT_PAGE_SIZE_OPTIONS = [20, 50, 100] as const;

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
  const [recentPage, setRecentPage] = useState(1);
  const [recentPageSize, setRecentPageSize] = useState(20);
  const [treeSearch, setTreeSearch] = useState("");
  const [treeSelectionMode, setTreeSelectionMode] = useState(false);
  const [selectedNodeIds, setSelectedNodeIds] = useState<Set<string>>(new Set());
  const [recentMoreOpen, setRecentMoreOpen] = useState(false);
  const [scopeMenuOpen, setScopeMenuOpen] = useState(false);
  const [recentDisplayOpen, setRecentDisplayOpen] = useState(false);
  const recentToolbarRef = useRef<HTMLDivElement | null>(null);
  const recentMoreTriggerRef = useRef<HTMLButtonElement | null>(null);
  const recentTableRef = useRef<HTMLTableElement | null>(null);
  const recentScrollRef = useRef<HTMLDivElement | null>(null);
  const [setStickyFooterElement, stickyFooterHeight] = useStickyFooterHeight();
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
    focusMode: "pointer" | "keyboard";
    returnFocus: HTMLElement | null;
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

  const systemQuery = useQuery({
    queryKey: ["system"],
    queryFn: ({ signal }) => getSystemInfo(signal),
  });
  const readOnly = Boolean(systemQuery.data?.runtime.read_only);
  const control = useWorkbenchControl({ readOnly, showToast });
  const latestTreeRef = useRef<{ seq: number; data: WorkbenchTreePayload } | null>(
    null,
  );
  const latestRecentRef = useRef(
    new Map<string, { seq: number; data: WorkbenchRecentPage }>(),
  );
  const recentFailuresRef = useRef({ key: "", count: 0 });
  const fastConfirmUntil = useMemo(
    () => activeFastConfirmUntil(control.entries),
    [control.entries],
  );
  const treeQuery = useQuery({
    queryKey: ["workbench-tree"],
    queryFn: async ({ signal }) => {
      const controlSeq = control.beginQueryFetch();
      const sourceSeq = nextSourceRequestSeq();
      const data = await getWorkbenchTree(signal);
      if (signal.aborted) throw abortedRequestError();
      const latest = latestTreeRef.current;
      if (latest && sourceSeq < latest.seq) {
        workbenchResponseSeq.set(latest.data, latest.seq);
        return latest.data;
      }
      latestTreeRef.current = { seq: sourceSeq, data };
      workbenchResponseSeq.set(data, sourceSeq);
      control.reconcileTreeData(data, controlSeq);
      return data;
    },
    refetchInterval: WORKBENCH_POLL.treeCalibrationMs,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: "always",
    refetchOnReconnect: "always",
    structuralSharing: false,
  });
  const recentOffset = (Math.max(1, recentPage) - 1) * recentPageSize;
  const recentKey = `${scope}\u0000${queryValue}\u0000${recentPageSize}\u0000${recentOffset}`;
  const recentQuery = useQuery({
    queryKey: ["workbench-recent", scope, queryValue, recentPageSize, recentOffset],
    queryFn: async ({ signal }) => {
      const controlSeq = control.beginQueryFetch();
      const sourceSeq = nextSourceRequestSeq();
      let data: WorkbenchRecentPage;
      try {
        data = await getWorkbenchRecent(
          {
            scope,
            q: queryValue || undefined,
            limit: recentPageSize,
            offset: recentOffset,
          },
          signal,
        );
        if (!signal.aborted) recentFailuresRef.current = { key: recentKey, count: 0 };
      } catch (error) {
        if (!signal.aborted) {
          const previous = recentFailuresRef.current;
          recentFailuresRef.current = {
            key: recentKey,
            count: previous.key === recentKey ? previous.count + 1 : 1,
          };
        }
        throw error;
      }
      if (signal.aborted) throw abortedRequestError();
      const latest = latestRecentRef.current.get(recentKey);
      if (latest && sourceSeq < latest.seq) {
        workbenchResponseSeq.set(latest.data, latest.seq);
        return latest.data;
      }
      latestRecentRef.current.set(recentKey, { seq: sourceSeq, data });
      workbenchResponseSeq.set(data, sourceSeq);
      control.reconcileRecentData(data, controlSeq);
      return data;
    },
    retry: false,
    refetchInterval: (query) => {
      const items = query.state.data?.items ?? [];
      return workbenchRecentPollMs({
        failures:
          recentFailuresRef.current.key === recentKey
            ? recentFailuresRef.current.count
            : 0,
        hasActive: items.some((item) => LIVE_RUN_STATES.has(item.state)),
      });
    },
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: "always",
    refetchOnReconnect: "always",
    placeholderData: (previous) => previous,
    structuralSharing: false,
  });
  const liveStateQuery = useWorkbenchState(undefined, true, {
    fastConfirmUntil,
    control,
  });
  const liveState = liveStateQuery.isError ? undefined : liveStateQuery.data;
  const mergedTree = useMemo(
    () =>
      treeQuery.data && liveState
        ? mergeWorkbenchTree(treeQuery.data, liveState, control.entries)
        : null,
    [control.entries, treeQuery.data, liveState],
  );
  const mergedRecent = useMemo(
    () =>
      recentQuery.data && liveState
        ? mergeWorkbenchRecent(recentQuery.data, liveState, control.entries)
        : null,
    [control.entries, recentQuery.data, liveState],
  );
  const liveRunKey = mergedTree?.runKey ?? "";
  const liveBuildKey = mergedTree?.buildKey ?? "";
  const recentRunKey = recentQuery.isPlaceholderData
    ? ""
    : (mergedRecent?.runKey ?? "");
  const refetchTree = treeQuery.refetch;
  const refetchRecent = recentQuery.refetch;
  const refetchLiveState = liveStateQuery.refetch;
  const calibrateWorkbenchData = useCallback(() => {
    void refetchTree({ cancelRefetch: false });
    void refetchRecent({ cancelRefetch: false });
    void refetchLiveState({ cancelRefetch: false });
  }, [refetchLiveState, refetchRecent, refetchTree]);

  useEffect(() => {
    if (liveRunKey || liveBuildKey) {
      void refetchTree({ cancelRefetch: false });
    }
  }, [liveRunKey, liveBuildKey, refetchTree]);

  useEffect(() => {
    if (liveRunKey || recentRunKey) {
      void refetchRecent({ cancelRefetch: false });
    }
  }, [liveRunKey, recentRunKey, refetchRecent]);

  useEffect(() => {
    if (liveBuildKey)
      void queryClient.invalidateQueries({ queryKey: ["workbench-task-rules"] });
  }, [liveBuildKey, queryClient]);

  const rawStateTree = mergedTree?.tree ?? treeQuery.data;
  const stateTree = useMemo(
    () =>
      rawStateTree
        ? applyWorkbenchControlToTree(rawStateTree, control.entries)
        : rawStateTree,
    [rawStateTree, control.entries],
  );
  const baseNodes = useMemo(() => stateTree?.nodes ?? [], [stateTree]);
  const rawVisibleRecent = mergedRecent?.page ?? recentQuery.data;
  const baseVisibleRecent = useMemo(
    () =>
      rawVisibleRecent
        ? applyWorkbenchControlToRecent(rawVisibleRecent, control.entries)
        : rawVisibleRecent,
    [rawVisibleRecent, control.entries],
  );
  const baseRecentItems = useMemo(
    () => baseVisibleRecent?.items ?? [],
    [baseVisibleRecent],
  );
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
  const autoRunSelectionRef = useRef(false);
  const autoSelectionRef = useRef<{ nodeId: string | null; taskId: string } | null>(
    null,
  );
  const autoCandidate =
    !autoRunSelectionRef.current &&
    !continueTaskId &&
    !requestedTaskId &&
    !requestedNodeId &&
    !selectedNodeId &&
    !selectedTaskId &&
    recentQuery.isSuccess &&
    !recentQuery.isPlaceholderData
      ? (baseRecentItems.find((item) => ACTIVE_TASK_STATES.has(item.state)) ??
        (baseRecentItems.length === 1 ? baseRecentItems[0] : undefined))
      : undefined;
  const effectiveSelectedTaskId = selectedTaskId ?? autoCandidate?.task_id ?? null;
  const preliminarySelectedNode =
    baseNodes.find((node) => node.node_id === selectedNodeId) ?? null;
  const preliminarySelectedRecent =
    baseRecentItems.find((item) => item.task_id === effectiveSelectedTaskId) ?? null;
  const preliminarySelectedState =
    preliminarySelectedRecent?.state ??
    selectedNodeRun(preliminarySelectedNode, effectiveSelectedTaskId)?.state ??
    null;
  const progressIds = useMemo(
    () =>
      workbenchProgressTaskIds({
        nodes: baseNodes,
        treePanelHidden,
        collapsed,
        visibleNodeIds,
        recentItems: baseRecentItems,
        selectedTaskId: effectiveSelectedTaskId,
        selectedState: preliminarySelectedState,
      }),
    [
      baseNodes,
      baseRecentItems,
      collapsed,
      effectiveSelectedTaskId,
      preliminarySelectedState,
      treePanelHidden,
      visibleNodeIds,
    ],
  );
  const treeSourceSeq = treeQuery.data
    ? (workbenchResponseSeq.get(treeQuery.data) ?? 0)
    : 0;
  const recentSourceSeq = recentQuery.data
    ? (workbenchResponseSeq.get(recentQuery.data) ?? 0)
    : 0;
  const selectedActive = Boolean(
    preliminarySelectedState && LIVE_RUN_STATES.has(preliminarySelectedState),
  );
  const progress = useWorkbenchProgress({
    taskIds: progressIds,
    selectedTaskId: selectedActive ? effectiveSelectedTaskId : null,
    nextRequestSeq: nextSourceRequestSeq,
    recentPage: recentQuery.isPlaceholderData ? undefined : recentQuery.data,
    recentRequestSeq: recentSourceSeq,
    treePage: treeQuery.data,
    retainUntilCalibrated: true,
    treeRequestSeq: treeSourceSeq,
    onCalibration: calibrateWorkbenchData,
  });
  const treeProgress = useMemo(
    () =>
      rawStateTree
        ? applyWorkbenchProgressToTree(
            rawStateTree,
            progress.entries,
            treeSourceSeq,
            true,
          )
        : null,
    [progress.entries, rawStateTree, treeSourceSeq],
  );
  const visibleTree = useMemo(() => {
    const base = treeProgress?.value ?? rawStateTree;
    return base ? applyWorkbenchControlToTree(base, control.entries) : base;
  }, [control.entries, rawStateTree, treeProgress]);
  const recentProgress = useMemo(
    () =>
      rawVisibleRecent
        ? applyWorkbenchProgressToRecent(
            rawVisibleRecent,
            progress.entries,
            recentSourceSeq,
            true,
          )
        : null,
    [progress.entries, rawVisibleRecent, recentSourceSeq],
  );
  const visibleRecent = useMemo(() => {
    const base = recentProgress?.value ?? rawVisibleRecent;
    return base ? applyWorkbenchControlToRecent(base, control.entries) : base;
  }, [control.entries, rawVisibleRecent, recentProgress]);
  const progressConflictKey = useMemo(
    () =>
      [
        ...new Set([
          ...(treeProgress?.conflicts ?? []),
          ...(recentProgress?.conflicts ?? []),
        ]),
      ]
        .sort()
        .join("|"),
    [recentProgress, treeProgress],
  );
  useEffect(() => {
    if (progressConflictKey) calibrateWorkbenchData();
  }, [calibrateWorkbenchData, progressConflictKey]);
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
  const recentSelection = useRowSelection(
    recentItems,
    (item) => item.task_id,
    `${scope}\u0000${queryValue}\u0000${recentPageSize}\u0000${recentOffset}`,
  );
  const recentTotal = baseVisibleRecent?.total ?? 0;
  const recentTotalPages = Math.max(1, Math.ceil(recentTotal / recentPageSize));
  const safeRecentPage = clampPage(recentPage, recentTotalPages);
  useEffect(() => {
    if (
      recentQuery.isSuccess &&
      !recentQuery.isPlaceholderData &&
      recentPage !== safeRecentPage
    ) {
      // Clamp an out-of-range page after the total shrinks (for example after cleanup).
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setRecentPage(safeRecentPage);
    }
  }, [
    recentPage,
    recentQuery.isPlaceholderData,
    recentQuery.isSuccess,
    safeRecentPage,
  ]);
  // 首次加载无显式选择时，底部面板默认跟随第一个未结束运行；显式参数或手动点击优先，且只尝试一次。
  useLayoutEffect(() => {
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
  const nodeRun = selectedNodeRun(selectedNode, selectedTaskId);
  // A filtered-out historical run still owns its summary. Never borrow a sibling's counts.
  const detached = useQuery({
    queryKey: ["task", selectedTaskId],
    enabled: Boolean(
      selectedTaskId &&
      !selectedRecent &&
      !nodeRun &&
      recentQuery.isSuccess &&
      !recentQuery.isPlaceholderData,
    ),
    queryFn: ({ signal }) => getTask(selectedTaskId!, signal),
    retry: false,
    refetchInterval: (query) =>
      query.state.data && LIVE_RUN_STATES.has(query.state.data.state)
        ? WORKBENCH_POLL.recentActiveMs
        : false,
  });
  const selectedRun =
    selectedRecent ??
    nodeRun ??
    (selectedTaskId && detached.data?.task_id === selectedTaskId
      ? detached.data
      : null);
  const selectedState = selectedRun?.state ?? null;
  const selectedOutcome = selectedRun?.outcome ?? null;
  const selectedTaskUrl = selectedTaskId
    ? `/tasks/${encodeURIComponent(selectedTaskId)}`
    : null;
  const activeSelected = isActiveState(selectedState);
  const selectedManual =
    (selectedRun?.task_type ? isManualRunType(selectedRun.task_type) : false) ||
    (!selectedRun?.task_type && selectedNode?.rule_kind === "manual");
  const selectedManualStats = manualRunStats(selectedRun?.counts);
  const selectedResultsCleared = Boolean(
    selectedRecent?.cleanup?.results_cleared_at ||
    detached.data?.cleanup?.results_cleared_at,
  );
  const realtimeData = useRealtimeProductList({
    taskId: selectedTaskId,
    active: activeSelected,
    enabled:
      bottomTab === "data" &&
      !bottomCollapsed &&
      previewSettingsReady &&
      !selectedManual,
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
  const hasManualRuns = availableRecentItems.some((item) =>
    isManualRunType(item.task_type),
  );
  const validCount = availableRecentItems.reduce(
    (sum, item) =>
      sum +
      (isManualRunType(item.task_type) ? 0 : Number(item.counts?.valid_products || 0)),
    0,
  );
  const manualRecordCount = availableRecentItems.reduce(
    (sum, item) =>
      sum + (isManualRunType(item.task_type) ? manualRunStats(item.counts).records : 0),
    0,
  );
  const failedCount = availableRecentItems.reduce(
    (sum, item) =>
      sum +
      (isManualRunType(item.task_type)
        ? manualRunStats(item.counts).failed
        : Number(item.counts?.failed_products || 0)),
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
  const visibleSelected = recentSelection.selectedRows;
  const allVisibleSelected =
    recentItems.length > 0 && recentSelection.allSelected(recentItems);
  const recentScopeSummary = summarizeSelection(
    recentSelection.selectedKeys,
    recentItems.map((item) => item.task_id),
  );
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
    setSelectedNodeId(item.node_id);
    setSelectedTaskId(item.task_id);
  }

  function openRecentDetail(item: WorkbenchRecentItem) {
    selectRecent(item);
    if (item.node_id) {
      navigate(`/workbench/tasks/${encodeURIComponent(item.node_id)}?view=data`);
      return;
    }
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

  function handleRecentRowKeyDown(
    event: ReactKeyboardEvent<HTMLElement>,
    item: WorkbenchRecentItem,
  ) {
    if (event.key !== "ContextMenu" && !(event.shiftKey && event.key === "F10")) {
      return;
    }
    event.preventDefault();
    const rect = event.currentTarget.getBoundingClientRect();
    setRecentMenu({
      x: Math.min(window.innerWidth - 270, rect.left + Math.max(0, rect.width - 48)),
      y: rect.bottom - 4,
      item,
      focusMode: "keyboard",
      returnFocus:
        event.currentTarget instanceof HTMLElement ? event.currentTarget : null,
    });
  }

  function openRecentMenu(
    event: ReactMouseEvent<HTMLElement>,
    item: WorkbenchRecentItem,
  ) {
    if (shouldYieldNativeContextMenu(event)) return;
    event.preventDefault();
    event.stopPropagation();
    selectRecent(item);
    setRecentMenu({
      x: event.clientX,
      y: event.clientY,
      item,
      focusMode: "pointer",
      returnFocus:
        document.activeElement instanceof HTMLElement ? document.activeElement : null,
    });
  }

  function closeRecentMenu(restoreFocus: boolean) {
    const current = recentMenu;
    setRecentMenu(null);
    if (restoreFocus && current?.returnFocus?.isConnected) {
      current.returnFocus.focus({ preventScroll: true });
    }
  }

  function changeRecentScope(next: "recent" | "running" | "removed") {
    setScope(next);
    setRecentPage(1);
  }

  function applyRecentQuery(next: string) {
    setQueryValue(next);
    setRecentPage(1);
  }

  function changeRecentPageSize(next: number) {
    setRecentPageSize(next);
    setRecentPage(1);
  }

  function openNodeDetail(node: WorkbenchNode) {
    selectNode(node);
    if (node.node_type === "group") {
      toggleGroupCollapsed(node.node_id);
      return;
    }
    navigate(`/workbench/tasks/${encodeURIComponent(node.node_id)}`);
  }

  function recentRowBusy(item: WorkbenchRecentItem): boolean {
    return (
      control.isBusy(item.task_id) ||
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
      recentSelection.clear();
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
      const taskIds = await collectRunningTaskIds((params) =>
        getWorkbenchRecent(params),
      );
      if (taskIds.length === 0) {
        showToast("info", "当前没有正在进行的运行。");
        return;
      }
      await control.controlTasks(taskIds, "pause");
    } catch (error) {
      showToast("error", `读取运行中任务失败：${errorText(error)}`);
    } finally {
      setActionBusy("");
    }
  }

  function exportSelectedResult() {
    if (!exportTaskId) return;
    window.location.href = taskExportUrl(exportTaskId);
  }

  async function exportWorkbenchTaskResult(nodeId: string) {
    const node = nodesById.get(nodeId);
    if (node?.node_type === "task") {
      const canExport = node.data_exportable ?? node.data_validity === "CURRENT";
      if (!canExport) {
        showToast(
          "info",
          node.data_validity === "STALE_RULE"
            ? "当前数据来自旧规则，请到任务详情「数据」页签导出旧规则数据。"
            : "当前没有可导出的完整正式数据，请到任务详情「数据」页签查看。",
        );
        return;
      }
    }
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
    await control.controlTask(task, action);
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
      await control.controlTasks([...bulkPauseIds], "pause");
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
      recentSelection.clear();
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

  const { createMenuContent, groupMenuContent, taskMenuContent, recentMenuGroups } =
    createWorkbenchMenus({
      children,
      collapsed,
      readOnly,
      formBusy,
      scope,
      nodesById,
      navigate,
      openGroupDialogAt,
      openTaskDialogAt,
      openBulkImportAt,
      toggleGroupCollapsed,
      openRenameDialog,
      openMoveDialog,
      openDissolveDialog,
      openEditTask,
      openAttachRun,
      openRunConfig,
      selectNode,
      selectRecent,
      setBottomTab,
      setBottomCollapsed,
      setCloneTarget,
      setRuleDrawerNode,
      setCleanupTarget,
      runNode,
      controlTask,
      controlBusy: control.isBusy,
      exportWorkbenchTaskResult,
      restoreItem,
      dismissItem,
    });
  const {
    standardRecentColumns,
    fieldRecentColumns,
    cardColumns,
    cardSummaryKeys,
    cardDetailedKeys,
  } = createWorkbenchRecentColumns({
    recentRowBusy,
    recentMenuGroups,
    selectRecent,
    controlPending: control.isBusy,
  });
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
  const { viewMode: recentViewMode, setViewMode: setRecentViewMode } = useViewMode(
    tableViewModeKey("workbench-recent"),
  );
  const { cardDisplayMode, setCardDisplayMode } = useCardDisplayMode(
    tableCardDisplayModeKey("workbench-recent"),
  );
  const recentCardView = recentViewMode === "card";
  const recentToolbarTier = useToolbarTier(recentToolbarRef);
  const recentFit = useColumnAutoFit<string>({
    tableRef: recentTableRef,
    columns: recentTable.autoFitColumns,
    setWidth: recentTable.setWidth,
  });
  const recentDrag = useColumnOrderDrag<string>({
    getLabel: (key) => {
      const column = recentTable.allColumns.find((item) => item.key === key);
      if (!column) return key;
      return (
        column.label ?? (typeof column.header === "string" ? column.header : column.key)
      );
    },
    onMove: (key, targetKey, edge) => recentTable.moveColumnTo(key, targetKey, edge),
  });
  const sortedRecentItems = recentTable.sortRows(recentItems);
  const recentSort = recentTable.sort;
  const recentSortColumn = recentSort
    ? recentTable.allColumns.find((column) => column.key === recentSort.key)
    : undefined;
  const recentSortBadge = recentSort
    ? `${recentSortColumn?.label ?? "自定义"} ${
        recentSort.direction === "asc" ? "↑" : "↓"
      }`
    : "按启动时间";
  const recentFitUnavailableReason = recentCardView
    ? "当前为卡片视图，切换到表格视图后可用"
    : recentQuery.isPending
      ? "正在读取运行，加载完成后可用"
      : null;
  const recentSelectionConfig = {
    selection: recentSelection,
    selectAllLabel: allVisibleSelected
      ? `取消本页已选 ${recentItems.length} 个运行`
      : `选择本页全部 ${recentItems.length} 个运行`,
    rowLabel: (item: WorkbenchRecentItem) => `选择运行 ${item.task_id}`,
  };
  const recentScopeItems: SelectionScopeItem[] = [
    {
      key: "toggle-page",
      label: allVisibleSelected
        ? `取消本页已选（${recentItems.length}）`
        : `全选本页（${recentItems.length}）`,
      icon: <ListChecks size={14} aria-hidden="true" />,
      disabled: recentItems.length === 0,
      disabledReason: "当前页没有可选择的运行",
      description: allVisibleSelected
        ? `从选择中移除当前页 ${recentItems.length} 个运行`
        : `将当前页 ${recentItems.length} 个运行加入选择`,
      onSelect: () => recentSelection.toggleVisible(recentItems),
    },
    {
      key: "invert-page",
      label: `反选本页（${recentItems.length}）`,
      icon: <RefreshCw size={14} aria-hidden="true" />,
      disabled: recentItems.length === 0,
      disabledReason: "当前页没有可选择的运行",
      description:
        visibleSelected.length === 0
          ? `当前页未选，将选中全部 ${recentItems.length} 个运行`
          : visibleSelected.length === recentItems.length
            ? "当前页已全选，将全部取消"
            : `当前页已选 ${visibleSelected.length} 个，取消 ${visibleSelected.length} 个并选中其余 ${recentItems.length - visibleSelected.length} 个`,
      onSelect: () => recentSelection.invertVisible(recentItems),
    },
  ];
  const recentBulkActions: BulkAction[] = [
    {
      key: "pause",
      label: "暂停所选",
      icon: <Pause size={13} aria-hidden="true" />,
      disabled: readOnly || bulkPauseIds.length === 0 || actionBusy === "pause:bulk",
      disabledReason: readOnly
        ? "只读预览不能暂停运行"
        : bulkPauseIds.length === 0
          ? "所选没有正在进行的运行"
          : undefined,
      onClick: () => void pauseSelected(),
    },
    {
      key: "cleanup",
      label: "清理所选…",
      icon: <Trash2 size={13} aria-hidden="true" />,
      disabled: readOnly || visibleSelected.length === 0,
      disabledReason: readOnly ? "只读预览不能清理运行数据" : undefined,
      onClick: () =>
        setCleanupTarget({
          kind: "runs",
          taskIds: visibleSelected.map((item) => item.task_id),
          name: `${visibleSelected.length} 个运行`,
        }),
    },
    {
      key: "dismiss",
      label: "从最近隐藏",
      icon: <PanelBottomClose size={13} aria-hidden="true" />,
      disabled:
        readOnly ||
        bulkRemoveBlocked ||
        actionBusy === "dismiss:bulk" ||
        visibleSelected.length === 0,
      disabledReason: readOnly
        ? "只读预览不能隐藏最近运行"
        : bulkRemoveBlocked
          ? "所选包含未结束运行，结束后才能隐藏"
          : undefined,
      onClick: () => void dismissSelected(),
    },
  ];
  const recentInlineScope = !recentCardView && recentToolbarTier !== "compact";
  const recentInlineDisplay = !recentCardView && recentToolbarTier !== "compact";
  const recentInlineResetSort =
    !recentCardView && recentToolbarTier !== "compact" && !recentTable.sortIsDefault;
  const recentInlineDensity = !recentCardView && recentToolbarTier === "wide";
  const recentInlineViewMode = !recentCardView && recentToolbarTier === "wide";
  const recentMoreItems: ToolbarMoreSheetItem[] = [];
  if (!recentInlineScope) {
    recentMoreItems.push({
      id: "selection-scope",
      label: "选择范围",
      icon: <ListChecks size={16} aria-hidden="true" />,
      description: "全选本页、反选本页与已选摘要",
      onSelect: () => {
        setRecentDisplayOpen(false);
        setScopeMenuOpen(true);
      },
    });
  }
  if (!recentInlineDisplay) {
    recentMoreItems.push({
      id: "display-options",
      label: "显示选项",
      icon: <SlidersHorizontal size={16} aria-hidden="true" />,
      description: "列显隐、列顺序与列宽",
      onSelect: () => {
        setScopeMenuOpen(false);
        setRecentDisplayOpen(true);
      },
    });
  }
  if (!recentInlineResetSort && !recentTable.sortIsDefault) {
    recentMoreItems.push({
      id: "reset-sort",
      label: "重置排序",
      icon: <RotateCcw size={16} aria-hidden="true" />,
      description: "恢复默认排序顺序",
      onSelect: () => recentTable.resetSort(),
    });
  }
  if (recentCardView) {
    recentMoreItems.push({
      id: "select-page",
      label: allVisibleSelected
        ? `取消本页已选（${recentItems.length}）`
        : `选择本页全部（${recentItems.length}）`,
      icon: <ListChecks size={16} aria-hidden="true" />,
      description: allVisibleSelected
        ? `从选择中移除当前页 ${recentItems.length} 个运行`
        : `将当前页 ${recentItems.length} 个运行加入选择`,
      disabled: recentItems.length === 0,
      disabledReason: "当前页没有可选择的运行",
      onSelect: () => recentSelection.toggleVisible(recentItems),
    });
  }
  const recentMoreHasSections =
    recentCardView || !recentInlineDensity || !recentInlineViewMode;
  const recentMorePlan = planToolbarOverflow(recentMoreItems, recentMoreHasSections);
  const recentSortableColumns = recentTable.allColumns.filter(
    (column) => column.sortable && typeof column.sortValue === "function",
  );
  const recentCardSortValue =
    recentSort && recentSortableColumns.some((column) => column.key === recentSort.key)
      ? `${recentSort.key}:${recentSort.direction}`
      : "";

  function changeRecentView(next: RecentView) {
    setRecentView(next);
    setRecentMoreOpen(false);
    try {
      localStorage.setItem(RECENT_VIEW_KEY, next);
    } catch {
      // The in-memory view still works when storage is unavailable.
    }
    standardRecentTable.setSort(null);
    fieldRecentTable.setSort(null);
  }

  function changeRecentViewMode(next: "table" | "card") {
    setRecentViewMode(next);
    setRecentMoreOpen(false);
  }

  function handleCardSortChange(value: string) {
    if (!value) {
      recentTable.setSort(null);
      return;
    }
    const [key, direction] = value.split(":");
    if (!key || (direction !== "asc" && direction !== "desc")) return;
    recentTable.setSort({ key, direction });
    setRecentMoreOpen(false);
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
  const detailCounts = selectedRun?.counts ?? {};
  const selectedProgress = progressForCounts(detailCounts);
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

  const treeRowContext: WorkbenchTreeRowContext = {
    actionBusy,
    children,
    collapsed,
    draggedNodeId,
    dropTarget,
    groupAttention,
    handleNodeDragLeave,
    handleNodeDragOver,
    handleNodeDrop,
    handleTreeDragEnd,
    handleTreeDragStart,
    openNodeDetail,
    openNodeMenu,
    openRunConfig,
    paths,
    readOnly,
    runNode,
    searchNeedle,
    selectedNodeId,
    selectedNodeIds,
    selectNode,
    setSelectedNodeId,
    setSelectedTaskId,
    setTreeMenu,
    taskNodeIdsUnder,
    toggleGroupCollapsed,
    toggleNodeSelection,
    toggleSubtreeSelection,
    treeDensity,
    treeSelectionMode,
    treeSummaries,
    visibleNodeIds,
  };

  const controlNotices = useMemo(() => {
    const list: Array<{
      taskId: string;
      tone: "info" | "warning" | "danger";
      text: string;
      dismissible: boolean;
    }> = [];
    const batchOps = new Set(control.batch.map((row) => row.opSeq));
    for (const entry of Object.values(control.entries)) {
      if (batchOps.has(entry.opSeq)) continue;
      if (entry.notice) {
        list.push({
          taskId: entry.taskId,
          tone: entry.notice.tone,
          text: entry.notice.text,
          dismissible: Boolean(entry.notice.dismissible),
        });
        continue;
      }
      const hint = controlHintForEntry(entry);
      if (hint) {
        list.push({
          taskId: entry.taskId,
          tone: "info",
          text: hint,
          dismissible: false,
        });
      }
    }
    return list;
  }, [control.entries, control.batch]);
  const controlNoticeTone = controlNotices.some((notice) => notice.tone === "danger")
    ? "danger"
    : controlNotices.some((notice) => notice.tone === "warning")
      ? "warning"
      : "info";

  function renderNode(
    treeNode: WorkbenchNode,
    depth: number,
    onNavigate?: (event: ReactKeyboardEvent<HTMLButtonElement>) => void,
  ): ReactNode {
    return renderWorkbenchTreeNode(treeRowContext, treeNode, depth, onNavigate);
  }

  return (
    <div
      className="flex min-h-[calc(100vh-3.5rem)] flex-col xl:h-[calc(100vh-3.5rem)]"
      style={{ "--sticky-footer-height": `${stickyFooterHeight}px` } as CSSProperties}
    >
      <h1 className="sr-only">采集工作台</h1>
      {readOnly ? (
        <p className="border-b border-line bg-info-soft px-2.5 py-1.5 text-xs text-info">
          只读预览：只能查看任务目录、最近运行和运行事件；新建、开始采集、控制和隐藏入口已禁用。
        </p>
      ) : null}
      {control.batch.length > 0 && (
        <div className="border-b border-line px-2.5 py-1" data-p1-notice>
          <WorkbenchControlResults
            rows={control.batch}
            open={control.batchOpen}
            onOpenChange={control.setBatchOpen}
          />
        </div>
      )}
      {controlNotices.length ? (
        <div
          className="border-b border-line bg-surface-muted px-2.5 py-2"
          data-p1-notice
        >
          <InlineNotice tone={controlNoticeTone} title="操作反馈">
            <ul className="space-y-1">
              {controlNotices.map((notice) => (
                <li key={notice.taskId} data-p1-notice-item={notice.taskId}>
                  <span className="font-medium">
                    {`${notice.taskId}：${notice.text}`}
                  </span>
                  {notice.dismissible ? (
                    <Button
                      variant="secondary"
                      size="sm"
                      className="ml-2"
                      onClick={() => control.dismissNotice(notice.taskId)}
                    >
                      关闭提示
                    </Button>
                  ) : null}
                </li>
              ))}
            </ul>
          </InlineNotice>
        </div>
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
                    <span title="当前列表商品任务有效商品合计；已清理结果不计入">
                      有效商品{" "}
                      <b className="font-semibold text-ink-2 tabular">
                        {recentQuery.isPending ? "—" : formatNumber(validCount)}
                      </b>
                    </span>
                    {hasManualRuns ? (
                      <span title="当前列表通用采集记录合计；人工运行按 records 计">
                        通用记录{" "}
                        <b className="font-semibold text-ink-2 tabular">
                          {recentQuery.isPending
                            ? "—"
                            : formatNumber(manualRecordCount)}
                        </b>
                      </span>
                    ) : null}
                    <span title="当前列表失败合计；已清理结果不计入">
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

              <div
                ref={recentToolbarRef}
                role="toolbar"
                aria-label="最近运行工具栏"
                className="flex flex-wrap items-center gap-2 px-2.5 py-1.5"
              >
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
                      onClick={() => changeRecentScope(value)}
                    >
                      {label}
                      <span className="tabular text-[10.5px] opacity-75">
                        {recentQuery.isPending ? "—" : formatNumber(count)}
                      </span>
                    </button>
                  ))}
                </div>
                {recentToolbarTier === "wide" && !recentCardView ? (
                  <span className="hidden text-[10.5px] text-ink-3 sm:inline">
                    双击打开任务详情 · 右键或 ⋯ 操作
                  </span>
                ) : null}
                <div className="ml-auto flex min-w-0 flex-wrap items-center justify-end gap-1.5">
                  {recentInlineViewMode ? (
                    <ViewModeToggle
                      value={recentViewMode}
                      onChange={changeRecentViewMode}
                      className="h-7 lg:h-7"
                    />
                  ) : null}
                  {recentInlineDensity ? (
                    <TableViewToggle
                      value={recentView}
                      options={RECENT_VIEW_OPTIONS}
                      onChange={changeRecentView}
                      size="sm"
                    />
                  ) : null}
                  <SelectionScopeMenu
                    showTrigger={recentInlineScope}
                    open={scopeMenuOpen}
                    onOpenChange={setScopeMenuOpen}
                    anchorRef={recentInlineScope ? undefined : recentMoreTriggerRef}
                    items={recentScopeItems}
                    summary={recentScopeSummary}
                    note="服务端分页仅支持选择当前页；跨页选择暂不支持。"
                    triggerClassName="h-7 text-[11px]"
                    onBeforeOpen={() => {
                      setRecentDisplayOpen(false);
                      setRecentMoreOpen(false);
                    }}
                  />
                  {recentInlineResetSort ? (
                    <button
                      type="button"
                      className="inline-flex h-7 shrink-0 items-center gap-1 rounded-control border border-line-strong bg-surface px-2 text-[11px] font-medium text-ink transition-colors hover:bg-surface-muted"
                      onClick={() => recentTable.resetSort()}
                    >
                      <RotateCcw size={12} aria-hidden="true" />
                      重置排序
                    </button>
                  ) : null}
                  <TableDisplayOptions
                    mode="full"
                    prefs={recentTable}
                    columns={recentTable.allColumns}
                    fit={recentFit}
                    fitUnavailableReason={recentFitUnavailableReason}
                    showTrigger={recentInlineDisplay}
                    open={recentDisplayOpen}
                    onOpenChange={(open) => {
                      setRecentDisplayOpen(open);
                      if (open) setScopeMenuOpen(false);
                    }}
                    anchorRef={recentInlineDisplay ? undefined : recentMoreTriggerRef}
                    triggerClassName="h-7 gap-1 px-2 text-[11px]"
                  />
                  <SearchInput
                    className="w-32 sm:w-44 lg:w-56"
                    density="sm"
                    value={queryDraft}
                    placeholder="搜索运行、站点或位置"
                    aria-label="搜索最近运行"
                    onChange={(event) => setQueryDraft(event.target.value)}
                    onBlur={() => applyRecentQuery(queryDraft.trim())}
                    onKeyDown={(event) => {
                      if (event.key === "Enter") applyRecentQuery(queryDraft.trim());
                    }}
                    onClear={() => {
                      setQueryDraft("");
                      applyRecentQuery("");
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
                  {recentMorePlan.inlineItem ? (
                    <ToolbarInlineAction
                      item={recentMorePlan.inlineItem}
                      className="h-7 px-2 text-[11px]"
                    />
                  ) : null}
                  <ToolbarMoreSheet
                    open={recentMoreOpen}
                    onOpenChange={setRecentMoreOpen}
                    items={recentMorePlan.moreItems}
                    triggerRef={recentMoreTriggerRef}
                    showTrigger={recentMorePlan.showMore}
                    label="更多操作"
                    title="更多操作"
                    triggerLabel="更多"
                    triggerClassName="h-7 gap-1 px-2 text-[11px]"
                    onBeforeOpen={() => {
                      setScopeMenuOpen(false);
                      setRecentDisplayOpen(false);
                    }}
                  >
                    {!recentCardView && !recentInlineDensity ? (
                      <div className="flex flex-col gap-2 rounded-control border border-line bg-surface-muted p-3">
                        <span className="text-xs font-semibold text-ink-3">
                          列表视图
                        </span>
                        <TableViewToggle
                          value={recentView}
                          options={RECENT_VIEW_OPTIONS}
                          onChange={changeRecentView}
                          className="flex w-full [&>div]:flex [&>div]:w-full [&>div>button]:flex-1 [&>span]:hidden"
                        />
                      </div>
                    ) : null}
                    {!recentInlineViewMode || recentCardView ? (
                      <div className="flex flex-col gap-2 rounded-control border border-line bg-surface-muted p-3">
                        <span className="text-xs font-semibold text-ink-3">
                          展示方式
                        </span>
                        <ViewModeToggle
                          value={recentViewMode}
                          onChange={changeRecentViewMode}
                          className="flex w-full [&>button]:flex-1"
                        />
                      </div>
                    ) : null}
                    {recentCardView ? (
                      <>
                        <div className="flex flex-col gap-2 rounded-control border border-line bg-surface-muted p-3">
                          <span className="text-xs font-semibold text-ink-3">
                            卡片显示
                          </span>
                          <CardDisplayModeToggle
                            value={cardDisplayMode}
                            onChange={(mode) => setCardDisplayMode(mode)}
                            className="flex w-full [&>button]:flex-1"
                          />
                        </div>
                        <div className="flex flex-col gap-2 rounded-control border border-line bg-surface-muted p-3">
                          <label
                            className="text-xs font-semibold text-ink-3"
                            htmlFor="workbench-recent-card-sort"
                          >
                            排序
                          </label>
                          <Select
                            id="workbench-recent-card-sort"
                            className="h-9 w-full text-xs"
                            aria-label="排序"
                            value={recentCardSortValue}
                            onChange={(event) =>
                              handleCardSortChange(event.target.value)
                            }
                          >
                            <option value="">默认顺序</option>
                            {recentSortableColumns.flatMap((column) => [
                              <option
                                key={`${column.key}:asc`}
                                value={`${column.key}:asc`}
                              >
                                {column.label ??
                                  (typeof column.header === "string"
                                    ? column.header
                                    : column.key)}{" "}
                                升序
                              </option>,
                              <option
                                key={`${column.key}:desc`}
                                value={`${column.key}:desc`}
                              >
                                {column.label ??
                                  (typeof column.header === "string"
                                    ? column.header
                                    : column.key)}{" "}
                                降序
                              </option>,
                            ])}
                          </Select>
                        </div>
                      </>
                    ) : null}
                  </ToolbarMoreSheet>
                </div>
              </div>
            </div>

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

            <div className="min-h-0 flex-1 overflow-hidden">
              <div className="table-card flex h-full min-h-0 flex-col overflow-clip bg-surface">
                {recentCardView ? (
                  <TableCards
                    caption="最近运行列表"
                    columns={cardColumns}
                    rows={sortedRecentItems}
                    rowKey={(item) => item.task_id}
                    selection={recentSelectionConfig}
                    cardDisplayMode={cardDisplayMode}
                    titleKey="task"
                    summaryKeys={cardSummaryKeys}
                    detailedKeys={cardDetailedKeys}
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
                    rowClassName={(item) =>
                      selectedTaskId === item.task_id ? "bg-accent-soft" : ""
                    }
                    rowAriaLabel={(item) =>
                      `运行 ${item.task_id}，${recentStatusLabel(item)}`
                    }
                    onRowClick={selectRecent}
                    onRowDoubleClick={openRecentDetail}
                    onRowContextMenu={openRecentMenu}
                    onRowKeyDown={handleRecentRowKeyDown}
                    getRowActions={recentMenuGroups}
                    rowBusy={recentRowBusy}
                    rowActionsLabel={(item) => `更多 ${item.task_id} 操作`}
                    onOpenFullDetail={openRecentDetail}
                  />
                ) : (
                  <DataTable
                    key={recentView}
                    caption="最近运行列表"
                    columns={recentTable.visibleColumns}
                    rows={sortedRecentItems}
                    rowKey={(item) => item.task_id}
                    selection={recentSelectionConfig}
                    density={recentView === "fields" ? "compact" : "default"}
                    sort={recentTable.sort}
                    onSort={recentTable.toggleSort}
                    onSortChange={recentTable.setSort}
                    resizeKey={
                      recentView === "fields"
                        ? "workbench-recent-fields"
                        : "workbench-recent"
                    }
                    columnWidths={recentTable.widths}
                    onColumnWidthsChange={recentTable.setWidths}
                    onResetColumnWidths={recentTable.resetWidths}
                    onAutoFitColumn={(key) => {
                      recentFit.fitColumn(key);
                    }}
                    getHeaderDragProps={recentDrag.getHeaderProps}
                    dragLiveMessage={recentDrag.liveMessage}
                    tableRef={recentTableRef}
                    scrollContainerRef={recentScrollRef}
                    fillWidth={recentView !== "fields"}
                    headerTopClassName="top-0"
                    scrollerClassName="min-h-0 flex-1 overflow-auto [scrollbar-gutter:stable]"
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
                    onRowKeyDown={handleRecentRowKeyDown}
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
                )}
                {recentSelection.selectedKeys.size > 0 ? (
                  <BulkActionBar
                    count={recentSelection.selectedKeys.size}
                    noun="个运行"
                    hiddenCount={recentScopeSummary.outsideFilter}
                    showFilterBreakdown={Boolean(queryValue) || scope !== "recent"}
                    invert={{
                      count: recentItems.length,
                      onClick: () => recentSelection.invertVisible(recentItems),
                      disabled: recentItems.length === 0,
                      disabledReason:
                        recentItems.length === 0 ? "当前页没有可选择的运行" : undefined,
                    }}
                    actions={recentBulkActions}
                    onClear={() => recentSelection.clear()}
                    busy={actionBusy === "pause:bulk" || actionBusy === "dismiss:bulk"}
                    busyAction={
                      actionBusy === "pause:bulk"
                        ? "pause"
                        : actionBusy === "dismiss:bulk"
                          ? "dismiss"
                          : undefined
                    }
                    dock="docked"
                  />
                ) : null}
                <TableFooter
                  footerRef={setStickyFooterElement}
                  scrollbar={
                    !recentCardView ? (
                      <TableScrollbar
                        targetRef={recentScrollRef}
                        label="横向滚动最近运行列表"
                      />
                    ) : null
                  }
                  summary={
                    recentTotal === 0
                      ? "共 0 条"
                      : `第 ${recentOffset + 1}–${Math.min(
                          recentOffset + recentPageSize,
                          recentTotal,
                        )} 条，共 ${recentTotal} 条`
                  }
                  pageSize={{
                    value: recentPageSize,
                    options: RECENT_PAGE_SIZE_OPTIONS,
                    onChange: changeRecentPageSize,
                  }}
                  pagination={
                    <TablePagination
                      page={safeRecentPage}
                      totalPages={recentTotalPages}
                      onPageChange={setRecentPage}
                      label="最近运行分页"
                    />
                  }
                />
              </div>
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
                ).map(({ value, label, shortLabel, icon: Icon }) => {
                  const manualData = value === "data" && selectedManual;
                  const resolvedLabel = manualData ? "通用记录" : label;
                  const resolvedShortLabel = manualData ? "记录" : shortLabel;
                  return (
                    <button
                      key={value}
                      type="button"
                      role="tab"
                      aria-label={resolvedLabel}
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
                      <span className="sm:hidden">{resolvedShortLabel}</span>
                      <span className="hidden sm:inline">{resolvedLabel}</span>
                      {value === "logs" && activeSelected ? (
                        <span
                          className="h-1.5 w-1.5 rounded-full bg-success"
                          aria-hidden="true"
                        />
                      ) : null}
                    </button>
                  );
                })}
              </div>
              <div className="flex shrink-0 items-center gap-1.5 px-1.5">
                <span className="hidden max-w-[220px] truncate text-[10.5px] text-ink-3 lg:inline">
                  {selectedLabel || "未选择运行"}
                  {selectedState
                    ? ` · ${taskStatusLabel(selectedState, selectedOutcome)}`
                    : ""}
                </span>
                {bottomTab === "data" && !selectedManual ? (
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
              selectedManual ? (
                <div
                  role="tabpanel"
                  aria-label="通用记录"
                  className="flex min-h-0 flex-1 flex-col"
                >
                  <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-b border-line px-2.5 py-1.5 text-[11px] text-ink-3">
                    <span>
                      通用记录{" "}
                      <b className="text-ink-2 tabular">
                        {formatNumber(selectedManualStats.records)}
                      </b>{" "}
                      条
                    </span>
                    <span>
                      已扫描页{" "}
                      <b className="text-ink-2 tabular">
                        {formatNumber(selectedManualStats.pages)}
                      </b>
                    </span>
                    <span>
                      匹配{" "}
                      <b className="text-ink-2 tabular">
                        {formatNumber(selectedManualStats.matched)}
                      </b>{" "}
                      · 重复{" "}
                      <b className="text-ink-2 tabular">
                        {formatNumber(selectedManualStats.duplicates)}
                      </b>{" "}
                      · 冲突{" "}
                      <b className="text-ink-2 tabular">
                        {formatNumber(selectedManualStats.conflicts)}
                      </b>
                    </span>
                    {selectedTaskUrl ? (
                      <Link
                        className="inline-flex h-7 items-center gap-1 rounded-control border border-line-strong bg-surface px-2 text-xs font-medium text-ink transition-colors hover:bg-surface-muted"
                        to={selectedTaskUrl}
                      >
                        <ExternalLink size={13} aria-hidden="true" />
                        运行详情
                      </Link>
                    ) : null}
                  </div>
                  {selectedTaskId ? (
                    <div className="min-h-0 flex-1 overflow-y-auto p-2.5">
                      <ManualRecordsPreview
                        taskId={selectedTaskId}
                        live={activeSelected}
                        cleared={selectedResultsCleared}
                      />
                    </div>
                  ) : (
                    <p className="px-2.5 py-4 text-xs text-ink-3">
                      从左侧或最近运行选择一条运行，查看通用记录。
                    </p>
                  )}
                </div>
              ) : (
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
              )
            ) : bottomTab === "detail" ? (
              <WorkbenchRunSummaryPanel
                selectedTaskId={selectedTaskId}
                selectedNode={selectedNode}
                selectedRecent={selectedRecent}
                selectedStartedAt={
                  selectedRun?.started_at ||
                  (selectedRun && "created_at" in selectedRun
                    ? selectedRun.created_at
                    : null)
                }
                detachedError={!selectedRun && detached.isError}
                selectedLabel={selectedLabel}
                selectedDefinition={selectedDefinition}
                selectedState={selectedState}
                selectedOutcome={selectedOutcome}
                selectedPath={selectedPath}
                selectedProgress={selectedProgress}
                selectedTaskType={
                  selectedRun?.task_type ?? (selectedManual ? "manual" : null)
                }
                selectedCounts={detailCounts}
                selectedValidity={selectedValidity}
                selectedRequestTotal={selectedRequestTotal}
                selectedRequestRate={selectedRequestRate}
                selectedLive={selectedLive}
                selectedProxy={selectedProxy}
                selectedTaskUrl={selectedTaskUrl}
                onExportTaskResult={exportWorkbenchTaskResult}
                onOpenRuleDrawer={setRuleDrawerNode}
              />
            ) : bottomTab === "config" ? (
              <WorkbenchRunConfigPanel
                key={selectedTaskId ?? "none"}
                taskId={selectedTaskId}
                readOnly={readOnly}
                onSaved={(result) => void handleRunConfigSaved(result)}
              />
            ) : (
              <WorkbenchRunFilesPanel
                selectedNode={selectedNode}
                selectedTaskId={selectedTaskId}
                selectedTaskType={
                  selectedRun?.task_type ?? (selectedManual ? "manual" : null)
                }
                selectedTaskUrl={selectedTaskUrl}
                onExportTaskResult={exportWorkbenchTaskResult}
              />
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
        <RowContextMenu
          x={recentMenu.x}
          y={recentMenu.y}
          targetLabel={`${
            recentMenu.item.definition_name ||
            recentMenu.item.site_key ||
            recentMenu.item.task_id
          } · ${recentMenu.item.task_id} · ${taskStatusLabel(
            recentMenu.item.state,
            recentMenu.item.outcome,
          )}`}
          ariaLabel="最近运行操作"
          groups={recentMenuGroups(recentMenu.item)}
          busy={recentRowBusy(recentMenu.item)}
          focusMode={recentMenu.focusMode}
          onClose={closeRecentMenu}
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
              recentSelection.remove(ids);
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
      {!control.batchOpen && <Toast toast={toast} onDismiss={dismissToast} />}
    </div>
  );
}
