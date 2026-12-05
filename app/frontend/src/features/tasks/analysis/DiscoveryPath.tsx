import { useQuery } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import {
  getTaskDiscovery,
  type TaskDiscoveryDeclared,
  type TaskDiscoverySource,
  type TaskDiscoverySitemap,
} from "../../../lib/api";
import {
  advanceTypeLabel,
  discoverySourceLabel,
  formatNumber,
  itemStateLabel,
  sitemapCompressionLabel,
  sitemapOriginLabel,
  sitemapTypeLabel,
} from "../../../lib/format";
import { Badge } from "../../../components/ui/Badge";
import { Button } from "../../../components/ui/Button";
import { ErrorNotice } from "../../../components/ui/ErrorNotice";
import { cn } from "../../../lib/cn";

interface DiscoveryPathProps {
  taskId: string;
  taskActive: boolean;
  taskType: string;
}

const SITEMAP_VARIANTS = new Set(["index", "urlset"]);

const MISSING_LABELS: Record<string, string> = {
  rule_snapshot: "规则快照",
  sitemap_compression: "站点地图压缩形式",
  sitemap_origin: "站点地图来源",
};

function variantLabel(value: string): string {
  return SITEMAP_VARIANTS.has(value)
    ? sitemapTypeLabel(value)
    : advanceTypeLabel(value);
}

function methodText(source: TaskDiscoverySource): string {
  const variants = Object.entries(source.variants ?? {});
  if (variants.length) {
    return variants
      .map(([type, count]) => `${variantLabel(type)} × ${formatNumber(count)}`)
      .join(" · ");
  }
  const declared = Object.entries(source.declared_variants ?? {});
  if (declared.length) {
    return `声明：${declared
      .map(([type, count]) => `${variantLabel(type)} × ${formatNumber(count)}`)
      .join(" · ")}`;
  }
  return "—";
}

function sourceDetails(source: TaskDiscoverySource): string {
  const parts: string[] = [];
  if (source.links !== undefined) parts.push(`链接 ${formatNumber(source.links)}`);
  if (source.added !== undefined) parts.push(`新增 ${formatNumber(source.added)}`);
  if (source.direct !== undefined) parts.push(`直出 ${formatNumber(source.direct)}`);
  if (source.fallback !== undefined)
    parts.push(`回退 ${formatNumber(source.fallback)}`);
  if (source.skipped !== undefined) parts.push(`跳过 ${formatNumber(source.skipped)}`);
  return parts.join(" · ") || "—";
}

function DeclaredBlock({ declared }: { declared: TaskDiscoveryDeclared | null }) {
  if (!declared) {
    return (
      <div className="rounded-control border border-dashed border-line-strong px-3 py-3 text-xs leading-5 text-ink-3">
        本次运行的规则快照缺失，只能查看运行时证据。
      </div>
    );
  }
  const sourceCounts = new Map<string, number>();
  for (const source of declared.sources) {
    const type = typeof source.type === "string" ? source.type : "";
    const advance =
      source.advance && typeof source.advance === "object"
        ? (source.advance as Record<string, unknown>)
        : null;
    const advanceType =
      advance && typeof advance.type === "string" ? advance.type : null;
    const label = `${discoverySourceLabel(type)}${
      advanceType ? ` · ${advanceTypeLabel(advanceType)}` : ""
    }`;
    sourceCounts.set(label, (sourceCounts.get(label) ?? 0) + 1);
  }
  const sources = [...sourceCounts.entries()].map(([label, count]) =>
    count > 1 ? `${label} × ${count}` : label,
  );
  return (
    <div className="rounded-control border border-line bg-surface-muted px-3 py-3">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h3 className="text-xs font-semibold text-ink-2">规则声明</h3>
        <span className="font-mono text-[11px] text-ink-3">
          {declared.rule_id}@{declared.rule_version}
        </span>
      </div>
      <p className="mt-1 text-xs leading-5 text-ink-2">
        声明来源：{sources.length ? sources.join("、") : "未记录"}
      </p>
      {declared.notes ? (
        <p className="mt-2 border-t border-line pt-2 text-xs leading-5 text-ink-2">
          <span className="font-medium text-ink-3">规则说明（构建 Agent 撰写）：</span>
          {declared.notes}
        </p>
      ) : null}
    </div>
  );
}

