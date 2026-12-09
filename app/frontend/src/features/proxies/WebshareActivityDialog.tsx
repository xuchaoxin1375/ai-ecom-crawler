import * as Dialog from "@radix-ui/react-dialog";
import { keepPreviousData, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, RefreshCw, X } from "lucide-react";
import { useEffect, useState } from "react";

import {
  getProxyWebshareActivity,
  getProxyWebshareSettings,
  type ProxyWebshareActivityItem,
} from "../../lib/api";
import { formatBytes, formatNumber } from "../../lib/format";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import type { DataTableColumn } from "../../components/ui/DataTable";
import { EmptyState } from "../../components/ui/EmptyState";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { ListTable } from "../../components/ui/ListTable";
import { LoadingState } from "../../components/ui/LoadingState";
import { Select } from "../../components/ui/Input";
import { Switch } from "../../components/ui/Switch";
import { formatTimestamp } from "./proxyFormat";

const DEFAULT_MINUTES = 30;
const RANGE_OPTIONS = [
  { value: 1, label: "最近 1 分钟" },
  { value: 5, label: "最近 5 分钟" },
  { value: 10, label: "最近 10 分钟" },
  { value: 15, label: "最近 15 分钟" },
  { value: 30, label: "最近 30 分钟" },
  { value: 60, label: "最近 1 小时" },
  { value: 360, label: "最近 6 小时" },
  { value: 1440, label: "最近 24 小时" },
  { value: 8640, label: "最近 6 天" },
] as const;
const PAGE_SIZE_OPTIONS = [10, 20, 50, 100] as const;
const ACTIVITY_COUNT_CAP = 10_000;
// Pages of one frozen window stay valid briefly: going back is instant and
// the prefetched next page is reused within this window.
const ACTIVITY_STALE_MS = 60_000;

const ERROR_LABELS: Record<string, string> = {
  client_connect_forbidden_host: "目标站点拒绝代理",
  client_connect_not_allowed: "目标站点不允许访问",
  client_connect_failed: "目标连接失败",
  client_connect_timeout: "目标连接超时",
  target_read_timeout: "目标读取超时",
  target_read_failed: "目标读取失败",
  target_write_timeout: "目标写入超时",
  no_proxies_allocated: "没有可用代理",
  proxy_authentication_failed: "代理认证失败",
  proxy_connect_timeout: "代理连接超时",
};

function errorLabel(code: string): string {
  return ERROR_LABELS[code] ?? code;
}

function formatDuration(value: number | null): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return value < 1 ? `${Math.round(value * 1000)} ms` : `${value.toFixed(2)} s`;
}

function activityColumns(): DataTableColumn<ProxyWebshareActivityItem>[] {
  return [
    {
      key: "time",
      header: "时间",
      width: 165,
      cell: (item) => (
        <span className="text-xs whitespace-nowrap text-ink-2">
          {formatTimestamp(item.timestamp)}
        </span>
      ),
    },
    {
      key: "status",
      header: "状态",
      width: 80,
      cell: (item) => (
        <Badge tone={item.success ? "success" : "danger"} dot>
          {item.success ? "成功" : "失败"}
        </Badge>
      ),
    },
    {
      key: "target",
      header: "目标",
      width: 240,
      cell: (item) => {
        const target = item.domain || item.hostname || "—";
        const label = `${target}${item.port ? `:${item.port}` : ""}`;
        return (
          <span
            className="block max-w-[260px] truncate font-mono text-xs text-ink"
            title={label}
          >
            {label}
          </span>
        );
      },
    },
    {
      key: "bytes",
      header: "字节",
      width: 90,
      align: "right",
      cell: (item) => (
        <span className="text-xs tabular text-ink-2">{formatBytes(item.bytes)}</span>
      ),
    },
    {
      key: "duration",
      header: "耗时",
      width: 90,
      align: "right",
      cell: (item) => (
        <span className="text-xs tabular text-ink-2">
          {formatDuration(item.request_duration)}
        </span>
      ),
    },
    {
      key: "error",
      header: "错误",
      width: 230,
      cell: (item) =>
        item.error_reason ? (
          <span
            className="block max-w-[250px] truncate font-mono text-[11px] text-danger"
            title={item.error_reason}
          >
            {errorLabel(item.error_reason)}
          </span>
        ) : (
          <span className="text-xs text-ink-3">—</span>
        ),
    },
  ];
}

