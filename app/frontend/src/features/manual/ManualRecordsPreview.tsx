import { useEffect, useMemo, useState } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { getTaskCsv, type TaskCsvPage } from "../../lib/api";
import { formatNumber } from "../../lib/format";
import { Button } from "../../components/ui/Button";
import { DataTable, type DataTableColumn } from "../../components/ui/DataTable";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { SearchInput } from "../../components/ui/SearchInput";

const PAGE_SIZE = 20;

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
  const [searchDraft, setSearchDraft] = useState("");
  const [search, setSearch] = useState("");

  useEffect(() => {
    const timer = window.setTimeout(() => {
      setSearch(searchDraft.trim());
      setPage(0);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [searchDraft]);

  const query = useQuery<TaskCsvPage>({
    queryKey: ["manual-task-records", taskId, page, live ? "live" : "final", search],
    queryFn: ({ signal }) =>
      getTaskCsv(
        taskId,
        {
          limit: PAGE_SIZE,
          offset: page * PAGE_SIZE,
          q: search || undefined,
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
  const pageCount = Math.max(1, Math.ceil(matched / PAGE_SIZE));
  const currentPage = Math.min(page, pageCount - 1);
  const columns = useMemo(
    () => (cleared ? [] : (payload?.columns ?? [])),
    [cleared, payload?.columns],
  );
  const rows = useMemo(
    () =>
      cleared
        ? []
        : (payload?.rows ?? []).map((row, index) => ({
            ...row,
            __rowKey: `${currentPage}-${index}`,
          })),
    [cleared, payload?.rows, currentPage],
  );

  const tableColumns = useMemo<DataTableColumn<Record<string, unknown>>[]>(
    () =>
      columns.map((column) => ({
        key: column,
        header: column,
        label: column,
        width: 168,
        minWidth: 100,
        maxWidth: 360,
        cell: (row) => (
          <span
            className="block max-w-[360px] truncate text-xs text-ink-2"
            title={cellValue(row[column])}
          >
            {cellValue(row[column])}
          </span>
        ),
      })),
    [columns],
  );

  return (
    <section
      aria-label="通用记录预览"
      className="rounded-panel border border-line bg-surface"
    >
      <header className="border-b border-line px-4 py-3.5 sm:px-5">
        <h2 className="text-[17px] leading-6 font-semibold text-ink">通用记录预览</h2>
        <p className="mt-0.5 text-xs leading-5 text-ink-3">
          按运行锁定的输出列显示通用记录；支持关键词搜索与分页。系统列（页序号／行序号）只在检查与问题定位中使用，不进入导出列。
        </p>
      </header>
      {cleared ? (
        <p className="px-5 py-8 text-sm text-ink-3">
          采集结果已清理，通用记录已移除；运行摘要与运行记录仍保留。
        </p>
      ) : (
        <>
          <div className="flex flex-col gap-2 border-b border-line px-4 py-3 sm:flex-row sm:items-center">
            <div className="w-full min-w-0 sm:max-w-md">
              <SearchInput
                density="sm"
                value={searchDraft}
                onChange={(event) => setSearchDraft(event.target.value)}
                onClear={() => {
                  setSearchDraft("");
                  setSearch("");
                  setPage(0);
                }}
                onBlur={() => {
                  setSearch(searchDraft.trim());
                  setPage(0);
                }}
                onKeyDown={(event) => {
                  if (event.key === "Enter") {
                    event.preventDefault();
                    setSearch(searchDraft.trim());
                    setPage(0);
                  }
                }}
                placeholder="搜索任意输出列的值"
                aria-label="搜索通用记录"
                clearLabel="清空通用记录搜索"
              />
            </div>
            <span className="text-xs text-ink-3 sm:ml-auto tabular">
              {search
                ? `匹配 ${formatNumber(matched)} / 共 ${formatNumber(total)} 条`
                : `共 ${formatNumber(total)} 条`}
            </span>
          </div>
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
          {rows.length > 0 ? (
            <>
              <div className="min-h-0 overflow-hidden">
                <DataTable
                  caption="通用记录预览"
                  columns={tableColumns}
                  rows={rows}
                  rowKey={(row) => String(row.__rowKey)}
                  resizeKey={`manual-records-${taskId}`}
                  headerAppearance="preview"
                  headerTopClassName="top-0"
                  tableClassName="text-xs"
                  cellPaddingClassName="px-3 py-2"
                  mobileCards
                  mobileCardsBreakpoint={560}
                />
              </div>
              <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-4 py-3 sm:px-5">
                <p className="text-xs text-ink-3">
                  共 {formatNumber(total)} 条
                  {search ? `；匹配 ${formatNumber(matched)} 条` : ""}；数据源{" "}
                  {payload?.source || "manual_records"}。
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
                  <span className="text-xs text-ink-3 tabular">
                    {currentPage + 1} / {pageCount}
                  </span>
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
          ) : (
            <p className="px-5 py-8 text-sm text-ink-3">
              {query.isPending
                ? "正在读取通用记录…"
                : search
                  ? "没有匹配的通用记录。"
                  : "本次运行还没有通用记录。"}
            </p>
          )}
        </>
      )}
    </section>
  );
}
