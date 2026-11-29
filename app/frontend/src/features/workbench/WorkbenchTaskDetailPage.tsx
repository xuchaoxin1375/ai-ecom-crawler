import { useState, type ReactNode } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowLeft,
  Download,
  ExternalLink,
  Play,
  RefreshCw,
  ShieldCheck,
} from "lucide-react";
import {
  getSystemInfo,
  getWorkbenchTaskDetail,
  startWorkbenchTask,
  workbenchTaskExportUrl,
  type WorkbenchRunKind,
  type WorkbenchTaskDetail,
  type WorkbenchTaskRun,
} from "../../lib/api";
import {
  formatNumber,
  formatTime,
  outcomeLabel,
  taskStateLabel,
  taskStateTone,
} from "../../lib/format";
import { cn } from "../../lib/cn";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { PageHeader } from "../../components/ui/PageHeader";
import { Toast, useToast } from "../../components/ui/Toast";
import { taskTypeLabel } from "../tasks/task";

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

function Fact({
  label,
  children,
  title,
}: {
  label: string;
  children: ReactNode;
  title?: string;
}) {
  return (
    <div className="min-w-0">
      <dt className="text-[11px] text-ink-3">{label}</dt>
      <dd className="mt-0.5 truncate text-xs text-ink-2" title={title}>
        {children}
      </dd>
    </div>
  );
}

function Section({
  title,
  description,
  children,
}: {
  title: string;
  description?: string;
  children: ReactNode;
}) {
  return (
    <section className="rounded-panel border border-line bg-surface">
      <header className="border-b border-line px-4 py-3">
        <h2 className="text-sm font-semibold text-ink">{title}</h2>
        {description ? (
          <p className="mt-0.5 text-[11px] leading-5 text-ink-3">{description}</p>
        ) : null}
      </header>
      {children}
    </section>
  );
}

const RUN_KIND_LABEL: Record<WorkbenchRunKind, string> = {
  production: "生产",
  sample: "样本",
  rerun: "复跑",
};

const VALIDITY_LABEL: Record<string, string> = {
  CURRENT: "当前有效",
  STALE_RULE: "旧规则",
  PARTIAL: "部分结果",
  FAILED: "失败",
  PENDING: "未结束",
  UNKNOWN: "待确认",
};

function validityTone(value: string | null | undefined) {
  if (value === "CURRENT") return "success" as const;
  if (value === "STALE_RULE" || value === "PARTIAL") return "warning" as const;
  if (value === "FAILED") return "danger" as const;
  return "neutral" as const;
}

function runDeliveryLabel(
  run: WorkbenchTaskRun,
  source: WorkbenchTaskDetail["actions"]["export_source"],
): string | null {
  if (!run.is_delivery) return null;
  return source === "batch_delivery" ? "当前交付" : "默认导出";
}

function RunRow({
  run,
  exportSource,
}: {
  run: WorkbenchTaskRun;
  exportSource: WorkbenchTaskDetail["actions"]["export_source"];
}) {
  const delivery = runDeliveryLabel(run, exportSource);
  const counts = run.counts || {};
  return (
    <li className="border-t border-line first:border-t-0">
      <Link
        className="block px-4 py-3 transition-colors hover:bg-surface-muted focus-visible:bg-surface-muted focus-visible:outline-none"
        to={`/tasks/${encodeURIComponent(run.task_id)}`}
      >
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-mono text-xs font-medium text-ink">{run.task_id}</span>
          <Badge tone={run.run_kind === "sample" ? "info" : "neutral"}>
            {RUN_KIND_LABEL[run.run_kind]}
          </Badge>
          {delivery ? (
            <Badge tone="success" dot={false}>
              {delivery}
            </Badge>
          ) : null}
          <Badge tone={validityTone(run.result_validity)} dot={false}>
            {VALIDITY_LABEL[run.result_validity || "UNKNOWN"] || run.result_validity}
          </Badge>
          <span className="ml-auto text-[11px] text-ink-3">
            {taskStateLabel(run.state)}
            {run.outcome ? ` · ${outcomeLabel(run.outcome)}` : ""}
          </span>
        </div>
        <div className="mt-1.5 grid grid-cols-2 gap-x-4 gap-y-1 text-[11px] text-ink-3 sm:grid-cols-4">
          <span className="truncate" title={run.rule_id}>
            规则 {run.rule_version || "—"}
          </span>
          <span>
            有效 {formatNumber(Number(counts.valid_products || 0))} · 失败{" "}
            {formatNumber(Number(counts.failed_products || 0))}
          </span>
          <span>开始 {formatTime(run.started_at)}</span>
          <span>结束 {formatTime(run.finished_at)}</span>
        </div>
        {run.stop_detail ? (
          <p className="mt-1 truncate text-[11px] text-ink-3" title={run.stop_detail}>
            {run.stop_detail}
          </p>
        ) : null}
      </Link>
    </li>
  );
}

