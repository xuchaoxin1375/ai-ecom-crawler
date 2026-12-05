import { Link } from "react-router-dom";
import type { TaskUrlStatus } from "../../lib/api";
import { itemStateLabel, formatAmount } from "../../lib/format";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import {
  failureClassLabel,
  itemReasonText,
  urlStatusLabel,
  urlStatusNoteLabel,
  urlStatusTone,
} from "./csvSearch";

interface UrlStatusStripProps {
  data: TaskUrlStatus | undefined;
  loading: boolean;
  error: string | null;
  onRetry: () => void;
  onShowCsvRow: (url: string) => void;
}

function csvPrice(
  amount: string | number | null | undefined,
  currency: string | null | undefined,
): string {
  if (!amount) return "";
  return `${formatAmount(amount)} ${currency || ""}`.trim();
}

export function UrlStatusStrip({
  data,
  loading,
  error,
  onRetry,
  onShowCsvRow,
}: UrlStatusStripProps) {
  if (error) {
    return (
      <div
        className="flex flex-wrap items-center gap-2 border-b border-line bg-surface-muted px-4 py-2.5 text-xs text-ink-2"
        role="status"
      >
        <Badge tone="danger" dot={false}>
          URL 核查失败
        </Badge>
        <span className="min-w-0 break-words">{error}</span>
        <Button size="sm" variant="ghost" onClick={onRetry}>
          重试
        </Button>
      </div>
    );
  }
  if (!data) {
    return (
      <div
        className="border-b border-line bg-surface-muted px-4 py-2.5 text-xs text-ink-3"
        role="status"
      >
        {loading ? "正在核查 URL 采集状态…" : null}
      </div>
    );
  }

  const failedOrExcluded = data.status === "failed" || data.status === "excluded";
  const firstCsvMatch = data.csv.matches[0];
  return (
    <div
      className="border-b border-line bg-surface-muted px-4 py-2.5"
      role="status"
      aria-live="polite"
    >
      <div className="flex flex-wrap items-center gap-x-2 gap-y-1.5">
        <Badge tone={urlStatusTone(data.status)} dot={false}>
          {urlStatusLabel(data.status)}
        </Badge>
        <code
          className="min-w-0 max-w-full truncate font-mono text-[11px] text-ink-2"
          title={data.normalized_url}
        >
          {data.normalized_url}
        </code>
        <span className="text-[11px] text-ink-3 tabular">
          CSV {data.csv.match_total} · 工作项 {data.items.match_total}
        </span>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-[11px] sm:ml-auto">
          {firstCsvMatch ? (
            <button
              type="button"
              className="font-medium text-accent hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40"
              onClick={() => onShowCsvRow(firstCsvMatch.source_url)}
            >
              在表格中查看
            </button>
          ) : null}
          {failedOrExcluded && data.items.available ? (
            <Link
              className="font-medium text-accent hover:underline"
              to="?items=failed"
            >
              查看失败工作项
            </Link>
          ) : null}
          <a
            className="font-medium text-accent hover:underline"
            href={data.normalized_url}
            target="_blank"
            rel="noreferrer"
          >
            打开来源页
          </a>
        </div>
      </div>

      {data.notes.length ? (
        <p className="mt-1 text-[11px] leading-5 text-ink-3">
          {data.notes.map(urlStatusNoteLabel).join(" ")}
        </p>
      ) : null}

      {!data.csv.available ? (
        <p className="mt-1 text-[11px] leading-5 text-ink-3">
          采集结果不可用，不能读取 CSV 行。
        </p>
      ) : null}
      {!data.items.available ? (
        <p className="mt-1 text-[11px] leading-5 text-ink-3">
          过程数据不可用，不能判断失败、排除或待处理状态。
        </p>
      ) : null}

      {data.csv.matches.length || data.items.matches.length ? (
        <details className="mt-1.5">
          <summary className="cursor-pointer text-[11px] font-medium text-ink-2">
            核查明细
          </summary>
          <div className="mt-1.5 space-y-2 text-[11px] leading-5 text-ink-2">
            {data.csv.matches.length ? (
              <div>
                <p className="font-medium text-ink-3">CSV 命中</p>
                <ul className="mt-1 space-y-1">
                  {data.csv.matches.map((row) => (
                    <li key={`${row.index}-${row.source_url}`} className="min-w-0">
                      <span className="font-medium text-ink">
                        {row.name || "未命名商品"}
                      </span>
                      {row.price_amount ? (
                        <span className="ml-1 tabular">
                          {csvPrice(row.price_amount, row.price_currency)}
                        </span>
                      ) : null}
                      {row.brand || row.category ? (
                        <span className="ml-1 text-ink-3">
                          {[row.brand, row.category].filter(Boolean).join(" · ")}
                        </span>
                      ) : null}
                      <a
                        className="ml-1 block truncate font-mono text-accent hover:underline"
                        href={row.source_url}
                        target="_blank"
                        rel="noreferrer"
                        title={row.source_url}
                      >
                        {row.source_url}
                      </a>
                    </li>
                  ))}
                </ul>
              </div>
            ) : null}

            {data.items.matches.length ? (
              <div>
                <p className="font-medium text-ink-3">工作项</p>
                <ul className="mt-1 space-y-1">
                  {data.items.matches.map((item) => {
                    const reason = itemReasonText(item);
                    return (
                      <li key={item.item_id} className="min-w-0">
                        <div className="flex flex-wrap items-center gap-1.5">
                          <Badge tone="neutral" dot={false}>
                            {item.item_type === "product" ? "商品" : "导航"}
                          </Badge>
                          <Badge
                            tone={
                              item.state === "FAILED"
                                ? "danger"
                                : item.state === "EXCLUDED"
                                  ? "warning"
                                  : item.state === "DONE"
                                    ? "success"
                                    : "neutral"
                            }
                            dot={false}
                          >
                            {itemStateLabel(item.state)}
                          </Badge>
                          <span className="text-ink-3 tabular">
                            尝试 {item.attempts}
                          </span>
                          {item.failure_class ? (
                            <span className="text-ink-3">
                              {failureClassLabel(item.failure_class)}
                            </span>
                          ) : null}
                          {item.name ? (
                            <span className="font-medium text-ink">{item.name}</span>
                          ) : null}
                          {item.price_amount ? (
                            <span className="tabular">
                              {csvPrice(item.price_amount, item.price_currency)}
                            </span>
                          ) : null}
                        </div>
                        {reason ? (
                          <p className="mt-0.5 break-words text-ink-3">{reason}</p>
                        ) : null}
                        {item.parent_url ? (
                          <p
                            className="mt-0.5 truncate font-mono text-[10px] text-ink-3"
                            title={item.parent_url}
                          >
                            父页面 {item.parent_url}
                          </p>
                        ) : null}
                      </li>
                    );
                  })}
                </ul>
              </div>
            ) : null}
          </div>
        </details>
      ) : null}
    </div>
  );
}
