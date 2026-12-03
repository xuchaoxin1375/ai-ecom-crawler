import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronDown, ClipboardList, RefreshCw } from "lucide-react";
import type { BuildEfficiency, BuildEfficiencySignal } from "../../lib/api";
import { getBuildEfficiency } from "../../lib/api";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { formatNumber } from "../../lib/format";
import { cn } from "../../lib/cn";

interface BuildEfficiencyCardProps {
  buildId: string;
  traceAvailable: boolean;
}

function severityTone(
  severity: BuildEfficiencySignal["severity"],
): "neutral" | "warning" | "danger" | "info" {
  if (severity === "high") return "danger";
  if (severity === "review") return "warning";
  return "info";
}

function severityLabel(severity: BuildEfficiencySignal["severity"]): string {
  if (severity === "high") return "高";
  if (severity === "review") return "复核";
  return "提示";
}

function ratioLabel(value: number | null | undefined): string {
  if (value === null || value === undefined) return "未记录";
  return `${(value * 100).toFixed(1)}%`;
}

function SummaryItem({
  label,
  value,
  detail,
}: {
  label: string;
  value: string;
  detail?: string;
}) {
  return (
    <div className="min-w-0">
      <p className="text-[11px] text-ink-3">{label}</p>
      <p className="truncate text-sm font-semibold tabular text-ink" title={value}>
        {value}
      </p>
      {detail ? (
        <p className="truncate text-[11px] text-ink-3" title={detail}>
          {detail}
        </p>
      ) : null}
    </div>
  );
}

function ReportBody({ report }: { report: BuildEfficiency }) {
  const tools = report.tools;
  const signals = report.signals ?? [];
  const limitations = report.limitations ?? [];
  return (
    <div className="space-y-4 border-t border-line px-4 py-4 sm:px-5">
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
        <SummaryItem
          label="工具调用"
          value={formatNumber(tools?.total ?? 0)}
          detail={
            tools
              ? `失败 ${formatNumber(tools.failed)} · 非零退出 ${formatNumber(
                  tools.nonzero_exit ?? 0,
                )} · ${ratioLabel(tools.failure_rate)}`
              : "未记录"
          }
        />
        <SummaryItem
          label="修复轮次"
          value={formatNumber(report.repairs?.rounds ?? 0)}
          detail={`上限 ${formatNumber(report.repairs?.limit ?? 0)}`}
        />
        <SummaryItem
          label="验证"
          value={report.validation?.status ?? "未记录"}
          detail={report.validation?.reasons?.[0] ?? undefined}
        />
        <SummaryItem
          label="首次规则"
          value={
            report.timing?.time_to_rule_ms === null ||
            report.timing?.time_to_rule_ms === undefined
              ? "未记录"
              : `${Math.round(report.timing.time_to_rule_ms / 1000)} 秒`
          }
        />
        <SummaryItem
          label="时长预算"
          value={ratioLabel(report.budget?.used_ratio)}
          detail={
            report.budget?.max_seconds
              ? `上限 ${formatNumber(report.budget.max_seconds)} 秒`
              : "未设时长上限"
          }
        />
        <SummaryItem
          label="能力卡"
          value={report.engine_capabilities?.version ?? "未注入"}
          detail={
            report.engine_capabilities?.injected ? "已注入" : "本次构建没有能力卡记录"
          }
        />
      </div>

      <div>
        <h3 className="mb-2 text-xs font-semibold text-ink-2">待复核信号</h3>
        {signals.length ? (
          <ul className="space-y-2">
            {signals.map((signal) => (
              <li
                key={`${signal.code}-${signal.summary}`}
                className="rounded-control border border-line px-3 py-2"
              >
                <div className="flex flex-wrap items-center gap-2">
                  <Badge tone={severityTone(signal.severity)} dot={false}>
                    {severityLabel(signal.severity)}
                  </Badge>
                  <code className="text-[11px] text-ink-2">{signal.code}</code>
                </div>
                <p className="mt-1 text-xs leading-5 text-ink-2">{signal.summary}</p>
              </li>
            ))}
          </ul>
        ) : (
          <p className="rounded-control border border-dashed border-line-strong px-3 py-3 text-xs leading-5 text-ink-3">
            没有发现需要复核的效率信号。没有信号不等于系统没有缺陷，仍需人工抽查。
          </p>
        )}
      </div>

      {limitations.length ? (
        <div>
          <h3 className="mb-1 text-xs font-semibold text-ink-2">数据边界</h3>
          <ul className="list-disc space-y-1 pl-5 text-[11px] leading-5 text-ink-3">
            {limitations.map((item) => (
              <li key={item}>{item}</li>
            ))}
          </ul>
        </div>
      ) : null}

      <p className="text-[11px] leading-5 text-ink-3">
        本报告由宿主根据 trace 生成，不调用模型；信号只是待复核项，不会自动改
        brief、skill、规则或代码。
      </p>
    </div>
  );
}

