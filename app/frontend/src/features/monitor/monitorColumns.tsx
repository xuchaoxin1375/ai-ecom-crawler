import { Link } from "react-router-dom";

import { Badge } from "../../components/ui/Badge";
import type { DataTableColumn } from "../../components/ui/DataTable";
import type {
  OrphanProfileCandidate,
  SystemProcessDetailRow,
  SystemStorageCategory,
  SystemStorageTopDir,
} from "../../lib/api";
import { formatBytes, formatNumber, formatTime } from "../../lib/format";
import { bytesText, percentText, topDirHref, type ProcessRow } from "./monitorModel";

export const PROCESS_COLUMNS: DataTableColumn<ProcessRow>[] = [
  {
    key: "label",
    header: "进程组",
    label: "进程组",
    width: 320,
    hideable: false,
    cell: (row) => <span className="font-medium text-ink">{row.label}</span>,
  },
  {
    key: "count",
    header: "进程数",
    label: "进程数",
    width: 110,
    align: "right",
    sortable: true,
    sortValue: (row) => row.count,
    cell: (row) => <span className="tabular">{formatNumber(row.count)}</span>,
  },
  {
    key: "cpu",
    header: "CPU",
    label: "CPU",
    width: 130,
    align: "right",
    sortable: true,
    sortValue: (row) => row.cpuPercent,
    cell: (row) => <span className="tabular">{percentText(row.cpuPercent)}</span>,
  },
  {
    key: "rss",
    header: "内存 RSS",
    label: "内存 RSS",
    width: 170,
    align: "right",
    sortable: true,
    sortValue: (row) => row.rssBytes,
    cell: (row) => <span className="tabular">{bytesText(row.rssBytes)}</span>,
  },
  {
    key: "peak",
    header: "近 5 分钟峰值",
    label: "近 5 分钟峰值 RSS",
    width: 190,
    align: "right",
    cell: (row) => <span className="tabular">{bytesText(row.peakRssBytes)}</span>,
  },
];

const PROCESS_DETAIL_GROUP_LABELS: Record<string, string> = {
  self: "服务主进程",
  browser: "浏览器子进程",
  opencode: "OpenCode 进程",
  other: "其他子进程",
};

export const PROCESS_DETAIL_COLUMNS: DataTableColumn<SystemProcessDetailRow>[] = [
  {
    key: "pid",
    header: "PID",
    label: "PID",
    width: 96,
    hideable: false,
    sortable: true,
    sortValue: (row) => row.pid,
    cell: (row) => <span className="font-mono tabular">{row.pid}</span>,
  },
  {
    key: "group",
    header: "分组",
    label: "分组",
    width: 150,
    cell: (row) => <span>{PROCESS_DETAIL_GROUP_LABELS[row.group] ?? row.group}</span>,
  },
  {
    key: "task",
    header: "归属任务",
    label: "归属任务",
    width: 280,
    hideable: false,
    cell: (row) =>
      row.task_id ? (
        <Link
          to={`/tasks/${encodeURIComponent(row.task_id)}`}
          className="font-mono text-[13px] text-accent hover:underline"
        >
          {row.task_id}
        </Link>
      ) : (
        <span className="text-ink-3">未登记</span>
      ),
  },
  {
    key: "cpu",
    header: "CPU",
    label: "CPU",
    width: 110,
    align: "right",
    sortable: true,
    sortValue: (row) => row.cpu_percent,
    cell: (row) => <span className="tabular">{percentText(row.cpu_percent)}</span>,
  },
  {
    key: "rss",
    header: "内存 RSS",
    label: "内存 RSS",
    width: 140,
    align: "right",
    sortable: true,
    sortValue: (row) => row.rss_bytes,
    cell: (row) => <span className="tabular">{bytesText(row.rss_bytes)}</span>,
  },
  {
    key: "in_tree",
    header: "在服务树内",
    label: "在服务树内",
    width: 124,
    cell: (row) => (
      <Badge tone={row.in_tree ? "success" : "warning"}>
        {row.in_tree ? "是" : "否"}
      </Badge>
    ),
  },
  {
    key: "registered",
    header: "登记状态",
    label: "登记状态",
    width: 124,
    cell: (row) => (
      <Badge tone={row.registered ? "info" : "neutral"}>
        {row.registered ? "已登记" : "未登记"}
      </Badge>
    ),
  },
];

