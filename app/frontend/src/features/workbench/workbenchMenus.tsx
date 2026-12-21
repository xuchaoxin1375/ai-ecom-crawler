import {
  ChevronsDownUp,
  ChevronsUpDown,
  Copy,
  Download,
  ExternalLink,
  FileText,
  FolderInput,
  FolderPlus,
  GitBranchPlus,
  ListPlus,
  Pause,
  Pencil,
  Play,
  RotateCcw,
  ShieldCheck,
  SlidersHorizontal,
  Trash2,
  X,
} from "lucide-react";
import type { RowActionItem } from "../../components/ui/DropdownMenu";
import {
  taskExportUrl,
  type WorkbenchNode,
  type WorkbenchRecentItem,
} from "../../lib/api";
import type { WorkbenchCleanupTarget } from "./WorkbenchCleanupDialog";
import type { WorkbenchCloneTarget } from "./WorkbenchCloneDialog";
import type { WorkbenchMenuItem } from "./WorkbenchContextMenu";
import { isActiveState } from "./workbenchPageModel";
import { workbenchTreeActions } from "./workbenchTreeStatus";

interface WorkbenchMenusOptions {
  children: Map<string | null, WorkbenchNode[]>;
  collapsed: Set<string>;
  readOnly: boolean;
  formBusy: string;
  scope: "recent" | "running" | "removed";
  nodesById: Map<string, WorkbenchNode>;
  navigate: (to: string) => void;
  openGroupDialogAt: (parentId: string | null) => void;
  openTaskDialogAt: (parentId: string | null) => void;
  openBulkImportAt: (parentId: string | null) => void;
  toggleGroupCollapsed: (nodeId: string) => void;
  openRenameDialog: (node: WorkbenchNode) => void;
  openMoveDialog: (node: WorkbenchNode) => void;
  openDissolveDialog: (node: WorkbenchNode) => void;
  openEditTask: (node: WorkbenchNode) => void;
  openAttachRun: (item: WorkbenchRecentItem) => void;
  openRunConfig: (taskId: string) => void;
  selectNode: (node: WorkbenchNode) => void;
  selectRecent: (item: WorkbenchRecentItem) => void;
  setBottomTab: (tab: "logs" | "data" | "detail" | "config" | "files") => void;
  setBottomCollapsed: (collapsed: boolean) => void;
  setCloneTarget: (target: WorkbenchCloneTarget) => void;
  setRuleDrawerNode: (node: WorkbenchNode) => void;
  setCleanupTarget: (target: WorkbenchCleanupTarget) => void;
  runNode: (node: WorkbenchNode) => void;
  controlTask: (
    task: { task_id: string },
    action: "pause" | "resume" | "cancel",
  ) => Promise<void>;
  controlBusy: (taskId: string) => boolean;
  exportWorkbenchTaskResult: (nodeId: string) => Promise<void>;
  restoreItem: (item: WorkbenchRecentItem) => Promise<void>;
  dismissItem: (item: WorkbenchRecentItem) => Promise<void>;
}

export function createWorkbenchMenus({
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
  controlBusy,
  exportWorkbenchTaskResult,
  restoreItem,
  dismissItem,
}: WorkbenchMenusOptions) {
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
        disabled: readOnly || controlBusy(run!.task_id),
        onSelect: () => void controlTask(run!, "pause"),
      });
    }
    if (runState === "PAUSED") {
      runItems.push({
        key: "resume",
        label: "继续运行",
        icon: <Play size={14} />,
        disabled: readOnly || controlBusy(run!.task_id),
        onSelect: () => void controlTask(run!, "resume"),
      });
    }
    if (run && isActiveState(runState)) {
      runItems.push({
        key: "cancel",
        label: "取消运行",
        icon: <X size={14} />,
        disabled: readOnly || controlBusy(run.task_id),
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
    const canExportTask = node.data_exportable ?? node.data_validity === "CURRENT";
    const exportHint = canExportTask
      ? undefined
      : node.data_validity === "STALE_RULE"
        ? "数据页签导出"
        : "无当前数据";
    const exportTitle = canExportTask
      ? undefined
      : node.data_validity === "STALE_RULE"
        ? "当前数据来自旧规则；请在任务详情「数据」页签导出旧规则数据。"
        : "当前没有可导出的完整正式数据；请在任务详情「数据」页签查看运行历史。";
    const dataItems: WorkbenchMenuItem[] = [
      {
        key: "task-export",
        label: "导出任务结果",
        icon: <Download size={14} />,
        disabled: !canExportTask,
        hint: exportHint,
        title: exportTitle,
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
        disabled: readOnly || controlBusy(item.task_id),
        onSelect: () => void controlTask(item, "pause"),
      });
    }
    if (item.state === "PAUSED") {
      first.push({
        key: "resume",
        label: "继续运行",
        icon: <Play size={14} />,
        disabled: readOnly || controlBusy(item.task_id),
        onSelect: () => void controlTask(item, "resume"),
      });
    }
    if (active) {
      first.push({
        key: "cancel",
        label: "取消运行",
        icon: <X size={14} />,
        disabled: readOnly || controlBusy(item.task_id),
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

  return {
    createMenuContent,
    groupMenuContent,
    taskMenuContent,
    recentMenuGroups,
  };
}
