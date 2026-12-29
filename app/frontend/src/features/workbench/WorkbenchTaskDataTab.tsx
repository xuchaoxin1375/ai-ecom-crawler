import { useState } from "react";
import { Link } from "react-router-dom";
import { Download, HardDrive, Trash2 } from "lucide-react";
import {
  clearWorkbenchTaskData,
  workbenchTaskExportUrl,
  type WorkbenchTaskData,
  type WorkbenchTaskDataSummary,
  type WorkbenchTaskDetail,
} from "../../lib/api";
import { formatNumber, formatTime } from "../../lib/format";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { ConfirmActionDialog } from "../../components/ui/ConfirmActionDialog";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { InlineNotice } from "../../components/ui/InlineNotice";
import { ManualRecordsPreview } from "../manual/ManualRecordsPreview";
import { TaskCsvPreview } from "../sites/TaskCsvPreview";
import { WorkbenchCleanupDialog } from "./WorkbenchCleanupDialog";

interface WorkbenchTaskDataTabProps {
  nodeId: string;
  detail: WorkbenchTaskDetail;
  readOnly: boolean;
  onChanged: () => void;
}

function requestId(prefix: string): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return `${prefix}-${crypto.randomUUID()}`;
  }
  return `${prefix}-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

function validityLabel(validity: WorkbenchTaskData["validity"]): string {
  if (validity === "CURRENT") return "当前数据";
  if (validity === "STALE_RULE") return "旧规则数据";
  if (validity === "PARTIAL") return "部分数据";
  return "暂无数据";
}

function validityTone(
  validity: WorkbenchTaskData["validity"],
): "success" | "warning" | "danger" | "neutral" {
  if (validity === "CURRENT") return "success";
  if (validity === "STALE_RULE") return "warning";
  if (validity === "PARTIAL") return "warning";
  return "neutral";
}

function summaryCount(
  summary: WorkbenchTaskDataSummary | null,
  manual = false,
): string {
  if (!summary) return "—";
  if (manual) {
    return `${formatNumber(Number(summary.counts.records || 0))} 条记录 · ${formatNumber(
      Number(summary.counts.pages || 0),
    )} 页`;
  }
  return `${formatNumber(Number(summary.counts.valid_products || 0))} 有效 · ${formatNumber(
    Number(summary.counts.failed_products || 0),
  )} 失败`;
}

function SummaryRow({
  label,
  summary,
  manual = false,
}: {
  label: string;
  summary: WorkbenchTaskDataSummary | null;
  manual?: boolean;
}) {
  if (!summary) {
    return (
      <div className="flex flex-wrap items-center gap-2 border-t border-line px-4 py-2.5 text-xs text-ink-3 first:border-t-0">
        <span className="w-20 shrink-0">{label}</span>
        <span>无</span>
      </div>
    );
  }
  return (
    <div className="flex flex-wrap items-center gap-2 border-t border-line px-4 py-2.5 text-xs text-ink-3 first:border-t-0">
      <span className="w-20 shrink-0">{label}</span>
      <Link
        className="font-mono text-xs font-medium text-accent hover:underline"
        to={`/tasks/${encodeURIComponent(summary.task_id)}`}
      >
        {summary.task_id}
      </Link>
      <span>{summaryCount(summary, manual)}</span>
      <span className="ml-auto">
        {summary.finished_at ? formatTime(summary.finished_at) : summary.state}
      </span>
    </div>
  );
}

export function WorkbenchTaskDataTab({
  nodeId,
  detail,
  readOnly,
  onChanged,
}: WorkbenchTaskDataTabProps) {
  const [busy, setBusy] = useState(false);
  const [clearOpen, setClearOpen] = useState(false);
  const [cleanupOpen, setCleanupOpen] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const data = detail.data;
  const manualTask =
    detail.current_run?.task_type === "manual" ||
    detail.latest_production_run?.task_type === "manual" ||
    detail.definition.task_type === "manual";

  if (!data) {
    return (
      <p className="rounded-panel border border-line bg-surface px-4 py-5 text-xs text-ink-3">
        任务数据信息暂时不可用；刷新页面后重试。
      </p>
    );
  }

  const current = data.current;
  const canExportCurrent =
    (data.validity === "CURRENT" || data.validity === "PARTIAL") && Boolean(current);
  const canExportStale =
    data.validity === "STALE_RULE" && Boolean(data.stale_export_run_id);

  async function exportRun(runId: string, partial: boolean) {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      const response = await fetch(workbenchTaskExportUrl(nodeId, partial, runId));
      if (!response.ok) {
        const payload = await response.json().catch(() => null);
        throw new Error(
          payload?.error?.message || `导出失败（HTTP ${response.status}）`,
        );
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
      setNotice("任务数据已开始下载。");
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy(false);
    }
  }

  async function clearData() {
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await clearWorkbenchTaskData(nodeId, {
        request_id: requestId("task-data-clear"),
        reason: "从任务详情清空当前数据",
      });
      setClearOpen(false);
      setNotice("任务当前数据已清空；运行记录和历史文件保留。");
      onChanged();
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy(false);
    }
  }

  return (
    <div className="space-y-4">
      <section className="rounded-panel border border-line bg-surface">
        <header className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-4 py-3">
          <div>
            <h2 className="text-sm font-semibold text-ink">任务当前数据</h2>
            <p className="mt-0.5 text-[11px] leading-5 text-ink-3">
              当前规则下最近一次完整正式运行；试采、定向补采和样本不自动替换。
            </p>
          </div>
          <Badge tone={validityTone(data.validity)} dot={false}>
            {validityLabel(data.validity)}
          </Badge>
        </header>

        {current ? (
          <dl className="grid gap-x-6 gap-y-3 px-4 py-4 text-xs sm:grid-cols-2 lg:grid-cols-4">
            <div>
              <dt className="text-[11px] text-ink-3">来源运行</dt>
              <dd className="mt-0.5 font-mono text-ink">
                <Link
                  className="text-accent hover:underline"
                  to={`/tasks/${encodeURIComponent(current.task_id)}`}
                >
                  {current.task_id}
                </Link>
              </dd>
            </div>
            <div>
              <dt className="text-[11px] text-ink-3">数据量</dt>
              <dd className="mt-0.5 text-ink">{summaryCount(current, manualTask)}</dd>
            </div>
            <div>
              <dt className="text-[11px] text-ink-3">运行规则</dt>
              <dd className="mt-0.5 font-mono text-ink">
                {current.rule_version || "—"}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] text-ink-3">完成时间</dt>
              <dd className="mt-0.5 text-ink">
                {current.finished_at ? formatTime(current.finished_at) : "—"}
              </dd>
            </div>
          </dl>
        ) : (
          <div className="px-4 py-5 text-xs leading-5 text-ink-3">
            {data.validity === "PARTIAL"
              ? "当前规则下还没有完整正式运行；部分结果只作为辅助数据保留。"
              : "还没有可用的完整正式运行。完成一次正式采集后会成为任务当前数据。"}
          </div>
        )}

        {data.validity === "STALE_RULE" ? (
          <p className="mx-4 mb-4 rounded-control bg-warning-soft px-3 py-2 text-xs leading-5 text-warning">
            当前数据来自旧规则；默认不把它当作最新交付。需要刷新时请重新做一次完整正式运行。
          </p>
        ) : null}
        {data.validity === "PARTIAL" && current ? (
          <p className="mx-4 mb-4 rounded-control bg-warning-soft px-3 py-2 text-xs leading-5 text-warning">
            这次运行已经结束，但结果包含部分失败或未完成项；导出时按部分结果处理。
          </p>
        ) : null}

        <div className="flex flex-wrap items-center gap-2 border-t border-line px-4 py-3">
          {canExportCurrent && current ? (
            <Button
              size="sm"
              variant="secondary"
              disabled={busy}
              onClick={() =>
                void exportRun(current.task_id, current.outcome !== "COMPLETED")
              }
            >
              <Download size={13} aria-hidden="true" />
              {current.outcome === "COMPLETED" ? "导出当前数据" : "导出部分数据"}
            </Button>
          ) : null}
          {canExportStale && data.stale_export_run_id ? (
            <Button
              size="sm"
              variant="secondary"
              disabled={busy}
              onClick={() =>
                void exportRun(
                  data.stale_export_run_id ?? "",
                  current?.outcome !== "COMPLETED",
                )
              }
            >
              <Download size={13} aria-hidden="true" />
              导出旧规则数据
            </Button>
          ) : null}
          <span className="text-[11px] text-ink-3">
            {canExportCurrent || canExportStale
              ? "导出按运行结果生成；清理入口在下方「数据维护」。"
              : "清理入口在下方「数据维护」。"}
          </span>
        </div>
      </section>

      <section className="rounded-panel border border-line bg-surface">
        <header className="border-b border-line px-4 py-3">
          <h2 className="text-sm font-semibold text-ink">数据维护</h2>
          <p className="mt-0.5 text-[11px] leading-5 text-ink-3">
            两种清理语义不同：“清空当前数据”只改任务数据指针，“清理磁盘数据”会删除文件并释放空间。
          </p>
        </header>
        <dl className="grid gap-x-6 gap-y-3 px-4 py-4 text-xs sm:grid-cols-2">
          <div className="min-w-0">
            <dt className="text-[11px] font-medium text-ink">清空当前数据（逻辑）</dt>
            <dd className="mt-1 leading-5 text-ink-2">
              任务当前数据变为空；运行记录、CSV、日志和审计保留，不释放磁盘。
            </dd>
            <dd className="mt-2">
              <Button
                size="sm"
                variant="secondary"
                disabled={busy || readOnly || !current}
                onClick={() => setClearOpen(true)}
              >
                <Trash2 size={13} aria-hidden="true" />
                清空当前数据…
              </Button>
            </dd>
          </div>
          <div className="min-w-0">
            <dt className="text-[11px] font-medium text-ink">清理磁盘数据</dt>
            <dd className="mt-1 leading-5 text-ink-2">
              删除过程数据、采集结果、构建工作区或规则文件；立即释放空间，不会删除任务本身。
            </dd>
            <dd className="mt-2">
              <Button
                size="sm"
                variant="secondary"
                disabled={busy || readOnly}
                onClick={() => setCleanupOpen(true)}
              >
                <HardDrive size={13} aria-hidden="true" />
                清理磁盘数据…
              </Button>
            </dd>
          </div>
        </dl>
      </section>

      {current ? (
        <section className="rounded-panel border border-line bg-surface">
          <header className="border-b border-line px-4 py-3">
            <h2 className="text-sm font-semibold text-ink">数据预览</h2>
            <p className="mt-0.5 text-[11px] text-ink-3">
              {manualTask
                ? `来源运行 ${current.task_id} 的通用记录，按锁定输出列显示并支持关键词搜索。`
                : `来源运行 ${current.task_id} 的原始 CSV，可按字段搜索和筛选。`}
            </p>
          </header>
          <div className={manualTask ? "" : "px-4 py-4"}>
            {manualTask ? (
              <ManualRecordsPreview taskId={current.task_id} live={false} />
            ) : (
              <TaskCsvPreview taskId={current.task_id} live={false} />
            )}
          </div>
        </section>
      ) : null}

      <section className="rounded-panel border border-line bg-surface">
        <header className="border-b border-line px-4 py-3">
          <h2 className="text-sm font-semibold text-ink">辅助数据</h2>
          <p className="mt-0.5 text-[11px] leading-5 text-ink-3">
            试采、定向补采和单商品样本；不计入任务当前数据。
          </p>
        </header>
        <div>
          <SummaryRow
            label="最近试采"
            summary={data.auxiliary.trial}
            manual={manualTask}
          />
          <SummaryRow
            label="定向补采"
            summary={data.auxiliary.targeted}
            manual={manualTask}
          />
          <SummaryRow
            label="单商品样本"
            summary={data.auxiliary.sample}
            manual={manualTask}
          />
          {data.validity === "PARTIAL" ? (
            <SummaryRow
              label="最近不完整运行"
              summary={data.latest_run ?? null}
              manual={manualTask}
            />
          ) : null}
        </div>
      </section>

      {error ? <ErrorNotice title="任务数据操作失败" message={error} compact /> : null}
      {notice ? (
        <InlineNotice tone="success" title="已完成">
          {notice}
        </InlineNotice>
      ) : null}

      <ConfirmActionDialog
        open={clearOpen}
        title="清空任务数据？"
        description="任务当前数据会变为空；运行记录、旧 CSV 和审计保留。需要释放磁盘时，使用上方「清理磁盘数据」。"
        consequence="下一次完整正式运行完成后，会重新成为任务当前数据。"
        confirmLabel="清空任务数据"
        tone="warning"
        busy={busy}
        error={error}
        onOpenChange={(open) => {
          if (!busy) {
            setClearOpen(open);
            if (!open) setError("");
          }
        }}
        onConfirm={() => void clearData()}
      />

      <WorkbenchCleanupDialog
        open={cleanupOpen}
        target={{ kind: "node", nodeId, name: detail.node.name }}
        allowDeleteTask={false}
        onOpenChange={(open) => {
          if (!open) setError("");
          setCleanupOpen(open);
        }}
        onCompleted={(message) => {
          setNotice(message);
          onChanged();
        }}
      />
    </div>
  );
}