export function storageCategoryColumns(
  totalBytes: number,
): DataTableColumn<SystemStorageCategory>[] {
  return [
    {
      key: "label",
      header: "类别",
      label: "类别",
      width: 320,
      hideable: false,
      cell: (row) => <span className="font-medium text-ink">{row.label}</span>,
    },
    {
      key: "bytes",
      header: "占用",
      label: "占用",
      width: 220,
      align: "right",
      sortable: true,
      sortValue: (row) => row.bytes,
      cell: (row) => <span className="tabular">{formatBytes(row.bytes)}</span>,
    },
    {
      key: "share",
      header: "占比",
      label: "占比",
      width: 160,
      align: "right",
      cell: (row) => (
        <span className="tabular">
          {percentText(totalBytes > 0 ? (row.bytes / totalBytes) * 100 : null)}
        </span>
      ),
    },
    {
      key: "files",
      header: "文件数",
      label: "文件数",
      width: 200,
      align: "right",
      sortable: true,
      sortValue: (row) => row.files,
      cell: (row) => <span className="tabular">{formatNumber(row.files)}</span>,
    },
  ];
}

export const TOP_DIR_COLUMNS: DataTableColumn<SystemStorageTopDir>[] = [
  {
    key: "path",
    header: "目录",
    label: "目录",
    width: 340,
    hideable: false,
    cell: (row) => {
      const href = topDirHref(row);
      return href ? (
        <Link to={href} className="font-mono text-[13px] text-accent hover:underline">
          {row.path}
        </Link>
      ) : (
        <span className="font-mono text-[13px] text-ink">{row.path}</span>
      );
    },
  },
  {
    key: "kind",
    header: "类型",
    label: "类型",
    width: 140,
    cell: (row) => (
      <Badge tone={row.kind === "build" ? "info" : "neutral"}>
        {row.kind === "build" ? "构建工作区" : "运行目录"}
      </Badge>
    ),
  },
  {
    key: "bytes",
    header: "占用",
    label: "占用",
    width: 140,
    align: "right",
    sortable: true,
    sortValue: (row) => row.bytes,
    cell: (row) => <span className="tabular">{formatBytes(row.bytes)}</span>,
  },
  {
    key: "files",
    header: "文件数",
    label: "文件数",
    width: 110,
    align: "right",
    sortable: true,
    sortValue: (row) => row.files,
    cell: (row) => <span className="tabular">{formatNumber(row.files)}</span>,
  },
  {
    key: "updated",
    header: "最近活动",
    label: "最近活动",
    width: 190,
    align: "right",
    cell: (row) => (
      <span className="tabular">
        {row.updated_at ? formatTime(row.updated_at) : "—"}
      </span>
    ),
  },
];

export const ORPHAN_COLUMNS: DataTableColumn<OrphanProfileCandidate>[] = [
  {
    key: "path",
    header: "目录",
    label: "目录",
    width: 420,
    hideable: false,
    cell: (row) => (
      <Link
        to={`/tasks/${encodeURIComponent(row.task_id)}`}
        className="font-mono text-[13px] text-accent hover:underline"
      >
        {row.path}
      </Link>
    ),
  },
  {
    key: "bytes",
    header: "占用",
    label: "占用",
    width: 170,
    align: "right",
    sortable: true,
    sortValue: (row) => row.bytes,
    cell: (row) => (
      <span
        className="tabular"
        title={row.truncated ? "目录文件数超过扫描上限，占用为下界" : undefined}
      >
        {row.truncated ? `≥ ${formatBytes(row.bytes)}` : formatBytes(row.bytes)}
      </span>
    ),
  },
  {
    key: "files",
    header: "文件数",
    label: "文件数",
    width: 110,
    align: "right",
    cell: (row) => <span className="tabular">{formatNumber(row.files)}</span>,
  },
  {
    key: "modified",
    header: "最后修改",
    label: "最后修改",
    width: 190,
    align: "right",
    cell: (row) => <span className="tabular">{formatTime(row.modified_at)}</span>,
  },
];
