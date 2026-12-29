import { useState } from "react";
import {
  Archive,
  ChevronDown,
  Copy,
  Download,
  FileCode2,
  FileJson,
  FileText,
  FolderOpen,
} from "lucide-react";
import type { TaskSummary } from "../../lib/api";
import {
  diagnosticsUrl,
  getRuleVersionSource,
  getTaskDataDirectory,
  openTaskDataDirectory,
  taskDownloadUrl,
  taskExportUrl,
  type TaskDownloadKind,
} from "../../lib/api";
import { copyText } from "../../lib/clipboard";
import { Button } from "../../components/ui/Button";
import { RowActionsMenu, type RowActionItem } from "../../components/ui/DropdownMenu";

interface RunDownloadActionsProps {
  task: TaskSummary;
  resultsCleared: boolean;
  readOnly: boolean;
  showToast: (tone: "success" | "error" | "info", text: string) => void;
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

function filenameFromDisposition(disposition: string | null, fallback: string): string {
  const match = /filename="?([^";]+)"?/i.exec(disposition ?? "");
  return match?.[1] || fallback;
}

function saveBlob(blob: Blob, filename: string): void {
  const url = URL.createObjectURL(blob);
  const link = document.createElement("a");
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

async function saveDownload(url: string, fallback: string): Promise<string> {
  const response = await fetch(url, { credentials: "same-origin" });
  if (!response.ok) {
    const payload = await response.json().catch(() => null);
    throw new Error(payload?.error?.message || `下载失败（HTTP ${response.status}）`);
  }
  const filename = filenameFromDisposition(
    response.headers.get("Content-Disposition"),
    fallback,
  );
  saveBlob(await response.blob(), filename);
  return filename;
}

function isLocalPage(): boolean {
  const host = window.location.hostname.toLowerCase();
  return (
    host === "localhost" ||
    host === "127.0.0.1" ||
    host === "::1" ||
    host === "[::1]" ||
    host.endsWith(".localhost")
  );
}

function filenameStem(task: TaskSummary): string {
  const site = (task.site_key || task.domain_key || "task")
    .trim()
    .toLowerCase()
    .replace(/^www\./, "")
    .replace(/[^a-z0-9.-]+/g, "-")
    .replace(/^-+|-+$/g, "");
  const moment = new Date(task.started_at || task.created_at);
  const pad = (value: number) => String(value).padStart(2, "0");
  const stamp = Number.isNaN(moment.getTime())
    ? "unknown-time"
    : `${moment.getUTCFullYear()}${pad(moment.getUTCMonth() + 1)}${pad(
        moment.getUTCDate(),
      )}-${pad(moment.getUTCHours())}${pad(moment.getUTCMinutes())}${pad(
        moment.getUTCSeconds(),
      )}Z`;
  return `${site || "task"}-${stamp}`;
}

function fallbackFilename(task: TaskSummary, kind: TaskDownloadKind): string {
  const stem = filenameStem(task);
  const manual = task.task_type === "manual";
  if (kind === "csv") {
    return `${stem}-${task.task_type === "discovery" ? "urls" : manual ? "records" : "products"}.csv`;
  }
  if (kind === "json") {
    return `${stem}-records.json`;
  }
  if (kind === "jsonl") {
    return `${stem}-products.jsonl`;
  }
  return `${stem}-summary.json`;
}

export function RunDownloadActions({
  task,
  resultsCleared,
  readOnly,
  showToast,
}: RunDownloadActionsProps) {
  const [busy, setBusy] = useState(false);
  const discovery = task.task_type === "discovery";
  const manual = task.task_type === "manual";
  const terminal = task.state === "FINISHED" || task.state === "CANCELLED";
  const buttonVariant =
    task.can_continue || task.outcome === "PARTIAL" ? "secondary" : "primary";
  const recoveryPending = task.recovery_state === "EXPORT_PENDING";
  const recoveryHint = "正在恢复已采数据，恢复完成后可下载";
  const primaryKind: TaskDownloadKind = resultsCleared ? "summary" : "csv";
  const primaryLabel = resultsCleared
    ? "下载运行摘要"
    : discovery
      ? "下载 URL CSV"
      : "下载 CSV";
  const localPage = isLocalPage();

  async function download(kind: TaskDownloadKind, label: string) {
    setBusy(true);
    try {
      const filename = await saveDownload(
        taskDownloadUrl(task.task_id, kind),
        fallbackFilename(task, kind),
      );
      showToast("success", `已开始下载${label}：${filename}`);
    } catch (error) {
      showToast("error", `${label}下载失败：${errorText(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function downloadZip() {
    setBusy(true);
    try {
      const filename = await saveDownload(
        taskExportUrl(task.task_id, false),
        `${filenameStem(task)}-run.zip`,
      );
      showToast("success", `已开始下载整包：${filename}`);
    } catch (error) {
      showToast("error", `整包下载失败：${errorText(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function downloadRule() {
    setBusy(true);
    try {
      const ruleId = task.rule?.rule_id ?? task.plan_id;
      const ruleVersion = task.rule?.rule_version ?? task.plan_version;
      const source = await getRuleVersionSource(ruleId, ruleVersion);
      const filename = `${filenameStem(task)}-${
        source.empty ? "rule-template" : "rule"
      }.yaml`;
      saveBlob(
        new Blob([source.content], { type: "text/yaml;charset=utf-8" }),
        filename,
      );
      showToast("success", `已开始下载运行规则：${filename}`);
    } catch (error) {
      showToast("error", `下载运行规则失败：${errorText(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function downloadDiagnosticsBundle() {
    setBusy(true);
    try {
      const filename = await saveDownload(
        diagnosticsUrl({ taskId: task.task_id }),
        `${filenameStem(task)}-diagnostics.zip`,
      );
      showToast("success", `已开始下载诊断包：${filename}`);
    } catch (error) {
      showToast("error", `诊断包下载失败：${errorText(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function openDirectory() {
    setBusy(true);
    try {
      const result = await openTaskDataDirectory(task.task_id);
      showToast("success", `已打开运行数据目录：${result.path}`);
    } catch (error) {
      showToast("error", `打开数据目录失败：${errorText(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function copyDirectoryPath() {
    setBusy(true);
    try {
      const directory = await getTaskDataDirectory(task.task_id);
      await copyText(directory.path);
      showToast("success", `已复制运行数据目录路径：${directory.path}`);
    } catch (error) {
      showToast("error", `复制数据目录路径失败：${errorText(error)}`);
    } finally {
      setBusy(false);
    }
  }

  const downloadItems: RowActionItem[] = [
    {
      key: "zip",
      label: "整包下载（ZIP）",
      icon: <Archive size={14} />,
      disabled: recoveryPending,
      hint: recoveryPending ? recoveryHint : undefined,
      onSelect: () => void downloadZip(),
    },
  ];
  if (manual) {
    downloadItems.push({
      key: "json",
      label: "下载 JSON（通用记录）",
      icon: <FileJson size={14} />,
      disabled: resultsCleared || recoveryPending,
      hint: resultsCleared
        ? "采集结果已清理"
        : recoveryPending
          ? recoveryHint
          : undefined,
      onSelect: () => void download("json", "JSON"),
    });
  } else if (!discovery) {
    downloadItems.push({
      key: "raw",
      label: "下载原始采集数据（JSONL）",
      icon: <FileJson size={14} />,
      disabled: resultsCleared || recoveryPending,
      hint: resultsCleared
        ? "采集结果已清理"
        : recoveryPending
          ? recoveryHint
          : undefined,
      onSelect: () => void download("jsonl", "原始采集数据"),
    });
  }
  if (!resultsCleared) {
    downloadItems.push({
      key: "summary",
      label: "下载运行摘要（JSON）",
      icon: <FileText size={14} />,
      disabled: !terminal,
      hint: terminal ? undefined : "运行结束后可用",
      onSelect: () => void download("summary", "运行摘要"),
    });
  }
  downloadItems.push(
    {
      key: "rule",
      label: "下载本次运行规则（YAML）",
      icon: <FileCode2 size={14} />,
      onSelect: () => void downloadRule(),
    },
    {
      key: "diagnostics",
      label: "下载诊断包（ZIP）",
      icon: <FileText size={14} />,
      onSelect: () => void downloadDiagnosticsBundle(),
    },
  );

  const openDisabledReason = readOnly
    ? "只读服务不能打开服务器目录"
    : !localPage
      ? "仅本机可打开；可复制路径后在文件管理器中打开"
      : undefined;
  const directoryItems: RowActionItem[] = [
    {
      key: "open-directory",
      label: "打开运行数据目录",
      icon: <FolderOpen size={14} />,
      disabled: Boolean(openDisabledReason),
      hint: openDisabledReason,
      onSelect: () => void openDirectory(),
    },
    {
      key: "copy-directory",
      label: "复制数据目录路径",
      icon: <Copy size={14} />,
      onSelect: () => void copyDirectoryPath(),
    },
  ];

  return (
    <div
      role="group"
      aria-label="下载运行结果"
      className="inline-flex shrink-0 [&>button:first-child]:rounded-r-none [&>button:last-child]:rounded-l-none"
    >
      <Button
        onClick={() =>
          void download(
            primaryKind,
            resultsCleared ? "运行摘要" : discovery ? "URL CSV" : "CSV",
          )
        }
        variant={buttonVariant}
        disabled={busy || recoveryPending}
        aria-busy={busy || undefined}
        aria-label={primaryLabel}
        title={recoveryPending ? recoveryHint : primaryLabel}
      >
        <Download size={14} aria-hidden="true" />
        {primaryLabel}
      </Button>
      <RowActionsMenu
        label="更多下载选项"
        groups={[downloadItems, directoryItems]}
        busy={busy}
        trigger={
          <Button
            aria-label="更多下载选项"
            title="更多下载选项"
            variant={buttonVariant}
            aria-busy={busy || undefined}
            className={
              buttonVariant === "primary"
                ? "border-l border-white/30"
                : "-ml-px border-l-0"
            }
          >
            <ChevronDown size={15} aria-hidden="true" />
          </Button>
        }
      />
    </div>
  );
}