export function BuildEfficiencyCard({
  buildId,
  traceAvailable,
}: BuildEfficiencyCardProps) {
  const [open, setOpen] = useState(false);
  const reportQuery = useQuery({
    queryKey: ["build-efficiency", buildId],
    queryFn: ({ signal }) => getBuildEfficiency(buildId, signal),
    enabled: Boolean(buildId) && traceAvailable,
    staleTime: 30_000,
    retry: false,
  });
  const report = reportQuery.data;
  if (!traceAvailable) return null;
  if (reportQuery.isError) {
    return (
      <section className="rounded-panel border border-line bg-surface px-4 py-4 sm:px-5">
        <ErrorNotice
          title="读取效率观察失败"
          message={
            reportQuery.error instanceof Error
              ? reportQuery.error.message
              : "效率报告暂时不可用。"
          }
          compact
          onRetry={() => void reportQuery.refetch()}
        />
      </section>
    );
  }
  if (reportQuery.isPending && !report) {
    return (
      <section
        className="rounded-panel border border-line bg-surface px-4 py-4 sm:px-5"
        aria-busy="true"
      >
        <p className="text-xs text-ink-3" role="status">
          正在读取效率观察…
        </p>
      </section>
    );
  }
  if (!report || !report.available) {
    return (
      <section className="rounded-panel border border-line bg-surface px-4 py-4 sm:px-5">
        <div className="flex items-start gap-2">
          <ClipboardList size={15} className="mt-0.5 text-ink-3" aria-hidden="true" />
          <div>
            <h2 className="text-[17px] leading-6 font-semibold text-ink">效率观察</h2>
            <p className="mt-0.5 text-xs leading-5 text-ink-3">
              {report?.reason === "trace_missing"
                ? "本次构建没有可用的 trace，无法生成效率观察。"
                : "本次构建还没有可用的效率报告。"}
            </p>
          </div>
        </div>
      </section>
    );
  }

  return (
    <section className="rounded-panel border border-line bg-surface">
      <div className="flex flex-wrap items-start justify-between gap-3 px-4 py-4 sm:px-5">
        <div className="min-w-0">
          <h2 className="flex items-center gap-2 text-[17px] leading-6 font-semibold text-ink">
            <ClipboardList size={16} className="text-ink-3" aria-hidden="true" />
            效率观察
          </h2>
          <p className="mt-0.5 text-xs leading-5 text-ink-3">
            从本次 trace 生成的待复核信号；不调用模型，不自动修改系统。
          </p>
        </div>
        <div className="flex shrink-0 items-center gap-2">
          <Button
            size="sm"
            onClick={() => void reportQuery.refetch()}
            disabled={reportQuery.isFetching}
          >
            <RefreshCw
              size={13}
              className={reportQuery.isFetching ? "animate-spin" : undefined}
              aria-hidden="true"
            />
            刷新
          </Button>
          <button
            type="button"
            className="inline-flex h-7 items-center gap-1 rounded-control border border-line bg-surface px-2.5 text-[11px] font-medium text-ink-2 hover:text-ink"
            aria-expanded={open}
            onClick={() => setOpen((value) => !value)}
          >
            {open ? "收起" : "展开"}
            <ChevronDown
              size={13}
              aria-hidden="true"
              className={cn(open ? "rotate-180" : undefined)}
            />
          </button>
        </div>
      </div>
      {open ? <ReportBody report={report} /> : null}
    </section>
  );
}
