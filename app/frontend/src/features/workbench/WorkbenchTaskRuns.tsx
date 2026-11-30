import { useQuery } from "@tanstack/react-query";
import { ExternalLink, LoaderCircle, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Badge } from "../../components/ui/Badge";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { cn } from "../../lib/cn";
import {
  getWorkbenchTaskRuns,
  type WorkbenchRunKind,
  type WorkbenchTaskRun,
} from "../../lib/api";
import {
  formatNumber,
  formatTime,
  taskStatusLabel,
  taskStatusTone,
} from "../../lib/format";

const KIND_LABEL: Record<WorkbenchRunKind, string> = {
  production: "生产",
  sample: "样本",
  rerun: "复跑",
};

const STATE_OPTIONS = [
  ["", "全部状态"],
  ["QUEUED", "排队中"],
  ["RUNNING", "运行中"],
  ["PAUSED", "已暂停"],
  ["FINISHED", "已结束"],
  ["CANCELLED", "已取消"],
] as const;

const KIND_OPTIONS = [
  ["", "全部类型"],
  ["production", "生产"],
  ["sample", "样本"],
  ["rerun", "复跑"],
] as const;

interface WorkbenchTaskRunsProps {
  nodeId: string;
  nodeName: string;
  open: boolean;
  readOnly?: boolean;
  refreshKey?: number;
  onCleanupRun: (target: { taskId: string; name: string }) => void;
}

function RunCounts({ run }: { run: WorkbenchTaskRun }) {
  const valid = run.counts.valid_products;
  const failed = run.counts.failed_products;
  if (valid == null && failed == null) return null;
  return (
    <span className="shrink-0 tabular-nums text-ink-3">
      {formatNumber(valid ?? 0)} 有效
      {failed ? ` · ${formatNumber(failed)} 失败` : ""}
    </span>
  );
}

