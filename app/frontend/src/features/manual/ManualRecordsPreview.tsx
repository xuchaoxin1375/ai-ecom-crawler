import { useEffect, useRef, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { X } from "lucide-react";
import { getTaskCsv, type TaskCsvPage } from "../../lib/api";
import { formatNumber } from "../../lib/format";
import { Button } from "../../components/ui/Button";
import type { DataTableColumn } from "../../components/ui/DataTable";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { InfoHint } from "../../components/ui/InfoHint";
import { Select } from "../../components/ui/Input";
import { ListTable } from "../../components/ui/ListTable";
import { SearchInput } from "../../components/ui/SearchInput";
import { TableFilterPanel } from "../../components/ui/TableFilterPanel";
import { TableFooter } from "../../components/ui/TableFooter";
import { TablePagination } from "../../components/ui/TablePagination";
import { TableScrollbar } from "../../components/ui/TableScrollbar";
import type { ToolbarTier } from "../../components/ui/toolbarTier";
import type { TableSort } from "../../components/ui/tablePreferences";
import { useStickyFooterHeight } from "../../components/ui/useStickyFooterHeight";

const PAGE_SIZE = 20;
const PAGE_SIZE_OPTIONS = [20, 50, 100] as const;
const MOBILE_CARDS_BREAKPOINT = 560;
const PREVIEW_TOOLBAR_THRESHOLDS = { medium: 640, wide: 900 } as const;
const MANUAL_PREVIEW_HELP =
  "按运行锁定的输出列显示通用记录；支持关键词搜索、表头排序与分页。系统列（页序号／行序号）只在检查与问题定位中使用，不进入导出列；点击“显示选项”可隐藏、排序或调整列宽。";

interface ManualRecordsPreviewProps {
  taskId: string;
  live: boolean;
  cleared?: boolean;
}

function cellValue(value: unknown): string {
  if (value === null || value === undefined) return "—";
  if (typeof value === "string") return value === "" ? "—" : value;
  if (typeof value === "number") return String(value);
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
}

/**
 * Data preview for a manual (generic records) run. Columns come from the
 * output-column snapshot locked at run start; system columns (page index and
 * row index) are never exported and are not shown in the locked export
 * columns. The preview reads the same CSV projection used by downloads.
 */
export function ManualRecordsPreview({
  taskId,
  live,
  cleared = false,
}: ManualRecordsPreviewProps) {
  const [page, setPage] = useState(0);
  const [pageSize, setPageSize] = useState(PAGE_SIZE);
  const [searchDraft, setSearchDraft] = useState("");
  const [search, setSearch] = useState("");
  const [sort, setSort] = useState<TableSort>(null);
  const [filterOpen, setFilterOpen] = useState(false);
  const [draftSearch, setDraftSearch] = useState("");
  const [containerWidth, setContainerWidth] = useState(0);
  const scrollerRef = useRef<HTMLDivElement | null>(null);
  const cardRef = useRef<HTMLElement | null>(null);
  const composingRef = useRef(false);
  const [setStickyFooterElement] = useStickyFooterHeight();

  useEffect(() => {
    if (composingRef.current) return;
    const timer = window.setTimeout(() => {
      setSearch(searchDraft.trim());
      setPage(0);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [searchDraft]);

  useEffect(() => {
    const element = cardRef.current;
    if (!element) return;
    const update = () => setContainerWidth(element.clientWidth);
    update();
    if (typeof ResizeObserver === "undefined") {
      window.addEventListener("resize", update);
      return () => window.removeEventListener("resize", update);
    }
    const observer = new ResizeObserver(update);
    observer.observe(element);
    return () => observer.disconnect();
  }, []);

  const query = useQuery<TaskCsvPage>({
    queryKey: [
      "manual-task-records",
      taskId,
      page,
      pageSize,
      live ? "live" : "final",
      search,
      sort?.key ?? null,
      sort?.direction ?? null,
    ],
    queryFn: ({ signal }) =>
      getTaskCsv(
        taskId,
        {
          limit: pageSize,
          offset: page * pageSize,
          q: search || undefined,
          sort: sort?.key,
          order: sort?.direction,
        },
        signal,
      ),
    enabled: Boolean(taskId) && !cleared,
    refetchInterval: live ? 5_000 : false,
    placeholderData: keepPreviousData,
  });

  const payload = query.data;
  const total = cleared ? 0 : Number(payload?.total ?? 0);
  const matched = cleared ? 0 : Number(payload?.matched_total ?? total);
  const pageCount = Math.max(1, Math.ceil(matched / pageSize));
  const currentPage = Math.min(page, pageCount - 1);
  const columns = cleared ? [] : (payload?.columns ?? []);
  const rows = cleared
    ? []
    : (payload?.rows ?? []).map((row, index) => ({
        ...row,
        __rowKey: `${currentPage}-${index}`,
      }));
  const hasPayload = Boolean(payload);
  const awaitingFinalSnapshot = !live && query.isFetching && query.isPlaceholderData;

  useEffect(() => {
    if (page > pageCount - 1) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setPage(Math.max(0, pageCount - 1));
    }
  }, [page, pageCount]);

  const cardMode = containerWidth > 0 && containerWidth < MOBILE_CARDS_BREAKPOINT;
  const tableColumns: DataTableColumn<Record<string, unknown>>[] = columns.map(
    (column, index) => ({
      key: column,
      header: column,
      label: column,
      width: 168,
      minWidth: 100,
      maxWidth: 360,
      hideable: index > 0,
      // Card mode exposes sorting in “更多操作” instead of DataTable's inline card toolbar.
      sortable: !cardMode,
      cell: (row) => (
        <span
          className="block max-w-[360px] truncate text-xs text-ink-2"
          title={cellValue(row[column])}
        >
          {cellValue(row[column])}
        </span>
      ),
    }),
  );

  const searchActive = Boolean(search.trim());
  const toolbarStatus = searchActive
    ? `匹配 ${formatNumber(matched)} / 共 ${formatNumber(total)} 条`
    : `共 ${formatNumber(total)} 条`;
  const rangeStart = matched === 0 ? 0 : currentPage * pageSize + 1;
  const rangeEnd = Math.min((currentPage + 1) * pageSize, matched);
  const footerSummary =
    matched === 0
      ? "共 0 条"
      : `第 ${formatNumber(rangeStart)}–${formatNumber(rangeEnd)} 条，共 ${formatNumber(total)} 条${
          searchActive ? `（匹配 ${formatNumber(matched)} 条）` : ""
        }`;
  const showLoadingState = !cleared && query.isPending && !hasPayload;
  const fitUnavailableReason =
    query.isPending && !hasPayload
      ? "正在读取数据，加载完成后可用"
      : columns.length === 0
        ? "当前没有可配置的列"
        : cardMode
          ? "当前为卡片视图，放宽窗口后可自适应列宽"
          : null;

  function applySearch() {
    setSearch(searchDraft.trim());
    setPage(0);
  }

  function clearSearch() {
    setSearchDraft("");
    setSearch("");
    setPage(0);
  }

  function prepareFilterDraft() {
    setDraftSearch(search);
  }

  function handleFilterOpenChange(next: boolean) {
    if (next) prepareFilterDraft();
    setFilterOpen(next);
  }

  function applyFilterDraft() {
    const nextSearch = draftSearch.trim();
    setSearch(nextSearch);
    setSearchDraft(nextSearch);
    setPage(0);
  }

  function clearFilterAll() {
    setDraftSearch("");
    setSearchDraft("");
    setSearch("");
    setPage(0);
  }

  function handleSortChange(next: TableSort) {
    setSort(next);
    setPage(0);
  }

  function changePageSize(next: number) {
    setPageSize(next);
    setPage(0);
  }

  function renderFilterFields(tier: ToolbarTier) {
    return (
      <>
        <div className="flex flex-col gap-1.5 text-xs text-ink-2">
          <span className="font-medium text-ink">关键词</span>
          <SearchInput
            value={draftSearch}
            onChange={(event) => setDraftSearch(event.target.value)}
            onClear={() => setDraftSearch("")}
            placeholder="搜索任意输出列的值"
            aria-label={tier === "compact" ? "搜索通用记录" : "关键词"}
            clearLabel="清空筛选关键词"
            density="sm"
            inputClassName="h-10 lg:h-8"
          />
        </div>
        <p className="text-[11px] leading-4 text-ink-3">
          按运行锁定的全部输出列搜索；服务端暂不支持字段范围或缺失筛选。
        </p>
      </>
    );
  }

  function renderEmptyState() {
    if (cleared) {
      return (
        <p className="px-5 py-8 text-sm text-ink-3">
          采集结果已清理，通用记录已移除；运行摘要与运行记录仍保留。
        </p>
      );
    }
    return (
      <div className="px-5 py-8 text-sm text-ink-3">
        <p>
          {query.isPending || awaitingFinalSnapshot
            ? "正在读取通用记录…"
            : searchActive
              ? "没有匹配的通用记录。"
              : "本次运行还没有通用记录。"}
        </p>
        {searchActive ? (
          <div className="mt-4">
            <Button size="sm" onClick={clearFilterAll}>
              清除搜索与筛选
            </Button>
          </div>
        ) : null}
      </div>
    );
  }

  function renderFooter(sticky: boolean) {
    return (
      <TableFooter
        footerRef={sticky ? setStickyFooterElement : undefined}
        sticky={sticky}
        scrollbar={
          <TableScrollbar targetRef={scrollerRef} label="横向滚动通用记录预览" />
        }
        summary={footerSummary}
        pageSize={{
          value: pageSize,
          options: PAGE_SIZE_OPTIONS,
          onChange: changePageSize,
        }}
        pagination={
          <TablePagination
            page={currentPage + 1}
            totalPages={pageCount}
            onPageChange={(next) => setPage(next - 1)}
            label="通用记录分页"
          />
        }
      />
    );
  }

  function renderList() {
    return (
      <ListTable
        tableKey={`manual-records-${taskId}`}
        caption="通用记录预览"
        columns={tableColumns}
        rows={rows}
        rowKey={(row) => String(row.__rowKey ?? "")}
        manualSorting
        sort={sort}
        onSortChange={handleSortChange}
        defaultSort={null}
        displayOptionsMode="full"
        showViewToggle={false}
        toolbarThresholds={PREVIEW_TOOLBAR_THRESHOLDS}
        fitUnavailableReason={fitUnavailableReason}
        status={toolbarStatus}
        toolbarStart={(tier) => (
          <>
            {tier !== "compact" ? (
              <div className="w-40 min-w-0 sm:w-56 lg:w-64">
                <SearchInput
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
                  onCompositionStart={() => {
                    composingRef.current = true;
                  }}
                  onCompositionEnd={(event) => {
                    composingRef.current = false;
                    setSearchDraft(event.currentTarget.value);
                    setSearch(event.currentTarget.value.trim());
                    setPage(0);
                  }}
                  placeholder="搜索任意输出列的值"
                  aria-label="搜索通用记录"
                  clearLabel="清空通用记录搜索"
                  density="sm"
                  inputClassName="h-10 lg:h-8"
                />
              </div>
            ) : null}
            <TableFilterPanel
              label="筛选"
              open={filterOpen}
              onOpenChange={handleFilterOpenChange}
              onBeforeOpen={prepareFilterDraft}
              activeCount={searchActive ? 1 : 0}
              onApply={applyFilterDraft}
              onClear={clearFilterAll}
              summary={
                searchActive
                  ? `匹配 ${formatNumber(matched)} / 共 ${formatNumber(total)} 条`
                  : `共 ${formatNumber(total)} 条`
              }
            >
              {renderFilterFields(tier)}
            </TableFilterPanel>
          </>
        )}
        subHeader={
          searchActive ? (
            <div className="flex shrink-0 flex-wrap items-center gap-1.5 border-b border-line bg-surface px-4 py-2 text-xs">
              <button
                type="button"
                className="inline-flex min-h-7 max-w-full items-center gap-1 rounded-full border border-line bg-surface-muted px-2 text-[11px] font-medium text-ink-2 hover:text-ink"
                aria-label={`移除筛选：关键词 ${search.trim()}`}
                onClick={clearSearch}
              >
                <span className="max-w-[220px] truncate">关键词：{search.trim()}</span>
                <X size={11} aria-hidden="true" />
              </button>
              <Button
                size="sm"
                variant="ghost"
                className="ml-auto gap-1"
                onClick={clearFilterAll}
              >
                清除搜索与筛选
              </Button>
            </div>
          ) : null
        }
        moreSections={
          cardMode && columns.length ? (
            <div className="flex flex-col gap-2 rounded-control border border-line bg-surface-muted p-3">
              <label
                className="text-xs font-semibold text-ink-3"
                htmlFor={`manual-records-sort-${taskId}`}
              >
                排序
              </label>
              <Select
                id={`manual-records-sort-${taskId}`}
                className="h-10 w-full text-xs lg:h-8"
                aria-label="排序"
                value={sort ? `${sort.key}:${sort.direction}` : ""}
                onChange={(event) => {
                  const value = event.target.value;
                  if (!value) {
                    handleSortChange(null);
                    return;
                  }
                  const [key, direction] = value.split(":");
                  if (!key) return;
                  handleSortChange({
                    key,
                    direction: direction === "desc" ? "desc" : "asc",
                  });
                }}
              >
                <option value="">默认顺序</option>
                {columns.flatMap((column) => [
                  <option key={`${column}:asc`} value={`${column}:asc`}>
                    {column} 升序
                  </option>,
                  <option key={`${column}:desc`} value={`${column}:desc`}>
                    {column} 降序
                  </option>,
                ])}
              </Select>
            </div>
          ) : null
        }
        headerAppearance="preview"
        headerTopClassName="top-0"
        tableClassName="text-xs"
        cellPaddingClassName="px-3 py-2"
        mobileCards
        mobileCardsBreakpoint={MOBILE_CARDS_BREAKPOINT}
        scrollContainerRef={scrollerRef}
        empty={renderEmptyState()}
        footer={hasPayload ? renderFooter(true) : undefined}
      />
    );
  }

  return (
    <section
      ref={cardRef}
      aria-label="通用记录预览"
      className="table-card overflow-clip rounded-panel border border-line bg-surface"
    >
      <header className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 px-4 pt-3 pb-1 sm:px-5">
        <h2 className="text-[17px] leading-6 font-semibold text-ink">通用记录预览</h2>
        <InfoHint content={MANUAL_PREVIEW_HELP} label="通用记录预览说明" />
        <span className="ml-auto min-w-0 truncate text-xs text-ink-3">
          来源运行 {taskId}
          {payload?.source ? ` · 数据源 ${payload.source}` : ""}
        </span>
      </header>
      {cleared ? (
        renderEmptyState()
      ) : showLoadingState ? (
        <p className="px-5 py-8 text-sm text-ink-3">正在读取通用记录…</p>
      ) : (
        <>
          {query.isError ? (
            <div className="px-4 pt-4">
              <ErrorNotice
                compact
                title="读取通用记录失败"
                message={
                  query.error instanceof Error
                    ? query.error.message
                    : "暂时无法读取通用记录。"
                }
                onRetry={() => void query.refetch()}
              />
            </div>
          ) : null}
          {renderList()}
        </>
      )}
    </section>
  );
}