function limitText(value: number | null | undefined, unit: string): string {
  return value == null ? "不限" : `${formatNumber(value)}${unit}`;
}

function ruleStatusLabel(value: string | null): string {
  const labels: Record<string, string> = {
    active: "站点生效",
    candidate: "候选",
    superseded: "已替换",
    rejected: "未通过",
    retired: "已停用",
  };
  return value ? labels[value] || value : "未登记";
}

export function WorkbenchTaskDetailPage() {
  const { nodeId = "" } = useParams();
  const navigate = useNavigate();
  const { toast, showToast, dismissToast } = useToast();
  const [busy, setBusy] = useState(false);
  const detailQuery = useQuery({
    queryKey: ["workbench-task-detail", nodeId],
    queryFn: ({ signal }) => getWorkbenchTaskDetail(nodeId, signal),
    enabled: Boolean(nodeId),
  });
  const systemQuery = useQuery({
    queryKey: ["system-info"],
    queryFn: ({ signal }) => getSystemInfo(signal),
    staleTime: 60_000,
  });
  const readOnly = Boolean(systemQuery.data?.runtime.read_only);
  const detail = detailQuery.data;
  const definition = detail?.definition;
  const productionRuns = detail?.runs.filter((run) => run.run_kind !== "sample") ?? [];
  const sampleRuns = detail?.runs.filter((run) => run.run_kind === "sample") ?? [];
  const samples =
    sampleRuns.length > 0
      ? sampleRuns
      : detail?.latest_sample_run
        ? [detail.latest_sample_run]
        : [];
  const hasRule = Boolean(definition?.rule_id);
  const latestProduction = detail?.latest_production_run ?? null;

  async function startRun() {
    if (!detail || readOnly) return;
    setBusy(true);
    try {
      const response = await startWorkbenchTask(nodeId);
      if (response.build?.build_id) {
        showToast("success", `已启动接入构建 ${response.build.build_id}。`);
        navigate(`/builds/${encodeURIComponent(response.build.build_id)}`);
        return;
      }
      if (response.task?.task_id) {
        showToast("success", "已创建新运行。");
        navigate(`/tasks/${encodeURIComponent(response.task.task_id)}`);
        return;
      }
      showToast("info", "已提交启动请求。");
      await detailQuery.refetch();
    } catch (error) {
      showToast("error", `启动失败：${errorText(error)}`);
    } finally {
      setBusy(false);
    }
  }

  async function exportTaskResult() {
    setBusy(true);
    try {
      const response = await fetch(workbenchTaskExportUrl(nodeId));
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
      showToast("success", "任务结果已开始下载。");
    } catch (error) {
      showToast("error", `导出任务结果失败：${errorText(error)}`);
    } finally {
      setBusy(false);
    }
  }

  if (!nodeId) {
    return <ErrorNotice title="任务不存在" message="缺少任务节点编号。" compact />;
  }
  if (detailQuery.isPending) {
    return (
      <p className="py-6 text-sm text-ink-2" role="status">
        正在加载任务详情…
      </p>
    );
  }
  if (detailQuery.isError || !detail) {
    return (
      <div className="space-y-4">
        <ErrorNotice
          title="无法打开任务详情"
          message={errorText(detailQuery.error)}
          onRetry={() => void detailQuery.refetch()}
        />
        <Button asChild variant="secondary">
          <Link to="/workbench">返回任务工作台</Link>
        </Button>
      </div>
    );
  }

  const startLabel = !hasRule
    ? "接入并生成规则"
    : latestProduction
      ? "新建运行"
      : "开始采集";
  const startDisabled = busy || readOnly || !detail.actions.can_start;
  const startTitle = readOnly
    ? "只读服务不能开始采集"
    : detail.actions.blocked_reason || undefined;

  return (
    <div className="space-y-6">
      <Link
        className="inline-flex items-center gap-1.5 text-xs font-medium text-ink-3 hover:text-accent"
        to={`/workbench?node=${encodeURIComponent(nodeId)}`}
      >
        <ArrowLeft size={14} aria-hidden="true" />
        返回任务工作台
      </Link>

      <PageHeader
        eyebrow={detail.node.path || "任务详情"}
        title={detail.node.name}
        description={
          definition
            ? `${definition.domain} · ${taskTypeLabel(definition.task_type)} · ${
                definition.collection_mode === "sample" ? "试采" : "正式"
              }`
            : undefined
        }
        actions={
          <>
            <Button
              onClick={() => void startRun()}
              disabled={startDisabled}
              title={startTitle}
            >
              <Play size={14} aria-hidden="true" />
              {busy ? "处理中…" : startLabel}
            </Button>
            <Button asChild variant="secondary">
              <Link to={`/workbench?node=${encodeURIComponent(nodeId)}&rule=1`}>
                <ShieldCheck size={14} aria-hidden="true" />
                规则与修复
              </Link>
            </Button>
            <Button
              variant="secondary"
              onClick={() => void exportTaskResult()}
              disabled={busy || !detail.actions.export_run_id}
              title={
                detail.actions.export_run_id ? undefined : "还没有可导出的生产运行"
              }
            >
              <Download size={14} aria-hidden="true" />
              导出任务结果
            </Button>
            <Button
              variant="ghost"
              onClick={() => void detailQuery.refetch()}
              disabled={detailQuery.isFetching}
              aria-label="刷新任务详情"
            >
              <RefreshCw
                size={14}
                className={cn(detailQuery.isFetching && "animate-spin")}
                aria-hidden="true"
              />
            </Button>
          </>
        }
      />

      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={definition?.collection_mode === "sample" ? "info" : "success"}>
          {definition?.collection_mode === "sample" ? "试采" : "正式采集"}
        </Badge>
        <Badge tone="neutral" dot={false}>
          任务版本 {detail.rule.task_version || "—"}
        </Badge>
        <Badge tone="neutral" dot={false}>
          站点生效 {detail.rule.active_version || "—"}
        </Badge>
        {detail.rule.needs_update ? <Badge tone="warning">有更新版本</Badge> : null}
        {detail.rule.result_stale ? <Badge tone="warning">结果基于旧规则</Badge> : null}
        {latestProduction ? (
          <Badge tone={taskStateTone(latestProduction.state)}>
            {taskStateLabel(latestProduction.state)}
            {latestProduction.outcome
              ? ` · ${outcomeLabel(latestProduction.outcome)}`
              : ""}
          </Badge>
        ) : (
          <Badge tone="neutral">未开始采集</Badge>
        )}
      </div>

      {!detail.actions.can_start && detail.actions.blocked_reason ? (
        <div className="rounded-panel border border-warning/30 bg-warning-soft px-4 py-3 text-xs leading-5 text-warning">
          {detail.actions.blocked_reason}
        </div>
      ) : null}

      {readOnly ? (
        <div className="rounded-panel border border-line bg-surface-muted px-4 py-3 text-xs leading-5 text-ink-2">
          当前是只读服务：可以查看任务、运行历史和导出结果，不能开始采集。
        </div>
      ) : null}

      <Section
        title="任务配置"
        description="规则版本和限额在任务上固定；站点生效版本只作参考。"
      >
        <dl className="grid gap-x-6 gap-y-3 px-4 py-4 sm:grid-cols-2 lg:grid-cols-3">
          <Fact label="站点" title={definition?.domain}>
            {definition?.domain || "—"}
          </Fact>
          <Fact label="入口" title={definition?.input_url}>
            {definition?.input_url || "—"}
          </Fact>
          <Fact label="任务类型">{taskTypeLabel(definition?.task_type)}</Fact>
          <Fact label="市场 / 国家 / 语言">
            {[definition?.market, definition?.country, definition?.language]
              .filter(Boolean)
              .join(" · ") || "—"}
          </Fact>
          <Fact label="品类">{definition?.category || "—"}</Fact>
          <Fact label="分组来源">{detail.batch ? detail.batch.name : "独立任务"}</Fact>
          <Fact label="规则版本">
            {definition?.rule_id
              ? `${definition.rule_id}@${definition.rule_version}`
              : "未绑定规则"}
          </Fact>
          <Fact label="任务规则状态">{ruleStatusLabel(detail.rule.task_status)}</Fact>
          <Fact label="站点规则状态">{detail.site?.readiness || "—"}</Fact>
          <Fact label="最大 URL">{limitText(definition?.limits.max_urls, " 条")}</Fact>
          <Fact label="最大商品">
            {limitText(definition?.limits.max_products, " 件")}
          </Fact>
          <Fact label="最大时长">
            {limitText(definition?.limits.max_seconds, " 秒")}
          </Fact>
          <Fact label="最大尝试">{definition?.limits.max_attempts ?? "—"}</Fact>
          <Fact label="代理">{definition?.proxy ? "已配置" : "未配置"}</Fact>
          <Fact label="备注">{definition?.note || "—"}</Fact>
        </dl>
      </Section>

      <Section
        title="生产运行"
        description={
          detail.production_run_total > productionRuns.length
            ? `共 ${detail.production_run_total} 次，显示最近 ${productionRuns.length} 次。`
            : `共 ${detail.production_run_total} 次。`
        }
      >
        {productionRuns.length === 0 ? (
          <p className="px-4 py-5 text-xs text-ink-3">
            还没有生产运行。点击上方“{startLabel}”创建第一次运行。
          </p>
        ) : (
          <ul>
            {productionRuns.map((run) => (
              <RunRow
                key={run.task_id}
                run={run}
                exportSource={detail.actions.export_source}
              />
            ))}
          </ul>
        )}
      </Section>

      <Section
        title="最近样本"
        description="样本只验证单个商品页，不进入生产运行列表，也不改变当前交付。"
      >
        {samples.length === 0 ? (
          <p className="px-4 py-5 text-xs text-ink-3">
            还没有样本运行。可在“规则与修复”抽屉里跑一件样本。
          </p>
        ) : (
          <ul>
            {samples.map((run) => (
              <li
                key={run.task_id}
                className="border-t border-line px-4 py-3 first:border-t-0"
              >
                <div className="flex flex-wrap items-center gap-2">
                  <Link
                    className="font-mono text-xs font-medium text-accent hover:underline"
                    to={`/tasks/${encodeURIComponent(run.task_id)}`}
                  >
                    {run.task_id}
                  </Link>
                  <Badge tone="info" dot={false}>
                    样本
                  </Badge>
                  <Badge tone={validityTone(run.result_validity)} dot={false}>
                    {VALIDITY_LABEL[run.result_validity || "UNKNOWN"] ||
                      run.result_validity}
                  </Badge>
                  <span className="ml-auto text-[11px] text-ink-3">
                    {taskStateLabel(run.state)}
                    {run.outcome ? ` · ${outcomeLabel(run.outcome)}` : ""}
                  </span>
                </div>
                <div className="mt-1.5 grid grid-cols-2 gap-x-4 gap-y-1 text-[11px] text-ink-3 sm:grid-cols-3">
                  <span className="truncate" title={run.sample_url || undefined}>
                    {run.sample_url || "—"}
                  </span>
                  <span>规则 {run.rule_version || "—"}</span>
                  <span>开始 {formatTime(run.started_at)}</span>
                </div>
                {run.sample_baseline_task_id ? (
                  <p className="mt-1 text-[11px] text-ink-3">
                    对比基线{" "}
                    <Link
                      className="text-accent hover:underline"
                      to={`/tasks/${encodeURIComponent(run.sample_baseline_task_id)}`}
                    >
                      {run.sample_baseline_task_id}
                    </Link>
                  </p>
                ) : null}
              </li>
            ))}
          </ul>
        )}
      </Section>

      {detail.build ? (
        <p className="text-xs text-ink-3">
          最近构建{" "}
          <Link
            className="font-medium text-accent hover:underline"
            to={`/builds/${encodeURIComponent(detail.build.build_id)}`}
          >
            {detail.build.build_id}
          </Link>{" "}
          · {detail.build.state}
          {detail.build.outcome ? ` / ${detail.build.outcome}` : ""}
        </p>
      ) : null}

      {latestProduction ? (
        <p className="text-xs text-ink-3">
          最新生产运行{" "}
          <Link
            className="font-medium text-accent hover:underline"
            to={`/tasks/${encodeURIComponent(latestProduction.task_id)}`}
          >
            {latestProduction.task_id}
          </Link>
        </p>
      ) : null}

      <p className="text-xs text-ink-3">
        双击任务进入本页；运行行仍进入运行详情。需要修改任务配置时，回到任务树使用“编辑任务”。
        <ExternalLink size={12} className="ml-1 inline" aria-hidden="true" />
      </p>

      <Toast toast={toast} onDismiss={dismissToast} />
    </div>
  );
}
