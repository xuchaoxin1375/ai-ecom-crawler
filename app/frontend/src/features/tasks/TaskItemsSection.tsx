import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, RefreshCw } from "lucide-react";
import { getTaskItems, type TaskItem } from "../../lib/api";
import {
  descriptionStatusLabel,
  descriptionStatusTone,
  discoverySourceLabel,
  formatNumber,
  itemStateLabel,
  itemStateTone,
} from "../../lib/format";
import { useDelayedFlag, useManualRefresh } from "../../lib/liveRefresh";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { DataTable, type DataTableColumn } from "../../components/ui/DataTable";
import { Select } from "../../components/ui/Input";
import { Tabs } from "../../components/ui/Tabs";
import { EmptyState } from "../../components/ui/EmptyState";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { previewDescriptionStatusRaw, productSummary } from "../sites/site";

type TaskTab = "product" | "url";

const PAGE_SIZE = 20;

interface TaskItemsSectionProps {
  taskId: string;
  taskActive: boolean;
  failedOnly?: boolean;
  defaultTab?: TaskTab;
}

export function TaskItemsSection({
  taskId,
  taskActive,
  failedOnly,
  defaultTab = "product",
}: TaskItemsSectionProps) {
  const [taskTab, setTaskTab] = useState<TaskTab>(defaultTab);
  const [page, setPage] = useState(0);
  const [sourceFilter, setSourceFilter] = useState("");

  // Keep live polling and the terminal read on separate keys so the final
  // items are fetched once the task settles.
  const itemsQuery = useQuery({
    queryKey: [
      "task-items",
      taskId,
      taskTab,
      page,
      taskActive ? "live" : "final",
      failedOnly,
      sourceFilter,
    ],
    queryFn: ({ signal }) =>
      getTaskItems(
        taskId,
        taskTab,
        PAGE_SIZE,
        page * PAGE_SIZE,
        failedOnly ? "FAILED" : undefined,
        "asc",
        signal,
        false,
        undefined,
        sourceFilter || undefined,
      ),
    enabled: Boolean(taskId),
    refetchInterval: taskActive ? 5_000 : false,
  });

  const sources = itemsQuery.data?.sources ?? [];

  const total = itemsQuery.data?.total ?? 0;
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const { refreshing, runRefresh } = useManualRefresh();
  const showUpdating = useDelayedFlag(itemsQuery.isFetching);

  const columns: DataTableColumn<TaskItem>[] = [
    {
      key: "item",
      header: taskTab === "product" ? "商品" : "网址",
      width: "30%",
      cell: (item) => (
        <div className="min-w-0">
          {taskTab === "product" ? (
            productSummary(item) ? (
              <p
                className="truncate text-sm font-medium text-ink"
                title={productSummary(item)}
              >
                {productSummary(item)}
              </p>
            ) : (
              <code
                className="block truncate font-mono text-[11px] text-ink-2"
                title={item.url}
              >
                {item.url}
              </code>
            )
          ) : (
            <code
              className="block truncate font-mono text-[11px] text-ink-2"
              title={item.url}
            >
              {item.url}
            </code>
          )}
          {taskTab === "product" && productSummary(item) ? (
            <p className="mt-0.5 truncate text-[11px] text-ink-3" title={item.url}>
              {item.url}
            </p>
          ) : null}
        </div>
      ),
    },
    {
      key: "source",
      header: "来源 / 父页面",
      width: "22%",
      cell: (item) => (
        <div className="min-w-0">
          <p className="truncate text-xs text-ink-2">
            {discoverySourceLabel(item.discovered_from)}
          </p>
          {item.parent_url ? (
            <p
              className="mt-0.5 truncate font-mono text-[11px] text-ink-3"
              title={item.parent_url}
            >
              {item.parent_url}
            </p>
          ) : null}
        </div>
      ),
    },
    {
      key: "state",
      header: "状态",
      width: "15%",
      cell: (item) => {
        const descriptionStatus = previewDescriptionStatusRaw(item);
        return (
          <div className="flex flex-wrap items-center gap-1">
            <Badge tone={itemStateTone(item.state)} dot={false}>
              {itemStateLabel(item.state)}
            </Badge>
            {taskTab === "product" &&
            descriptionStatus &&
            descriptionStatus.toLowerCase() !== "complete" ? (
              <Badge tone={descriptionStatusTone(descriptionStatus)} dot={false}>
                {descriptionStatusLabel(descriptionStatus)}
              </Badge>
            ) : null}
          </div>
        );
      },
    },
    {
      key: "attempts",
      header: "尝试",
      width: "7%",
      align: "right",
      cell: (item) => <span className="text-xs tabular">{item.attempts}</span>,
    },
    {
      key: "failure",
      header: "失败分类",
      width: "11%",
      cell: (item) => (
        <span className="text-xs text-ink-2">{item.failure_class || "—"}</span>
      ),
    },
    {
      key: "result",
      header: "结果",
      width: "15%",
      cell: (item) => (
        <span className="text-xs text-ink-3">
          {item.result.reason
            ? String(item.result.reason)
            : item.result.page
              ? `第 ${String(item.result.page)} 页`
              : "—"}
        </span>
      ),
    },
  ];

  return (
    <section id="task-items" className="rounded-panel border border-line bg-surface">
      <div className="space-y-3 border-b border-line px-4 py-4 sm:px-5">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div className="min-w-0">
            <h2 className="text-[17px] leading-6 font-semibold text-ink">
              {failedOnly ? "失败工作项" : "运行明细"}
            </h2>
            <p className="mt-0.5 text-xs leading-5 text-ink-3" role="status">
              {itemsQuery.isPending
                ? taskActive
                  ? failedOnly
                    ? "正在读取失败项…"
                    : "正在读取运行明细…"
                  : failedOnly
                    ? "运行已结束，正在更新失败项…"
                    : "运行已结束，正在更新结果…"
                : `共 ${formatNumber(total)} 条${
                    failedOnly ? "失败项" : ""
                  }${taskActive ? "，运行中每 5 秒刷新" : ""}${
                    showUpdating ? " · 更新中…" : ""
                  }`}
            </p>
          </div>
          <Tabs
            size="sm"
            ariaLabel="运行明细类型"
            items={
              [
                { key: "product", label: "商品" },
                { key: "url", label: "网址" },
              ] as const
            }
            value={taskTab}
            onChange={(next) => {
              setTaskTab(next);
              setSourceFilter("");
              setPage(0);
            }}
          />
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label className="flex items-center gap-1.5 text-[11px] text-ink-3">
            来源
            <Select
              aria-label="按来源筛选"
              className="h-8 w-[180px] max-w-[60vw] px-2 text-[11px]"
              value={sourceFilter}
              onChange={(event) => {
                setSourceFilter(event.target.value);
                setPage(0);
              }}
            >
              <option value="">全部来源</option>
              {sources
                .filter((source) => source.source)
                .map((source) => (
                  <option key={source.source} value={source.source ?? ""}>
                    {discoverySourceLabel(source.source)}（{formatNumber(source.count)}
                    ）
                  </option>
                ))}
            </Select>
          </label>
          <Button
            size="sm"
            className="ml-auto"
            onClick={() => void runRefresh(() => itemsQuery.refetch())}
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

      {itemsQuery.isError ? (
        <div className="px-4 pt-4">
          <ErrorNotice
            title={failedOnly ? "读取失败项失败" : "读取运行明细失败"}
            message={
              itemsQuery.error instanceof Error
                ? itemsQuery.error.message
                : failedOnly
                  ? "暂时无法读取失败项。"
                  : "暂时无法读取运行明细。"
            }
            compact
            onRetry={() => void itemsQuery.refetch()}
          />
        </div>
      ) : null}

      <DataTable
        headerTopClassName="top-0"
        caption={failedOnly ? "失败工作项" : "运行明细"}
        columns={columns}
        rows={itemsQuery.data?.items ?? []}
        rowKey={(item) => item.item_id}
        density="compact"
        loading={itemsQuery.isPending}
        mobileCards
        cardTitleKey="item"
        empty={
          <EmptyState
            title={failedOnly ? "没有失败项" : "没有明细"}
            description={
              failedOnly
                ? "本次运行没有失败的工作项。"
                : sourceFilter
                  ? "当前来源没有明细。"
                  : "运行还没有产生这类条目。"
            }
          />
        }
      />

      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-4 py-3 sm:px-5">
        <p className="text-xs text-ink-3">
          {total
            ? `第 ${page * PAGE_SIZE + 1}–${Math.min(total, (page + 1) * PAGE_SIZE)} 条，共 ${formatNumber(total)} 条 · 第 ${page + 1}/${pageCount} 页`
            : "没有可翻页的数据"}
        </p>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            size="sm"
            disabled={page === 0}
            onClick={() => setPage((value) => Math.max(0, value - 1))}
          >
            <ChevronLeft size={13} aria-hidden="true" />
            上一页
          </Button>
          <Button
            size="sm"
            disabled={page + 1 >= pageCount}
            onClick={() => setPage((value) => Math.min(pageCount - 1, value + 1))}
          >
            下一页
            <ChevronRight size={13} aria-hidden="true" />
          </Button>
        </div>
      </div>
    </section>
  );
}