export function WorkbenchTaskRuns({
  nodeId,
  nodeName,
  open,
  readOnly = false,
  refreshKey = 0,
  onCleanupRun,
}: WorkbenchTaskRunsProps) {
  const [state, setState] = useState("");
  const [kind, setKind] = useState<WorkbenchRunKind | "">("");
  const [limit, setLimit] = useState(10);
  const query = useQuery({
    queryKey: ["workbench-task-runs", nodeId, state, kind, limit, refreshKey],
    queryFn: ({ signal }) =>
      getWorkbenchTaskRuns(
        nodeId,
        {
          limit,
          state: state || undefined,
          kind: kind || undefined,
        },
        signal,
      ),
    enabled: open,
    retry: false,
  });

  function changeKind(next: WorkbenchRunKind | "") {
    setKind(next);
    setLimit(10);
  }

  function changeState(next: string) {
    setState(next);
    setLimit(10);
  }

  if (!open) return null;

  const items = query.data?.items ?? [];
  const total = query.data?.total ?? 0;

  return (
    <div
      role="group"
      aria-label={`${nodeName} 的运行`}
      className="ml-5 border-l border-line/70 pb-1 pl-1"
    >
      <div className="flex flex-wrap items-center gap-1.5 px-2 py-1.5 text-[10px] text-ink-3">
        <span className="font-medium text-ink-2">运行 {formatNumber(total)}</span>
        <select
          aria-label={`筛选 ${nodeName} 的运行状态`}
          className="h-6 rounded-control border border-line bg-surface px-1.5 text-[10px] text-ink-2"
          value={state}
          onChange={(event) => changeState(event.target.value)}
        >
          {STATE_OPTIONS.map(([value, label]) => (
            <option key={value || "all"} value={value}>
              {label}
            </option>
          ))}
        </select>
        <select
          aria-label={`筛选 ${nodeName} 的运行类型`}
          className="h-6 rounded-control border border-line bg-surface px-1.5 text-[10px] text-ink-2"
          value={kind}
          onChange={(event) => changeKind(event.target.value as WorkbenchRunKind | "")}
        >
          {KIND_OPTIONS.map(([value, label]) => (
            <option key={value || "all"} value={value}>
              {label}
            </option>
          ))}
        </select>
        <Link
          to={`/workbench/tasks/${encodeURIComponent(nodeId)}`}
          className="ml-auto inline-flex items-center gap-1 rounded-control px-1.5 py-0.5 text-ink-3 hover:bg-surface-muted hover:text-accent"
        >
          查看全部
          <ExternalLink size={10} aria-hidden="true" />
        </Link>
      </div>

      {query.isPending ? (
        <div className="flex items-center gap-2 px-3 py-2 text-[11px] text-ink-3">
          <LoaderCircle size={12} className="animate-spin" aria-hidden="true" />
          读取运行…
        </div>
      ) : query.isError ? (
        <div className="px-2 py-1.5">
          <ErrorNotice
            title="读取运行失败"
            message={
              query.error instanceof Error ? query.error.message : "无法读取任务运行。"
            }
            compact
          />
        </div>
      ) : items.length === 0 ? (
        <p className="px-3 py-2 text-[11px] text-ink-3">没有符合条件的运行。</p>
      ) : (
        <div className="space-y-0.5">
          {items.map((run) => {
            const selectedCleanup = readOnly
              ? undefined
              : () =>
                  onCleanupRun({
                    taskId: run.task_id,
                    name: `${nodeName} · ${run.task_id}`,
                  });
            return (
              <div
                key={run.task_id}
                className="group/run flex min-w-0 items-center gap-1 rounded-control pr-1 text-[11px] hover:bg-surface-muted"
              >
                <Link
                  to={`/tasks/${encodeURIComponent(run.task_id)}`}
                  className="flex min-w-0 flex-1 flex-wrap items-center gap-1.5 px-2 py-1.5"
                  title={`${run.task_id} · ${run.rule_id}@${run.rule_version}`}
                >
                  <span className="font-mono text-[10px] text-ink-2">
                    {run.task_id}
                  </span>
                  <Badge tone={taskStatusTone(run.state, run.outcome)}>
                    {taskStatusLabel(run.state, run.outcome)}
                  </Badge>
                  <span
                    className={cn(
                      "shrink-0 rounded px-1 py-0.5 text-[9px] font-medium",
                      run.run_kind === "sample"
                        ? "bg-surface-sunken text-ink-3"
                        : run.run_kind === "rerun"
                          ? "bg-accent-soft text-accent"
                          : "bg-success-soft text-success",
                    )}
                  >
                    {KIND_LABEL[run.run_kind]}
                  </span>
                  <span className="shrink-0 font-mono text-[9px] text-ink-3">
                    v{run.rule_version}
                  </span>
                  <RunCounts run={run} />
                  <span className="ml-auto shrink-0 text-[9px] tabular-nums text-ink-3">
                    {formatTime(run.started_at || run.created_at)}
                  </span>
                </Link>
                {selectedCleanup ? (
                  <button
                    type="button"
                    className="flex h-6 w-6 shrink-0 items-center justify-center rounded-control text-ink-3 opacity-100 hover:bg-surface-sunken hover:text-danger sm:opacity-0 sm:group-hover/run:opacity-100 focus-visible:opacity-100"
                    aria-label={`清理运行 ${run.task_id}`}
                    title="清理数据或删除运行"
                    onClick={selectedCleanup}
                  >
                    <Trash2 size={11} aria-hidden="true" />
                  </button>
                ) : null}
              </div>
            );
          })}
        </div>
      )}

      {query.data?.has_more ? (
        <button
          type="button"
          className="mx-2 my-1.5 rounded-control px-2 py-1 text-[10px] text-ink-3 hover:bg-surface-muted hover:text-accent"
          onClick={() => setLimit((current) => current + 10)}
        >
          加载更多
        </button>
      ) : null}
    </div>
  );
}
