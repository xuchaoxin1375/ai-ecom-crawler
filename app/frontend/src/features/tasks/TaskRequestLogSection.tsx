import { useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, RefreshCw } from "lucide-react";
import {
  getTaskRequests,
  type TaskRequestLevel,
  type TaskRequestRecord,
} from "../../lib/api";
import { formatBytes, formatNumber, formatTime, type Tone } from "../../lib/format";
import { cn } from "../../lib/cn";
import { useDelayedFlag, useManualRefresh } from "../../lib/liveRefresh";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { DataTable, type DataTableColumn } from "../../components/ui/DataTable";
import { EmptyState } from "../../components/ui/EmptyState";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { SearchInput } from "../../components/ui/SearchInput";

const PAGE_SIZE = 50;

const LEVELS: { value: TaskRequestLevel; label: string }[] = [
  { value: "all", label: "全部" },
  { value: "errors", label: "错误" },
  { value: "retry", label: "重试" },
  { value: "429", label: "429" },
];

interface TaskRequestLogSectionProps {
  taskId: string;
  taskState: string;
}

function statusTone(status: number): Tone {
  if (status === 0 || status >= 500) return "danger";
  if (status >= 400) return "warning";
  if (status >= 300) return "info";
  return "success";
}

function statusLabel(status: number): string {
  return status === 0 ? "失败" : String(status);
}

function errorText(item: TaskRequestRecord): string {
  const parts: string[] = [];
  if (item.error) parts.push(item.error);
  if (item.retry_after != null) parts.push(`Retry-After ${item.retry_after}s`);
  return parts.join(" · ");
}

function requestUrl(item: TaskRequestRecord) {
  if (!/^https?:\/\//i.test(item.url)) {
    return (
      <code className="block truncate font-mono text-[11px] text-ink-2">
        {item.url}
      </code>
    );
  }
  return (
    <a
      className="block truncate font-mono text-[11px] text-accent hover:underline"
      href={item.url}
      target="_blank"
      rel="noreferrer"
      title={item.url}
    >
      {item.url}
    </a>
  );
}

