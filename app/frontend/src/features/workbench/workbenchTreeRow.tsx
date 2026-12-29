import {
  Fragment,
  type DragEvent as ReactDragEvent,
  type KeyboardEvent as ReactKeyboardEvent,
  type MouseEvent as ReactMouseEvent,
  type ReactNode,
} from "react";
import { Link } from "react-router-dom";
import {
  Activity,
  ChevronDown,
  ChevronRight,
  CircleAlert,
  Folder,
  GitBranchPlus,
  MoreHorizontal,
  Play,
} from "lucide-react";
import type { WorkbenchNode } from "../../lib/api";
import { cn } from "../../lib/cn";
import { formatNumber } from "../../lib/format";
import type { BusyKey } from "./workbenchPageModel";
import {
  TREE_TONE_BG,
  TREE_TONE_TEXT,
  workbenchTreeActions,
  workbenchTreeSummary,
  type WorkbenchTreeSummary,
} from "./workbenchTreeStatus";
import type { TreeDensity } from "./workbenchTreeView";

export interface WorkbenchTreeMenuAnchor {
  x: number;
  y: number;
  kind: "create" | "row";
  node: WorkbenchNode | null;
}

export type WorkbenchTreeDropTarget =
  { nodeId: string; position: "before" | "after" | "inside" } | "root" | null;

export interface WorkbenchTreeRowContext {
  actionBusy: BusyKey;
  children: Map<string | null, WorkbenchNode[]>;
  collapsed: Set<string>;
  draggedNodeId: string | null;
  dropTarget: WorkbenchTreeDropTarget;
  groupAttention: Map<string, number>;
  handleNodeDragLeave: (
    event: ReactDragEvent<HTMLDivElement>,
    node: WorkbenchNode,
  ) => void;
  handleNodeDragOver: (
    event: ReactDragEvent<HTMLDivElement>,
    node: WorkbenchNode,
  ) => void;
  handleNodeDrop: (event: ReactDragEvent<HTMLDivElement>, node: WorkbenchNode) => void;
  handleTreeDragEnd: () => void;
  handleTreeDragStart: (
    event: ReactDragEvent<HTMLDivElement>,
    node: WorkbenchNode,
  ) => void;
  openNodeDetail: (node: WorkbenchNode) => void;
  openNodeMenu: (event: ReactMouseEvent, node: WorkbenchNode) => void;
  openRunConfig: (taskId: string) => void;
  paths: Map<string, string>;
  readOnly: boolean;
  runNode: (node: WorkbenchNode) => void;
  searchNeedle: string;
  selectedNodeId: string | null;
  selectedNodeIds: Set<string>;
  selectNode: (node: WorkbenchNode) => void;
  setSelectedNodeId: (nodeId: string) => void;
  setSelectedTaskId: (taskId: string | null) => void;
  setTreeMenu: (menu: WorkbenchTreeMenuAnchor | null) => void;
  taskNodeIdsUnder: (nodeId: string) => string[];
  toggleGroupCollapsed: (nodeId: string) => void;
  toggleNodeSelection: (nodeId: string) => void;
  toggleSubtreeSelection: (nodeId: string) => void;
  treeDensity: TreeDensity;
  treeSelectionMode: boolean;
  treeSummaries: Map<string, WorkbenchTreeSummary>;
  visibleNodeIds: Set<string> | null;
}

export function renderWorkbenchTreeNode(
  context: WorkbenchTreeRowContext,
  node: WorkbenchNode,
  depth: number,
  onNavigate?: (event: ReactKeyboardEvent<HTMLButtonElement>) => void,
): ReactNode {
  const {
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
  } = context;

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
  const manualRule = node.rule_kind === "manual";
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
      ? `${manualRule ? "通用采集规则 " : "规则 "}v${definition.rule_version}`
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
    if (manualRule) {
      metaEntries.push({
        key: "manual",
        content: (
          <span
            className="shrink-0 font-medium text-info"
            title="当前规则由通用采集编辑器配置"
          >
            通用采集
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
          {childNodes.map((child) =>
            renderWorkbenchTreeNode(context, child, depth + 1),
          )}
        </div>
      ) : null}
    </div>
  );
}
