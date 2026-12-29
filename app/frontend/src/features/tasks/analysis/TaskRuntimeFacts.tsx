import type { TaskAnalysis } from "../../../lib/api";
import { formatClock, formatNumber } from "../../../lib/format";
import { formatRate } from "./analysis";

function concurrencyText(value: TaskAnalysis["runtime"]): string {
  const raw = value?.rate.concurrency;
  if (raw === null || raw === undefined) return "—";
  if (typeof raw === "number") return String(raw);
  const parts = Object.entries(raw)
    .filter(([, count]) => typeof count === "number")
    .map(([key, count]) => `${key} ${count}`);
  return parts.join(" / ") || "—";
}

function fact(label: string, value: string, detail?: string) {
  return (
    <div className="min-w-0">
      <dt className="text-xs text-ink-3">{label}</dt>
      <dd className="mt-0.5 break-words text-sm font-medium text-ink tabular">
        {value}
      </dd>
      {detail ? (
        <p className="mt-0.5 break-words text-xs leading-5 text-ink-3">{detail}</p>
      ) : null}
    </div>
  );
}

export function TaskRuntimeFacts({
  analysis,
  fallbackProxy,
}: {
  analysis?: TaskAnalysis | null;
  fallbackProxy?: string | null;
}) {
  const runtime = analysis?.runtime;
  const proxy = runtime?.proxy || fallbackProxy || "";
  const requests = analysis?.requests;
  const available = Boolean(requests?.available);
  const activeRun = Boolean(
    analysis && ["RUNNING", "PAUSING", "CANCELLING"].includes(analysis.scope.state),
  );
  const currentPerMinute =
    available && requests?.recent_per_minute != null
      ? Number(requests.recent_per_minute)
      : null;
  const averagePerMinute = available ? Number(requests?.average_per_minute ?? 0) : null;
  const perMinute = activeRun
    ? (currentPerMinute ?? averagePerMinute)
    : averagePerMinute;
  const perSecond = perMinute === null ? null : perMinute / 60;
  const recentWindow = Math.round(requests?.recent_window_seconds ?? 60);
  const lastRequest = requests?.last_request_at
    ? formatClock(requests.last_request_at, true)
    : null;
  const rate = runtime?.rate;
  const itemUnit = analysis?.scope.task_type === "manual" ? "条" : "件";
  const rateText =
    rate?.per_domain_rps === null || rate?.per_domain_rps === undefined
      ? "默认"
      : `${rate.per_domain_rps} rps`;
  const detailParts = [
    ...(rate?.per_domain_rps === null || rate?.per_domain_rps === undefined
      ? ["任务未显式覆盖，以运行时默认为准"]
      : []),
    `并发 ${concurrencyText(runtime)}`,
    `延迟 ${rate?.delay_ms ?? "—"} ms`,
    `重试 ${rate?.max_attempts ?? "—"}`,
  ];
  const speedDetail =
    perMinute === null
      ? "运行产生请求后显示"
      : [
          `${formatRate(perMinute)} 请求/分钟`,
          activeRun ? `最近 ${recentWindow} 秒` : "全程平均",
          `${formatNumber(requests?.total ?? 0)} 总请求`,
          ...(activeRun && lastRequest ? [`最后请求 ${lastRequest}`] : []),
        ].join(" · ");

  return (
    <section className="rounded-panel border border-line bg-surface px-4 py-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-ink">请求与出口</h3>
        <span className="text-xs text-ink-3">
          {available ? "来自请求日志" : "请求日志尚不可用"}
        </span>
      </div>
      <dl className="mt-3 grid gap-x-6 gap-y-3 sm:grid-cols-2 xl:grid-cols-4">
        {fact(
          "出口 / 代理池入口",
          proxy || "直连",
          proxy ? "任务记录的代理入口" : "未配置代理，使用直连",
        )}
        {fact("限速", rateText, detailParts.join(" · "))}
        {fact(
          activeRun ? "当前请求速度" : analysis ? "平均请求速度" : "请求速度",
          perSecond === null ? "等待数据" : `${perSecond.toFixed(2)} 请求/秒`,
          speedDetail,
        )}
        {fact(
          "请求结果",
          available
            ? `${formatNumber(requests?.retries ?? 0)} 重试 · ${formatNumber(
                requests?.errors ?? 0,
              )} 错误`
            : "—",
          available
            ? `${formatNumber(requests?.rate_limited ?? 0)} 次 429 · 平均吞吐 ${formatRate(
                analysis?.summary.average_throughput_per_minute ?? 0,
              )} ${itemUnit}/分钟`
            : "新运行才会记录请求日志",
        )}
      </dl>
    </section>
  );
}