export function TaskRequestLogSection({
  taskId,
  taskState,
}: TaskRequestLogSectionProps) {
  const [level, setLevel] = useState<TaskRequestLevel>("all");
  const [searchDraft, setSearchDraft] = useState("");
  const [query, setQuery] = useState("");
  const [page, setPage] = useState(0);

  const polling = ["RUNNING", "PAUSING", "CANCELLING"].includes(taskState);
  const requestsQuery = useQuery({
    queryKey: ["task-requests", taskId, level, query, page, polling ? "live" : "final"],
    queryFn: ({ signal }) =>
      getTaskRequests(
        taskId,
        {
          limit: PAGE_SIZE,
          offset: page * PAGE_SIZE,
          level,
          q: query || undefined,
        },
        signal,
      ),
    enabled: Boolean(taskId),
    placeholderData: keepPreviousData,
    refetchInterval: polling ? 5_000 : false,
    refetchIntervalInBackground: false,
    staleTime: 0,
  });

  const data = requestsQuery.data;
  const items = data?.items ?? [];
  const total = data?.total ?? 0;
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const { refreshing, runRefresh } = useManualRefresh();
  const showUpdating = useDelayedFlag(requestsQuery.isFetching);
  const currentPage = Math.min(page, pageCount - 1);

  function applySearch() {
    const next = searchDraft.trim();
    setQuery(next);
    setPage(0);
  }

  function clearSearch() {
    setSearchDraft("");
    setQuery("");
    setPage(0);
  }

  function resetFilters() {
    setLevel("all");
    setSearchDraft("");
    setQuery("");
    setPage(0);
  }

  const columns: DataTableColumn<TaskRequestRecord>[] = [
    {
      key: "ts",
      header: "时间",
      width: 150,
      cell: (item) => (
        <span className="tabular text-xs text-ink-2" title={item.ts}>
          {formatTime(item.ts, true)}
        </span>
      ),
    },
    {
      key: "status",
      header: "状态",
      width: 84,
      cell: (item) => (
        <Badge tone={statusTone(item.status)} dot={false}>
          {statusLabel(item.status)}
        </Badge>
      ),
    },
    {
      key: "engine",
      header: "引擎",
      width: 84,
      cell: (item) => (
        <code className="font-mono text-[11px] text-ink-2">{item.engine}</code>
      ),
    },
    {
      key: "url",
      header: "URL",
      width: 360,
      cell: requestUrl,
    },
    {
      key: "attempt",
      header: "尝试",
      width: 68,
      align: "right",
      cell: (item) => <span className="text-xs tabular">{item.attempt}</span>,
    },
    {
      key: "duration",
      header: "耗时",
      width: 88,
      align: "right",
      cell: (item) => (
        <span className="text-xs tabular text-ink-2">
          {formatNumber(Math.round(item.duration_ms))} ms
        </span>
      ),
    },
    {
      key: "bytes",
      header: "大小",
      width: 88,
      align: "right",
      cell: (item) => (
        <span className="text-xs tabular text-ink-2">{formatBytes(item.bytes)}</span>
      ),
    },
    {
      key: "error",
      header: "错误",
      width: 240,
      cell: (item) => {
        const text = errorText(item);
        return (
          <span
            className={cn(
              "block truncate text-xs",
              item.error ? "text-danger" : "text-ink-3",
            )}
            title={text || undefined}
          >
            {text || "—"}
          </span>
        );
      },
    },
  ];

  const unavailable = data && !data.available;
  const filteredEmpty = Boolean(data?.available && data.total === 0);
  const summary = data
    ? data.available
      ? `${level === "all" && !query ? "共" : "匹配"} ${formatNumber(total)} 条${
          polling ? "，运行中每 5 秒刷新" : ""
        }${showUpdating ? " · 更新中…" : ""}`
      : data.reason === "not_started"
        ? "运行尚未开始"
        : "无请求记录"
    : "正在读取请求日志…";

  return (
    <section className="rounded-panel border border-line bg-surface">
      <div className="flex flex-col gap-3 border-b border-line px-4 py-4 sm:px-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 className="text-[17px] leading-6 font-semibold text-ink">请求日志</h2>
            <p className="mt-0.5 text-xs leading-5 text-ink-3" role="status">
              {summary}
            </p>
          </div>
          <div className="flex shrink-0 items-center gap-2">
            <Button
              size="sm"
              onClick={() => void runRefresh(() => requestsQuery.refetch())}
              disabled={refreshing}
            >
              <RefreshCw
                className={refreshing ? "animate-spin" : undefined}
                size={13}
                aria-hidden="true"
              />
              刷新
            </Button>
          </div>
        </div>

        {!unavailable ? (
          <div className="flex flex-col gap-2 lg:flex-row lg:items-center lg:justify-between">
            <div
              className="flex flex-wrap items-center gap-1.5"
              role="group"
              aria-label="请求筛选"
            >
              {LEVELS.map((option) => (
                <button
                  key={option.value}
                  type="button"
                  aria-pressed={level === option.value}
                  className={cn(
                    "inline-flex h-7 items-center rounded-full border px-2.5 text-[11px] font-medium",
                    level === option.value
                      ? "border-accent/30 bg-accent-soft text-accent"
                      : "border-line bg-surface text-ink-2 hover:bg-surface-muted",
                  )}
                  onClick={() => {
                    setLevel(option.value);
                    setPage(0);
                  }}
                >
                  {option.label}
                </button>
              ))}
            </div>
            <SearchInput
              className="w-full lg:w-72"
              value={searchDraft}
              onChange={(event) => setSearchDraft(event.target.value)}
              onClear={clearSearch}
              onBlur={applySearch}
              onKeyDown={(event) => {
                if (event.key === "Enter") {
                  event.preventDefault();
                  applySearch();
                }
              }}
              placeholder="搜索 URL 或错误摘要"
              aria-label="搜索请求日志"
              clearLabel="清空请求搜索"
            />
          </div>
        ) : null}
      </div>

      {data?.truncated ? (
        <div
          className="mx-4 mt-4 rounded-panel border border-warning/25 bg-warning-soft px-4 py-3 text-sm leading-6 text-warning sm:mx-5"
          role="status"
        >
          请求日志达到容量上限，只显示已记录的部分
          {data.truncated_reason === "records" ? "（行数上限）" : ""}
          {data.truncated_reason === "bytes" ? "（字节上限）" : ""}。
        </div>
      ) : null}

      {data && data.skipped_lines > 0 ? (
        <div
          className="mx-4 mt-4 rounded-panel border border-line bg-surface-muted px-4 py-3 text-sm leading-6 text-ink-2 sm:mx-5"
          role="status"
        >
          有 {formatNumber(data.skipped_lines)}{" "}
          行记录无法解析，已跳过；表格只展示可解析记录。
        </div>
      ) : null}

      {requestsQuery.isError ? (
        <div className="px-4 pt-4 sm:px-5">
          <ErrorNotice
            title="读取请求日志失败"
            message={
              requestsQuery.error instanceof Error
                ? requestsQuery.error.message
                : "暂时无法读取请求日志。"
            }
            compact
            onRetry={() => void requestsQuery.refetch()}
          />
        </div>
      ) : null}

      {unavailable && data ? (
        <EmptyState
          title={
            data.reason === "not_started"
              ? "运行尚未开始"
              : data.reason === "legacy"
                ? "该运行来自旧版本"
                : "本次运行还没有记录到请求"
          }
          description={
            data.reason === "not_started"
              ? "任务开始后，每次抓取尝试会出现在这里。"
              : data.reason === "legacy"
                ? "旧运行没有请求记录；请求数、重试和 429 只对新运行可用。"
                : polling
                  ? "运行中每 5 秒刷新；已发出的抓取尝试会出现在这里。"
                  : "本次运行没有请求记录。"
          }
        />
      ) : filteredEmpty ? (
        <EmptyState
          title="当前筛选没有匹配的请求"
          description="换一个筛选条件或清空搜索，查看本次运行的全部请求。"
          action={
            <Button size="sm" onClick={resetFilters}>
              清除筛选
            </Button>
          }
        />
      ) : (
        <>
          <DataTable
            caption="请求日志"
            columns={columns}
            rows={items}
            rowKey={(item) => String(item.seq)}
            density="compact"
            resizeKey="task-requests"
            mobileCards={false}
            loading={requestsQuery.isPending}
            empty={
              <EmptyState
                title="这一页没有记录"
                description="结果可能已经更新；回到第一页继续查看。"
                action={
                  total > 0 ? (
                    <Button size="sm" onClick={() => setPage(0)}>
                      回到第一页
                    </Button>
                  ) : undefined
                }
              />
            }
          />

          <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-4 py-3 sm:px-5">
            <p className="text-xs text-ink-3">
              {total ? `第 ${currentPage + 1} / ${pageCount} 页` : "没有可翻页的数据"}
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <Button
                size="sm"
                disabled={currentPage === 0}
                onClick={() => setPage(Math.max(0, currentPage - 1))}
              >
                <ChevronLeft size={13} aria-hidden="true" />
                上一页
              </Button>
              <Button
                size="sm"
                disabled={currentPage + 1 >= pageCount}
                onClick={() => setPage(Math.min(pageCount - 1, currentPage + 1))}
              >
                下一页
                <ChevronRight size={13} aria-hidden="true" />
              </Button>
            </div>
          </div>
        </>
      )}
    </section>
  );
}