function SitemapRow({ sitemap }: { sitemap: TaskDiscoverySitemap }) {
  const counts: string[] = [];
  if (sitemap.children !== null) counts.push(`子图 ${formatNumber(sitemap.children)}`);
  if (sitemap.matched !== null) counts.push(`匹配 ${formatNumber(sitemap.matched)}`);
  if (sitemap.locations !== null) counts.push(`loc ${formatNumber(sitemap.locations)}`);
  if (sitemap.product_candidates !== null) {
    counts.push(`候选 ${formatNumber(sitemap.product_candidates)}`);
  }
  if (sitemap.added !== null) counts.push(`新增 ${formatNumber(sitemap.added)}`);
  if (sitemap.excluded !== null) counts.push(`排除 ${formatNumber(sitemap.excluded)}`);
  if (sitemap.skipped !== null) counts.push(`跳过 ${formatNumber(sitemap.skipped)}`);
  return (
    <li className="rounded-control border border-line px-3 py-2.5">
      <div className="flex flex-wrap items-center gap-1.5">
        <Badge tone="neutral" dot={false}>
          {sitemapTypeLabel(sitemap.type)}
        </Badge>
        <Badge tone={sitemap.compressed ? "info" : "neutral"} dot={false}>
          {sitemapCompressionLabel(sitemap.compressed, sitemap.compression)}
        </Badge>
        <Badge tone="neutral" dot={false}>
          来源：{sitemapOriginLabel(sitemap.origin)}
        </Badge>
        <span className="text-[11px] text-ink-3">{itemStateLabel(sitemap.state)}</span>
      </div>
      <p
        className="mt-1.5 truncate font-mono text-[11px] text-ink-2"
        title={sitemap.url}
      >
        {sitemap.url}
      </p>
      <p className="mt-0.5 text-[11px] leading-5 text-ink-3">
        {counts.join(" · ") || "尚无解析结果"}
        {sitemap.content_encoding
          ? ` · Content-Encoding: ${sitemap.content_encoding}`
          : ""}
      </p>
    </li>
  );
}