interface WebshareActivityDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
}

/**
 * Read-only Webshare request activity. The dialog is mounted with the page but
 * only fetches while open. Pages are fetched with the activity cursor; the
 * cursor stack keeps previous/next navigation stable for the current window.
 * The window end is anchored when the dialog opens, the range/filter
 * changes, or the user refreshes, so every page of one snapshot shares the
 * same time bounds and totals; the next page is prefetched in the
 * background while the current one is shown.
 */
export function WebshareActivityDialog({
  open,
  onOpenChange,
}: WebshareActivityDialogProps) {
  const queryClient = useQueryClient();
  const [minutes, setMinutes] = useState(DEFAULT_MINUTES);
  const [failedOnly, setFailedOnly] = useState(false);
  const [pageSize, setPageSize] = useState(50);
  const [cursorStack, setCursorStack] = useState<string[]>([]);
  const [windowEnd, setWindowEnd] = useState(() => new Date().toISOString());
  // Transient per-dialog outbound token: "auto", "direct", or a decimal
  // index into the configured candidate chain. Never persisted.
  const [outboundSelection, setOutboundSelection] = useState("auto");
  const [wasOpen, setWasOpen] = useState(open);
  // Adjust during render so the first enabled query already uses the fresh
  // anchor instead of fetching once with the stale mount-time window.
  if (open && !wasOpen) {
    setWasOpen(true);
    setWindowEnd(new Date().toISOString());
    setCursorStack([]);
    setOutboundSelection("auto");
  }
  if (!open && wasOpen) {
    setWasOpen(false);
  }
  const cursor = cursorStack.at(-1) ?? "";
  const page = cursorStack.length + 1;
  const settingsQuery = useQuery({
    queryKey: ["proxies", "settings"],
    queryFn: ({ signal }) => getProxyWebshareSettings(signal),
    enabled: open,
    staleTime: 60_000,
  });
  const outboundCandidates = (
    settingsQuery.data?.webshare.outbound_proxies?.length
      ? settingsQuery.data.webshare.outbound_proxies
      : settingsQuery.data?.webshare.outbound_proxy_masked
        ? [settingsQuery.data.webshare.outbound_proxy_masked]
        : []
  ) as string[];
  const outboundActiveMasked =
    settingsQuery.data?.webshare.outbound_active_masked ?? "";
  const activity = useQuery({
    queryKey: [
      "proxies",
      "webshare-activity",
      minutes,
      failedOnly,
      pageSize,
      cursor,
      windowEnd,
      outboundSelection,
    ],
    queryFn: ({ signal }) =>
      getProxyWebshareActivity(
        {
          minutes,
          failedOnly,
          limit: pageSize,
          startingAfter: cursor,
          until: windowEnd,
          outbound: outboundSelection,
        },
        signal,
      ),
    enabled: open,
    staleTime: ACTIVITY_STALE_MS,
    retry: false,
    placeholderData: keepPreviousData,
  });

  const rows = activity.data?.items ?? [];
  const count = activity.data?.count ?? 0;
  const capped = count >= ACTIVITY_COUNT_CAP;
  const pageCount =
    count > 0 && !capped ? Math.max(page, Math.ceil(count / pageSize)) : 0;
  const rangeLabel =
    RANGE_OPTIONS.find((option) => option.value === minutes)?.label ?? "最近 30 分钟";
  const loadedAt = activity.data?.fetched_at;
  const effectiveOutbound = activity.data
    ? (activity.data.outbound_masked ?? "") || "直连"
    : "";
  const nextCursor = activity.data?.next_starting_after ?? "";
  const canGoNext = Boolean(activity.data?.has_more && nextCursor);
  const summary = activity.isPending
    ? "正在读取…"
    : activity.isError
      ? "无法读取"
      : `${formatNumber(count)}${capped ? "+" : ""} 条 · 第 ${page}${
          pageCount ? ` / ${pageCount}` : ""
        } 页`;

  // Prefetch the next page while the current one is on screen so the
  // next click renders from cache instead of waiting on a round trip.
  useEffect(() => {
    if (!open || !canGoNext || !nextCursor || activity.isPlaceholderData) return;
    void queryClient.prefetchQuery({
      queryKey: [
        "proxies",
        "webshare-activity",
        minutes,
        failedOnly,
        pageSize,
        nextCursor,
        windowEnd,
        outboundSelection,
      ],
      queryFn: ({ signal }) =>
        getProxyWebshareActivity(
          {
            minutes,
            failedOnly,
            limit: pageSize,
            startingAfter: nextCursor,
            until: windowEnd,
            outbound: outboundSelection,
          },
          signal,
        ),
      staleTime: ACTIVITY_STALE_MS,
    });
  }, [
    open,
    canGoNext,
    nextCursor,
    minutes,
    failedOnly,
    pageSize,
    windowEnd,
    outboundSelection,
    queryClient,
    activity.isPlaceholderData,
  ]);

  function resetWindow() {
    setWindowEnd(new Date().toISOString());
    setCursorStack([]);
  }

  function changeRange(value: number) {
    setMinutes(value);
    resetWindow();
  }

  function changeFailedOnly(value: boolean) {
    setFailedOnly(value);
    resetWindow();
  }

  function changePageSize(value: number) {
    setPageSize(value);
    setCursorStack([]);
  }

  function showNextPage() {
    if (!nextCursor) return;
    setCursorStack((stack) => [...stack, nextCursor]);
  }

  function showPreviousPage() {
    setCursorStack((stack) => stack.slice(0, -1));
  }

  // Refresh starts a new snapshot window at the first page instead of
  // refetching the current cursor against a shifted window.
  function refreshActivity() {
    resetWindow();
  }

  function handleOpenChange(value: boolean) {
    if (!value) setCursorStack([]);
    onOpenChange(value);
  }

  return (
    <Dialog.Root open={open} onOpenChange={handleOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-50 bg-ink/35" />
        <Dialog.Content className="animate-dialog-in fixed left-1/2 top-1/2 z-50 flex h-[min(90dvh,760px)] w-[min(1080px,calc(100vw-24px))] -translate-x-1/2 -translate-y-1/2 flex-col overflow-hidden rounded-overlay border border-line bg-surface shadow-overlay focus:outline-none">
          <header className="flex shrink-0 items-start justify-between gap-4 border-b border-line px-4 py-3 sm:px-5">
            <div className="min-w-0">
              <Dialog.Title className="text-[18px] leading-6 font-semibold text-ink">
                最近请求
              </Dialog.Title>
              <Dialog.Description className="mt-0.5 max-w-3xl text-xs leading-5 text-ink-3">
                Webshare 逐请求活动，默认显示最近 30
                分钟；翻页共用同一时间窗口，点刷新重新锚定到最新数据。保留目标域名、字节和错误原因；
                客户端 IP 和完整代理地址不会返回。
              </Dialog.Description>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control text-ink-3 hover:bg-surface-muted hover:text-ink"
                aria-label="关闭最近请求"
              >
                <X size={17} aria-hidden="true" />
              </button>
            </Dialog.Close>
          </header>

          <div className="flex shrink-0 flex-wrap items-center gap-3 border-b border-line px-4 py-3 sm:px-5">
            <label className="flex items-center gap-1.5 text-xs text-ink-3">
              <span className="hidden sm:inline">时间范围</span>
              <Select
                aria-label="请求时间范围"
                className="h-10 w-32 lg:h-8"
                value={minutes}
                onChange={(event) => changeRange(Number(event.target.value))}
              >
                {RANGE_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </Select>
            </label>
            <div className="flex items-center gap-2 text-xs text-ink-3">
              <Switch
                checked={failedOnly}
                label="仅显示失败请求"
                onChange={changeFailedOnly}
              />
              仅失败
            </div>
            <Button
              variant="secondary"
              size="sm"
              disabled={activity.isFetching}
              onClick={refreshActivity}
            >
              <RefreshCw
                size={14}
                className={activity.isFetching ? "animate-spin" : undefined}
                aria-hidden="true"
              />
              刷新
            </Button>
            <label className="flex items-center gap-1.5 text-xs text-ink-3">
              <span className="hidden sm:inline">出口</span>
              <Select
                aria-label="拉取出口"
                className="h-10 w-48 lg:h-8"
                value={outboundSelection}
                onChange={(event) => setOutboundSelection(event.target.value)}
              >
                <option value="auto">
                  {outboundActiveMasked
                    ? `自动（${outboundActiveMasked}）`
                    : "自动（候选链）"}
                </option>
                {outboundCandidates.map((candidate, index) => (
                  <option key={`${index}:${candidate}`} value={String(index)}>
                    {candidate}
                  </option>
                ))}
                <option value="direct">直连</option>
              </Select>
            </label>
            <span className="ml-auto hidden text-xs text-ink-3 sm:inline">
              {rangeLabel}
              {effectiveOutbound ? ` · 出口 ${effectiveOutbound}` : ""}
              {loadedAt ? ` · 更新于 ${formatTimestamp(loadedAt)}` : ""}
            </span>
          </div>

          <div className="flex min-h-0 flex-1 flex-col gap-3 px-4 py-3 sm:px-5">
            {activity.isError ? (
              <ErrorNotice
                compact
                title="无法读取最近请求"
                message={
                  activity.error instanceof Error
                    ? activity.error.message
                    : String(activity.error)
                }
                onRetry={() => activity.refetch()}
              />
            ) : null}
            {activity.isPending ? (
              <div className="px-1 py-2">
                <LoadingState
                  label="正在读取 Webshare 最近请求"
                  description={rangeLabel}
                  className="border-0 bg-transparent px-0 py-0"
                />
              </div>
            ) : activity.isError ? null : (
              <ListTable
                key={`${minutes}:${failedOnly}:${pageSize}:${windowEnd}:${cursor}`}
                className="flex min-h-0 flex-1 flex-col overflow-hidden rounded-panel border border-line"
                tableKey="proxy-webshare-activity"
                caption="Webshare 最近请求"
                rows={rows}
                rowKey={(item) =>
                  `${item.timestamp}:${item.domain}:${item.port ?? ""}:${item.bytes}`
                }
                columns={activityColumns()}
                status={`${formatNumber(count)}${capped ? "+" : ""} 条`}
                empty={
                  <EmptyState
                    title="最近没有请求"
                    description={
                      failedOnly
                        ? "当前时间窗口内没有失败请求；关闭「仅失败」查看全部活动。"
                        : "当前时间窗口内没有可显示的请求；可以换一个时间范围再试。"
                    }
                  />
                }
                loadingRows={8}
                mobileCards
                cardTitleKey="target"
                toolbarActionsClassName="hidden sm:flex"
                headerTopClassName="top-0"
                scrollerClassName="list-scroll min-h-0 flex-1 overflow-y-auto"
              />
            )}
          </div>

          <footer className="flex shrink-0 flex-wrap items-center justify-between gap-2 border-t border-line px-4 py-3 sm:px-5">
            <p
              className="text-xs text-ink-3"
              title={
                capped
                  ? "Webshare 活动接口单次最多返回 10,000 条记录，缩小时间范围可查看更早或更细的数据。"
                  : undefined
              }
            >
              {summary}
            </p>
            <div className="flex flex-wrap items-center gap-2">
              <label className="flex items-center gap-1.5 text-xs text-ink-3">
                每页
                <Select
                  aria-label="每页请求数"
                  className="h-10 w-20 lg:h-8"
                  value={pageSize}
                  onChange={(event) => changePageSize(Number(event.target.value))}
                >
                  {PAGE_SIZE_OPTIONS.map((option) => (
                    <option key={option} value={option}>
                      {option}
                    </option>
                  ))}
                </Select>
                条
              </label>
              <Button
                size="sm"
                variant="secondary"
                aria-label="上一页"
                disabled={page <= 1 || activity.isFetching}
                onClick={showPreviousPage}
              >
                <ChevronLeft size={14} aria-hidden="true" />
                <span className="hidden sm:inline">上一页</span>
              </Button>
              <Button
                size="sm"
                variant="secondary"
                aria-label="下一页"
                disabled={!canGoNext || activity.isFetching}
                onClick={showNextPage}
              >
                <span className="hidden sm:inline">下一页</span>
                <ChevronRight size={14} aria-hidden="true" />
              </Button>
            </div>
          </footer>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