function SourceTable({ sources }: { sources: TaskDiscoverySource[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[620px] table-fixed border-separate border-spacing-0 text-xs">
        <thead>
          <tr className="text-left text-[11px] tracking-[0.04em] text-ink-3">
            <th className="border-b border-line px-2 py-2 font-semibold">来源</th>
            <th className="border-b border-line px-2 py-2 font-semibold">方式</th>
            <th className="border-b border-line px-2 py-2 text-right font-semibold">
              页面/分片
            </th>
            <th className="border-b border-line px-2 py-2 text-right font-semibold">
              商品网址
            </th>
            <th className="border-b border-line px-2 py-2 text-right font-semibold">
              有效/失败
            </th>
            <th className="border-b border-line px-2 py-2 font-semibold">其他</th>
          </tr>
        </thead>
        <tbody>
          {sources.map((source) => {
            const done = source.states.DONE ?? 0;
            const failed = source.states.FAILED ?? 0;
            return (
              <tr key={source.source ?? "unknown"} className="align-top">
                <td className="border-b border-line px-2 py-2 text-ink">
                  {discoverySourceLabel(source.source)}
                </td>
                <td className="border-b border-line px-2 py-2 text-ink-2">
                  {methodText(source)}
                </td>
                <td className="border-b border-line px-2 py-2 text-right tabular text-ink-2">
                  {formatNumber(source.navigation_items)}
                </td>
                <td className="border-b border-line px-2 py-2 text-right tabular text-ink">
                  {formatNumber(source.product_urls)}
                </td>
                <td className="border-b border-line px-2 py-2 text-right tabular">
                  <span className="text-success">{formatNumber(done)}</span>
                  <span className="text-ink-3"> / </span>
                  <span className={failed ? "text-danger" : "text-ink-3"}>
                    {formatNumber(failed)}
                  </span>
                </td>
                <td className="border-b border-line px-2 py-2 text-ink-3">
                  {sourceDetails(source)}
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function SourceCards({ sources }: { sources: TaskDiscoverySource[] }) {
  return (
    <ul className="space-y-2 md:hidden">
      {sources.map((source) => {
        const done = source.states.DONE ?? 0;
        const failed = source.states.FAILED ?? 0;
        return (
          <li
            key={source.source ?? "unknown"}
            className="rounded-control border border-line px-3 py-2.5"
          >
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <p className="text-xs font-semibold text-ink">
                {discoverySourceLabel(source.source)}
              </p>
              <p className="text-[11px] text-ink-3">{methodText(source)}</p>
            </div>
            <dl className="mt-2 grid grid-cols-3 gap-2 text-[11px]">
              <div>
                <dt className="text-ink-3">页面/分片</dt>
                <dd className="tabular text-ink-2">
                  {formatNumber(source.navigation_items)}
                </dd>
              </div>
              <div>
                <dt className="text-ink-3">商品网址</dt>
                <dd className="tabular text-ink">
                  {formatNumber(source.product_urls)}
                </dd>
              </div>
              <div>
                <dt className="text-ink-3">有效/失败</dt>
                <dd className="tabular">
                  <span className="text-success">{formatNumber(done)}</span>
                  <span className="text-ink-3"> / </span>
                  <span className={failed ? "text-danger" : "text-ink-3"}>
                    {formatNumber(failed)}
                  </span>
                </dd>
              </div>
            </dl>
            <p className="mt-1.5 text-[11px] text-ink-3">{sourceDetails(source)}</p>
          </li>
        );
      })}
    </ul>
  );
}

export function DiscoveryPath({ taskId, taskActive, taskType }: DiscoveryPathProps) {
  const discoveryQuery = useQuery({
    queryKey: ["task-discovery", taskId],
    queryFn: ({ signal }) => getTaskDiscovery(taskId, signal),
    enabled: Boolean(taskId),
    refetchInterval: taskActive ? 15_000 : false,
  });
  const data = discoveryQuery.data;
  const discovery = taskType === "discovery";

  return (
    <section className="rounded-panel border border-line bg-surface">
      <div className="flex flex-wrap items-start justify-between gap-2 border-b border-line px-4 py-4 sm:px-5">
        <div className="min-w-0">
          <h2 className="text-[17px] leading-6 font-semibold text-ink">采集路径</h2>
          <p className="mt-0.5 text-xs leading-5 text-ink-3">
            规则声明加运行时证据；不推断来源回退，也不按 URL 后缀猜测压缩形式。
          </p>
        </div>
        <Button
          size="sm"
          onClick={() => void discoveryQuery.refetch()}
          disabled={discoveryQuery.isFetching}
        >
          <RefreshCw
            className={discoveryQuery.isFetching ? "animate-spin" : undefined}
            size={13}
            aria-hidden="true"
          />
          刷新
        </Button>
      </div>

      {discoveryQuery.isError ? (
        <div className="px-4 py-4 sm:px-5">
          <ErrorNotice
            title="读取采集路径失败"
            message={
              discoveryQuery.error instanceof Error
                ? discoveryQuery.error.message
                : "采集路径服务暂时不可用。"
            }
            compact
            onRetry={() => void discoveryQuery.refetch()}
          />
        </div>
      ) : discoveryQuery.isPending ? (
        <div className="space-y-3 px-4 py-4 sm:px-5" aria-busy="true">
          <span className="sr-only" role="status">
            正在读取采集路径…
          </span>
          <div className="h-16 animate-pulse rounded-control bg-surface-muted" />
          <div className="h-24 animate-pulse rounded-control bg-surface-muted" />
        </div>
      ) : !data ? null : !data.available ? (
        <div className="space-y-3 px-4 py-4 sm:px-5">
          <div className="rounded-control border border-dashed border-line-strong px-4 py-5">
            <p className="text-sm font-medium text-ink">
              {data.evidence.reason === "details_cleared"
                ? "工作项数据已清理"
                : data.evidence.reason === "not_started"
                  ? "运行尚未开始"
                  : "还没有可展示的采集路径"}
            </p>
            <p className="mt-1 text-xs leading-5 text-ink-3">
              {data.evidence.message ?? "运行还没有产生工作项。"}
            </p>
          </div>
          <DeclaredBlock declared={data.declared} />
        </div>
      ) : (
        <div className="space-y-4 px-4 py-4 sm:px-5">
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
            <div className="rounded-control bg-surface-muted px-3 py-2">
              <p className="text-[11px] text-ink-3">
                {discovery ? "网址候选" : "商品网址"}
              </p>
              <p className="mt-0.5 text-lg font-semibold tabular text-ink">
                {formatNumber(data.observed?.totals.product_urls ?? 0)}
              </p>
            </div>
            <div className="rounded-control bg-surface-muted px-3 py-2">
              <p className="text-[11px] text-ink-3">导航页面/分片</p>
              <p className="mt-0.5 text-lg font-semibold tabular text-ink">
                {formatNumber(data.observed?.totals.navigation_items ?? 0)}
              </p>
            </div>
            <div className="rounded-control bg-surface-muted px-3 py-2">
              <p className="text-[11px] text-ink-3">来源 / 站点地图</p>
              <p className="mt-0.5 text-lg font-semibold tabular text-ink">
                {formatNumber(data.observed?.sources.length ?? 0)}
                <span className="text-sm font-normal text-ink-3">
                  {" "}
                  / {formatNumber(data.observed?.sitemaps.length ?? 0)}
                </span>
              </p>
            </div>
          </div>

          <DeclaredBlock declared={data.declared} />

          {data.observed && data.observed.sources.length ? (
            <div>
              <h3 className="mb-2 text-xs font-semibold text-ink-2">来源贡献</h3>
              <SourceCards sources={data.observed.sources} />
              <div className="hidden md:block">
                <SourceTable sources={data.observed.sources} />
              </div>
            </div>
          ) : null}

          {data.observed && data.observed.sitemaps.length ? (
            <div>
              <h3 className="mb-2 text-xs font-semibold text-ink-2">站点地图</h3>
              <ul className="space-y-2">
                {data.observed.sitemaps.map((sitemap) => (
                  <SitemapRow key={sitemap.url} sitemap={sitemap} />
                ))}
              </ul>
            </div>
          ) : null}

          {data.observed && data.observed.samples.length ? (
            <div>
              <h3 className="mb-2 text-xs font-semibold text-ink-2">样例 URL</h3>
              <ul className="space-y-2">
                {data.observed.samples.slice(0, 9).map((sample) => (
                  <li
                    key={`${sample.source ?? "unknown"}:${sample.url}`}
                    className="min-w-0 rounded-control border border-line px-3 py-2"
                  >
                    <div className="flex flex-wrap items-center gap-1.5">
                      <Badge tone="neutral" dot={false}>
                        {discoverySourceLabel(sample.source)}
                      </Badge>
                      <span className="text-[11px] text-ink-3">
                        {itemStateLabel(sample.state)}
                      </span>
                    </div>
                    <p
                      className="mt-1 truncate font-mono text-[11px] text-ink-2"
                      title={sample.url}
                    >
                      {sample.url}
                    </p>
                    {sample.parent_url ? (
                      <p
                        className={cn(
                          "mt-0.5 truncate text-[11px] text-ink-3",
                          "min-w-0",
                        )}
                        title={sample.parent_url}
                      >
                        父页面：{sample.parent_url}
                      </p>
                    ) : null}
                  </li>
                ))}
              </ul>
              {data.observed.samples.length > 9 ? (
                <p className="mt-1 text-[11px] text-ink-3">
                  仅展示前 9 条样例，接口每个来源最多返回 3 条。
                </p>
              ) : null}
            </div>
          ) : null}

          {data.evidence.missing.length ? (
            <p className="rounded-control border border-warning/25 bg-warning-soft px-3 py-2 text-xs leading-5 text-warning">
              旧运行或当前数据缺少：
              {data.evidence.missing
                .map((key) => MISSING_LABELS[key] ?? key)
                .join("、")}
              。缺失项显示为“未记录”，不做推断。
            </p>
          ) : null}
        </div>
      )}
    </section>
  );
}
