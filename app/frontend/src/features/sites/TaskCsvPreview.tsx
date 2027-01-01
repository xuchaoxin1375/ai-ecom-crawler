import { useEffect, useRef, useState, type ReactNode } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { Copy, Maximize2, RefreshCw, SlidersHorizontal, X } from "lucide-react";
import {
  getTaskCsv,
  getTaskUrlStatus,
  type TaskCsvField,
  type TaskCsvSort,
  type TaskItem,
} from "../../lib/api";
import { formatNumber } from "../../lib/format";
import { useManualRefresh } from "../../lib/liveRefresh";
import { cn } from "../../lib/cn";
import { copyText } from "../../lib/clipboard";
import { Button } from "../../components/ui/Button";
import type { DataTableColumn } from "../../components/ui/DataTable";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { FullscreenTableDialog } from "../../components/ui/FullscreenTableDialog";
import { InfoHint } from "../../components/ui/InfoHint";
import { Select } from "../../components/ui/Input";
import { ListTable } from "../../components/ui/ListTable";
import { RowActionsMenu } from "../../components/ui/DropdownMenu";
import { rowActionsColumn } from "../../components/ui/rowActions";
import { SearchInput } from "../../components/ui/SearchInput";
import { TableFilterPanel } from "../../components/ui/TableFilterPanel";
import { TableFooter } from "../../components/ui/TableFooter";
import { TablePagination } from "../../components/ui/TablePagination";
import { TableScrollbar } from "../../components/ui/TableScrollbar";
import type { ToolbarMoreSheetItem } from "../../components/ui/ToolbarMoreSheet";
import type { ToolbarTier } from "../../components/ui/toolbarTier";
import type { TableSort } from "../../components/ui/tablePreferences";
import { useStickyFooterHeight } from "../../components/ui/useStickyFooterHeight";
import { DescriptionModeToggle } from "./DescriptionModeToggle";
import { ProductThumb } from "./ProductThumb";
import { AttributePreviewDialog } from "./AttributePreviewDialog";
import { ProductPreviewDialog } from "./ProductPreviewDialog";
import {
  PagePreviewLink,
  ImagePreviewButton,
  TaskPagePreviewButton,
} from "../preview/PagePreviewProvider";
import { PreviewSettingsButton } from "./PreviewSettingsButton";
import { UrlStatusStrip } from "./UrlStatusStrip";
import { useDescriptionMode } from "./descriptionMode";
import { copyRowAsCsv, isCompleteHttpUrl } from "./csvSearch";
import { htmlToText, previewImage } from "./site";
import { usePreviewDisplaySettings } from "../../lib/previewSettings";

const PAGE_SIZE = 20;
const PAGE_SIZE_OPTIONS = [20, 50, 100] as const;
const PREVIEW_TOOLBAR_THRESHOLDS = { medium: 640, wide: 900 } as const;
const CSV_PREVIEW_HELP =
  "按导出的 9 列结构显示；商品图和图片链接分列，每个字段独立成列。运行中读取 products.jsonl，结束后读取 products.csv。描述去标签显示，可切换单行或换行，点击描述查看全文；支持关键词搜索、缺失筛选和表头排序，粘贴完整 URL 可核查采集状态；拖动表头右缘可调整列宽；点击“显示选项”可隐藏、排序或调整列宽。";

const COLUMN_LABELS: Record<string, string> = {
  __image: "商品图",
  name: "商品名",
  price_amount: "价格",
  price_currency: "币种",
  primary_image_url: "图片链接",
  description_html: "描述",
  category: "分类",
  brand: "品牌",
  attributes: "属性",
  source_url: "商品页链接",
};

const COLUMN_WIDTHS: Record<string, { width: number; minWidth: number }> = {
  __image: { width: 64, minWidth: 42 },
  name: { width: 200, minWidth: 150 },
  price_amount: { width: 100, minWidth: 80 },
  price_currency: { width: 80, minWidth: 70 },
  primary_image_url: { width: 260, minWidth: 170 },
  description_html: { width: 320, minWidth: 220 },
  category: { width: 160, minWidth: 120 },
  brand: { width: 140, minWidth: 110 },
  attributes: { width: 180, minWidth: 130 },
  source_url: { width: 260, minWidth: 180 },
};

const CSV_SORT_KEYS = new Set([
  "source_url",
  "name",
  "price_amount",
  "brand",
  "category",
]);

const SEARCH_FIELDS: Array<{ value: TaskCsvField; label: string }> = [
  { value: "all", label: "全部字段" },
  { value: "source_url", label: "URL" },
  { value: "name", label: "商品名" },
  { value: "brand", label: "品牌" },
  { value: "category", label: "分类" },
  { value: "description_html", label: "描述" },
  { value: "attributes", label: "属性" },
];

const MISSING_OPTIONS = [
  { key: "image", label: "缺图片", facet: "missing_image" },
  { key: "price", label: "缺价格", facet: "missing_price" },
  { key: "description", label: "缺描述", facet: "missing_description" },
] as const;

function displayValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  return String(value);
}

function httpUrl(value: unknown): string {
  const text = String(value || "");
  return /^https?:\/\//.test(text) ? text : "";
}

/**
 * Adapt a CSV row to the item shape consumed by ProductPreviewDialog. The
 * dialog is shared with the workbench and product cards, so a CSV row does not
 * need a second image-preview implementation.
 */
function csvRowItem(row: Record<string, unknown>, index: number): TaskItem {
  const sourceUrl = String(row.source_url || "");
  return {
    item_id: `csv-${index}-${sourceUrl || String(row.name || "")}`,
    item_type: "product",
    url: sourceUrl,
    state: "DONE",
    occurred_at: "",
    attempts: 0,
    failure_class: null,
    result: {
      product_preview: {
        name: String(row.name || ""),
        primary_image_url: httpUrl(row.primary_image_url),
        price_amount: row.price_amount ?? "",
        price_currency: String(row.price_currency || ""),
        description_html: String(row.description_html || ""),
        brand: String(row.brand || ""),
        category: String(row.category || ""),
        attributes: String(row.attributes || ""),
      },
    },
  };
}

function CopyRowMenu({
  row,
  columns,
  productName,
  onCopy,
}: {
  row: Record<string, unknown>;
  columns: string[];
  productName: string;
  onCopy: (value: string, label: string) => void;
}) {
  const sourceUrl = String(row.source_url || "").trim();
  const name = String(row.name || "").trim();
  return (
    <RowActionsMenu
      label={`复制：${productName}`}
      groups={[
        [
          {
            key: "source-url",
            label: "复制商品页链接",
            icon: <Copy size={13} aria-hidden="true" />,
            disabled: !sourceUrl,
            onSelect: () => onCopy(sourceUrl, "商品页链接"),
          },
          {
            key: "name",
            label: "复制商品名",
            icon: <Copy size={13} aria-hidden="true" />,
            disabled: !name,
            onSelect: () => onCopy(name, "商品名"),
          },
          {
            key: "row",
            label: "复制整行 CSV",
            icon: <Copy size={13} aria-hidden="true" />,
            disabled: !columns.length,
            onSelect: () => onCopy(copyRowAsCsv(row, columns), "整行 CSV"),
          },
        ],
      ]}
      trigger={
        <button
          type="button"
          className="flex h-7 w-7 items-center justify-center rounded-control text-ink-3 transition-colors hover:bg-surface-muted hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40"
          aria-label={`复制：${productName}`}
          title="复制"
        >
          <Copy size={13} aria-hidden="true" />
        </button>
      }
    />
  );
}

interface TaskCsvPreviewProps {
  taskId: string;
  live: boolean;
  cleared?: boolean;
}

export function TaskCsvPreview({
  taskId,
  live,
  cleared: clearedProp,
}: TaskCsvPreviewProps) {
  const [page, setPage] = useState(0);
  const [pageSize, setPageSize] = useState(PAGE_SIZE);
  const [searchDraft, setSearchDraft] = useState("");
  const [appliedQuery, setAppliedQuery] = useState("");
  const [field, setField] = useState<TaskCsvField>("all");
  const [missing, setMissing] = useState<string[]>([]);
  const [sort, setSort] = useState<TableSort>(null);
  const [filterOpen, setFilterOpen] = useState(false);
  const [draftQuery, setDraftQuery] = useState("");
  const [draftField, setDraftField] = useState<TaskCsvField>("all");
  const [draftMissing, setDraftMissing] = useState<string[]>([]);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [previewItem, setPreviewItem] = useState<TaskItem | null>(null);
  const [previewTab, setPreviewTab] = useState<"image" | "description">("image");
  const [previewOpen, setPreviewOpen] = useState(false);
  const [fullscreenOpen, setFullscreenOpen] = useState(false);
  const [copiedUrl, setCopiedUrl] = useState("");
  const [copyNotice, setCopyNotice] = useState("");
  const [attributePreview, setAttributePreview] = useState<{
    attributes: string;
    name: string;
    sourceUrl: string;
  } | null>(null);
  const attributeTriggerRef = useRef<HTMLButtonElement | null>(null);
  const copyResetRef = useRef<number | null>(null);
  const copyNoticeResetRef = useRef<number | null>(null);
  const searchWrapRef = useRef<HTMLDivElement | null>(null);
  const scrollerRef = useRef<HTMLDivElement | null>(null);
  const composingRef = useRef(false);
  const [setStickyFooterElement] = useStickyFooterHeight();
  const [descriptionMode, setDescriptionMode] = useDescriptionMode();
  const {
    thumbnailsEnabled,
    sourceLinkMode,
    ready: previewSettingsReady,
  } = usePreviewDisplaySettings();
  const showImageLink = previewSettingsReady && !thumbnailsEnabled;
  const { refreshing, runRefresh } = useManualRefresh();

  const cleared = Boolean(clearedProp);
  const missingValue = [...missing].sort().join(",");
  const sortColumnKey = sort?.key ?? null;
  const sortParam: TaskCsvSort =
    sortColumnKey && sortColumnKey !== "source_url" && CSV_SORT_KEYS.has(sortColumnKey)
      ? (sortColumnKey as TaskCsvSort)
      : "source";
  const order = sort?.direction ?? "asc";
  const searchActive = Boolean(appliedQuery.trim()) || missing.length > 0;
  const filtersActive =
    Boolean(appliedQuery.trim()) || field !== "all" || missing.length > 0;
  const appliedCount =
    (appliedQuery.trim() ? 1 : 0) + (field !== "all" ? 1 : 0) + missing.length;
  const fieldLabel =
    SEARCH_FIELDS.find((option) => option.value === field)?.label ?? "全部字段";

  function applySearchValue(value: string) {
    setAppliedQuery(value.trim());
    setPage(0);
  }

  function applySearch() {
    applySearchValue(searchDraft);
  }

  function clearSearch() {
    setSearchDraft("");
    setAppliedQuery("");
    setPage(0);
  }

  function prepareFilterDraft() {
    setDraftQuery(appliedQuery);
    setDraftField(field);
    setDraftMissing([...missing]);
  }

  function handleFilterOpenChange(next: boolean) {
    if (next) prepareFilterDraft();
    setFilterOpen(next);
  }

  function applyFilterDraft() {
    const nextQuery = draftQuery.trim();
    setAppliedQuery(nextQuery);
    setSearchDraft(nextQuery);
    setField(draftField);
    setMissing([...draftMissing]);
    setPage(0);
  }

  function clearFilterAll() {
    setDraftQuery("");
    setDraftField("all");
    setDraftMissing([]);
    setSearchDraft("");
    setAppliedQuery("");
    setField("all");
    setMissing([]);
    setPage(0);
  }

  function clearKeywordFilter() {
    setSearchDraft("");
    setAppliedQuery("");
    setDraftQuery("");
    setPage(0);
  }

  function clearFieldFilter() {
    setField("all");
    setDraftField("all");
    setPage(0);
  }

  function removeMissingFilter(key: string) {
    setMissing((current) => current.filter((item) => item !== key));
    setDraftMissing((current) => current.filter((item) => item !== key));
    setPage(0);
  }

  function toggleDraftMissing(key: string) {
    setDraftMissing((current) =>
      current.includes(key)
        ? current.filter((item) => item !== key)
        : [...current, key],
    );
  }

  function handleSortChange(next: TableSort) {
    setSort(next);
    setPage(0);
  }

  function changePageSize(next: number) {
    setPageSize(next);
    setPage(0);
  }

  function showCsvRow(url: string) {
    setSearchDraft(url);
    setAppliedQuery(url);
    setField("source_url");
    setMissing([]);
    setDraftQuery(url);
    setDraftField("source_url");
    setDraftMissing([]);
    setPage(0);
  }

  function openPreview(item: TaskItem, tab: "image" | "description") {
    setPreviewItem(item);
    setPreviewTab(tab);
    setPreviewOpen(true);
  }

  function openAttributes(row: Record<string, unknown>, trigger: HTMLButtonElement) {
    attributeTriggerRef.current = trigger;
    setAttributePreview({
      attributes: String(row.attributes || ""),
      name: String(row.name || "商品"),
      sourceUrl: String(row.source_url || ""),
    });
  }

  function pushCopyNotice(text: string) {
    setCopyNotice(text);
    if (copyNoticeResetRef.current) {
      window.clearTimeout(copyNoticeResetRef.current);
    }
    copyNoticeResetRef.current = window.setTimeout(() => setCopyNotice(""), 1800);
  }

  async function copyValue(value: string, label: string): Promise<boolean> {
    if (!value) return false;
    try {
      await copyText(value);
      pushCopyNotice(`已复制${label}`);
      return true;
    } catch {
      pushCopyNotice("复制失败，请手动选择文本");
      return false;
    }
  }

  async function copyImageUrl(url: string) {
    if (!(await copyValue(url, "图片链接"))) return;
    setCopiedUrl(url);
    if (copyResetRef.current) window.clearTimeout(copyResetRef.current);
    copyResetRef.current = window.setTimeout(() => setCopiedUrl(""), 1600);
  }

  useEffect(() => {
    if (composingRef.current) return;
    const timer = window.setTimeout(() => {
      const next = searchDraft.trim();
      setAppliedQuery((current) => (current === next ? current : next));
      setPage(0);
    }, 300);
    return () => window.clearTimeout(timer);
  }, [searchDraft]);

  useEffect(() => {
    function handleShortcut(event: KeyboardEvent) {
      if (
        event.defaultPrevented ||
        event.key !== "/" ||
        event.metaKey ||
        event.ctrlKey ||
        event.altKey
      ) {
        return;
      }
      const target = event.target as HTMLElement | null;
      if (target?.closest("input, textarea, select, [contenteditable='true']")) {
        return;
      }
      const searchRoot = searchWrapRef.current;
      const openDialog = document.querySelector('[role="dialog"][data-state="open"]');
      if (openDialog && (!searchRoot || !openDialog.contains(searchRoot))) {
        return;
      }
      event.preventDefault();
      if (searchRoot) {
        searchRoot.querySelector("input")?.focus();
        return;
      }
      if (!cleared) {
        prepareFilterDraft();
        setFilterOpen(true);
      }
    }
    window.addEventListener("keydown", handleShortcut);
    return () => window.removeEventListener("keydown", handleShortcut);
    // eslint-disable-next-line react-hooks/exhaustive-deps -- Shortcut reads the latest applied filters when the inline search is collapsed.
  }, [cleared, field, appliedQuery, missing, filterOpen]);

  useEffect(() => {
    return () => {
      if (copyResetRef.current) window.clearTimeout(copyResetRef.current);
      if (copyNoticeResetRef.current) {
        window.clearTimeout(copyNoticeResetRef.current);
      }
    };
  }, []);

  // The live and final snapshots come from different files. Use separate query
  // keys so a task turning terminal triggers one final read instead of keeping
  // the last live snapshot until a manual refresh.
  const query = useQuery({
    queryKey: [
      "task-csv",
      taskId,
      page,
      pageSize,
      live ? "live" : "final",
      appliedQuery,
      field,
      missingValue,
      sortParam,
      order,
    ],
    queryFn: ({ signal }) =>
      getTaskCsv(
        taskId,
        {
          limit: pageSize,
          offset: page * pageSize,
          q: appliedQuery,
          field,
          missing: missingValue ? missingValue.split(",") : [],
          sort: sortParam,
          order,
        },
        signal,
      ),
    enabled: Boolean(taskId) && !cleared,
    refetchInterval: live ? 5_000 : false,
    placeholderData: keepPreviousData,
  });

  const lookupUrl =
    !cleared && isCompleteHttpUrl(appliedQuery) ? appliedQuery.trim() : null;
  const urlStatusQuery = useQuery({
    queryKey: ["task-url-status", taskId, lookupUrl, live ? "live" : "final"],
    queryFn: ({ signal }) => getTaskUrlStatus(taskId, lookupUrl ?? "", signal),
    enabled: Boolean(taskId) && Boolean(lookupUrl),
    refetchInterval: live ? 5_000 : false,
    retry: false,
  });

  const payload = query.data;
  const total = cleared ? 0 : (payload?.total ?? 0);
  const matchedTotal = cleared ? 0 : (payload?.matched_total ?? total);
  const pageCount = Math.max(1, Math.ceil(matchedTotal / pageSize));
  const currentPage = Math.min(page, pageCount - 1);

  useEffect(() => {
    if (page > pageCount - 1) {
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setPage(Math.max(0, pageCount - 1));
    }
  }, [page, pageCount]);

  const rows: Record<string, unknown>[] = cleared
    ? []
    : (payload?.rows ?? []).map((row, index) => ({
        ...row,
        __csvKey: `${currentPage}-${index}-${String(row.source_url || "")}`,
      }));
  const columns = cleared ? [] : (payload?.columns ?? []);
  const previewItems = rows.map((row, index) => csvRowItem(row, index));
  const previewGallery = previewItems.filter((item) => Boolean(previewImage(item)));
  const facets = payload?.facets ?? {
    missing_image: 0,
    missing_price: 0,
    missing_description: 0,
  };
  const awaitingFinalSnapshot = !live && query.isFetching && query.isPlaceholderData;
  const hasPayload = Boolean(payload);
  const showLoadingState = !cleared && query.isPending && !hasPayload;
  const rangeStart = matchedTotal === 0 ? 0 : currentPage * pageSize + 1;
  const rangeEnd = Math.min((currentPage + 1) * pageSize, matchedTotal);
  const toolbarStatus = searchActive
    ? `匹配 ${formatNumber(matchedTotal)} / 共 ${formatNumber(total)} 行`
    : `共 ${formatNumber(total)} 行`;
  const footerSummary =
    matchedTotal === 0
      ? "共 0 行"
      : `第 ${formatNumber(rangeStart)}–${formatNumber(rangeEnd)} 行，共 ${formatNumber(total)} 行${
          searchActive ? `（匹配 ${formatNumber(matchedTotal)} 行）` : ""
        }`;
  const fitUnavailableReason = query.isPending
    ? "正在读取数据，加载完成后可用"
    : rows.length === 0
      ? "当前页没有可测量行，读取数据后可用"
      : null;

  function renderCell(
    column: string,
    row: Record<string, unknown>,
    rowIndex: number,
  ): ReactNode {
    const productName = String(row.name || "商品");
    if (column === "__image") {
      const url = httpUrl(row.primary_image_url);
      if (!url) return <span className="text-ink-3">—</span>;
      return (
        <ImagePreviewButton
          imageUrl={url}
          className="group relative block h-8 w-8 overflow-hidden rounded-control border border-line bg-surface-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/50"
          title={`查看大图：${productName}`}
          aria-label={`查看大图：${productName}`}
          onOpenInternal={() => {
            const preview = previewItems[rowIndex];
            if (preview) openPreview(preview, "image");
          }}
        >
          <ProductThumb
            src={url}
            alt={productName}
            taskId={taskId}
            className="h-full w-full transition-transform duration-150 group-hover:scale-105"
          />
        </ImagePreviewButton>
      );
    }

    if (column === "primary_image_url") {
      const url = httpUrl(row[column]);
      if (!url) return <span className="text-ink-3">—</span>;
      return (
        <div className="flex min-w-0 flex-col gap-1">
          <a
            className="block max-w-full truncate font-mono text-[10px] leading-4 text-accent hover:underline"
            href={url}
            target="_blank"
            rel="noreferrer"
            title={url}
          >
            {url}
          </a>
          <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
            <button
              type="button"
              className="inline-flex items-center gap-0.5 rounded-control px-1 py-0.5 text-[10px] font-medium text-accent hover:bg-accent-soft focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40"
              title="复制图片链接"
              aria-label={`复制图片链接：${productName}`}
              onClick={() => void copyImageUrl(url)}
            >
              <Copy size={10} aria-hidden="true" />
              {copiedUrl === url ? "已复制" : "复制"}
            </button>
            {showImageLink ? (
              <ImagePreviewButton
                imageUrl={url}
                className="inline-flex items-center text-[10px] font-medium leading-4 text-accent hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40"
                title={`查看大图：${productName}`}
                aria-label={`预览图片：${productName}`}
                onOpenInternal={() => {
                  const preview = previewItems[rowIndex];
                  if (preview) openPreview(preview, "image");
                }}
              >
                图片
              </ImagePreviewButton>
            ) : null}
          </div>
        </div>
      );
    }

    if (column === "source_url") {
      const url = httpUrl(row[column]);
      if (!url) return displayValue(row[column]);
      return (
        <div className="flex min-w-0 items-center gap-1">
          <PagePreviewLink
            href={url}
            taskId={taskId}
            className="block min-w-0 break-all text-[10px] leading-4 text-accent hover:underline"
            title={url}
            plain={sourceLinkMode === "tab"}
          >
            {url}
          </PagePreviewLink>
          {sourceLinkMode === "tab" && taskId && (
            <TaskPagePreviewButton url={url} taskId={taskId} />
          )}
        </div>
      );
    }

    if (column === "description_html") {
      const descriptionText = htmlToText(row[column]);
      if (!descriptionText) return "—";
      return (
        <button
          type="button"
          className={cn(
            "block w-full text-left hover:text-accent",
            descriptionMode === "wrap"
              ? "whitespace-pre-wrap break-words"
              : "truncate hover:underline",
          )}
          title="点击在窗口中查看完整描述"
          aria-label={`查看完整描述：${productName}`}
          onClick={() => {
            const preview = previewItems[rowIndex];
            if (preview) openPreview(preview, "description");
          }}
        >
          {descriptionText}
        </button>
      );
    }

    if (column === "attributes" && String(row[column] || "").trim()) {
      return (
        <button
          type="button"
          className="block w-full truncate text-left hover:text-accent hover:underline"
          title="点击查看属性结构与 JSON"
          aria-label={`查看属性：${productName}`}
          onClick={(event) => openAttributes(row, event.currentTarget)}
        >
          {String(row[column])}
        </button>
      );
    }

    return displayValue(row[column]);
  }

  function buildColumns(): DataTableColumn<Record<string, unknown>>[] {
    const displayColumns = columns.includes("primary_image_url")
      ? columns.flatMap((column) =>
          column === "primary_image_url" ? ["__image", column] : [column],
        )
      : columns;
    const tableColumns: DataTableColumn<Record<string, unknown>>[] = displayColumns.map(
      (column) => {
        const label = COLUMN_LABELS[column] || column;
        const size = COLUMN_WIDTHS[column] ?? { width: 160, minWidth: 100 };
        return {
          key: column,
          header: label,
          label,
          width: size.width,
          minWidth: size.minWidth,
          hideable: true,
          cellClassName: column === "__image" ? "px-1" : undefined,
          align: column === "price_amount" ? "right" : undefined,
          sortable: CSV_SORT_KEYS.has(column),
          cell: (row) => renderCell(column, row, rows.indexOf(row)),
        };
      },
    );
    tableColumns.push(
      rowActionsColumn<Record<string, unknown>>({
        cell: (row) => (
          <div className="flex items-center justify-end">
            <CopyRowMenu
              row={row}
              columns={columns}
              productName={String(row.name || "商品")}
              onCopy={(value, label) => void copyValue(value, label)}
            />
          </div>
        ),
      }),
    );
    return tableColumns;
  }

  function renderUrlStatus() {
    if (!lookupUrl) return null;
    return (
      <UrlStatusStrip
        data={urlStatusQuery.data}
        loading={urlStatusQuery.isPending}
        error={
          urlStatusQuery.isError
            ? urlStatusQuery.error instanceof Error
              ? urlStatusQuery.error.message
              : "暂时无法核查该 URL。"
            : null
        }
        onRetry={() => void urlStatusQuery.refetch()}
        onShowCsvRow={showCsvRow}
      />
    );
  }

  function renderFilterFields(tier: ToolbarTier) {
    return (
      <>
        <div className="flex flex-col gap-1.5 text-xs text-ink-2">
          <span className="font-medium text-ink">关键词</span>
          <SearchInput
            value={draftQuery}
            onChange={(event) => setDraftQuery(event.target.value)}
            onClear={() => setDraftQuery("")}
            placeholder="搜索 URL、商品名、品牌、分类；粘贴完整 URL 可核查采集状态"
            aria-label={tier === "compact" ? "搜索 CSV 商品" : "关键词"}
            clearLabel="清空筛选关键词"
            density="sm"
            inputClassName="h-10 lg:h-8"
          />
        </div>
        <div className="flex flex-col gap-1.5 text-xs text-ink-2">
          <span className="font-medium text-ink">搜索范围</span>
          <Select
            aria-label="搜索范围"
            className="h-10 w-full text-xs lg:h-8"
            value={draftField}
            onChange={(event) => setDraftField(event.target.value as TaskCsvField)}
          >
            {SEARCH_FIELDS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </Select>
        </div>
        <fieldset className="flex flex-col gap-1.5">
          <legend className="text-xs font-medium text-ink">缺失条件</legend>
          <p className="text-[11px] leading-4 text-ink-3">
            命中任一缺失条件；计数基于当前任务全部数据行。
          </p>
          <div className="flex flex-wrap gap-1.5">
            {MISSING_OPTIONS.map((option) => {
              const checked = draftMissing.includes(option.key);
              const count = facets[option.facet] ?? 0;
              return (
                <label
                  key={option.key}
                  className={cn(
                    "inline-flex min-h-10 cursor-pointer items-center gap-1.5 rounded-control border px-2.5 text-xs font-medium lg:min-h-8",
                    checked
                      ? "border-accent/30 bg-accent-soft text-accent"
                      : "border-line bg-surface text-ink-2 hover:bg-surface-muted",
                  )}
                >
                  <input
                    type="checkbox"
                    className="h-4 w-4 accent-accent"
                    checked={checked}
                    onChange={() => toggleDraftMissing(option.key)}
                  />
                  {option.label}
                  <span className="tabular text-ink-3">({formatNumber(count)})</span>
                </label>
              );
            })}
          </div>
        </fieldset>
      </>
    );
  }

  function renderFilterChips() {
    if (!filtersActive) return null;
    return (
      <div className="flex shrink-0 flex-wrap items-center gap-1.5 border-b border-line bg-surface px-4 py-2 text-xs">
        {appliedQuery.trim() ? (
          <button
            type="button"
            className="inline-flex min-h-7 max-w-full items-center gap-1 rounded-full border border-line bg-surface-muted px-2 text-[11px] font-medium text-ink-2 hover:text-ink"
            aria-label={`移除筛选：关键词 ${appliedQuery.trim()}`}
            onClick={clearKeywordFilter}
          >
            <span className="max-w-[220px] truncate">
              关键词：{appliedQuery.trim()}
            </span>
            <X size={11} aria-hidden="true" />
          </button>
        ) : null}
        {field !== "all" ? (
          <button
            type="button"
            className="inline-flex min-h-7 items-center gap-1 rounded-full border border-line bg-surface-muted px-2 text-[11px] font-medium text-ink-2 hover:text-ink"
            aria-label={`移除筛选：范围 ${fieldLabel}`}
            onClick={clearFieldFilter}
          >
            范围：{fieldLabel}
            <X size={11} aria-hidden="true" />
          </button>
        ) : null}
        {MISSING_OPTIONS.filter((option) => missing.includes(option.key)).map(
          (option) => (
            <button
              key={option.key}
              type="button"
              className="inline-flex min-h-7 items-center gap-1 rounded-full border border-line bg-surface-muted px-2 text-[11px] font-medium text-ink-2 hover:text-ink"
              aria-label={`移除筛选：${option.label}`}
              onClick={() => removeMissingFilter(option.key)}
            >
              {option.label}
              <X size={11} aria-hidden="true" />
            </button>
          ),
        )}
        <Button
          size="sm"
          variant="ghost"
          className="ml-auto gap-1"
          onClick={clearFilterAll}
        >
          清除搜索与筛选
        </Button>
      </div>
    );
  }

  function renderFooter(sticky: boolean) {
    return (
      <TableFooter
        footerRef={sticky ? setStickyFooterElement : undefined}
        sticky={sticky}
        scrollbar={<TableScrollbar targetRef={scrollerRef} label="横向滚动 CSV 预览" />}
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
            label="CSV 预览分页"
          />
        }
      />
    );
  }

  function renderEmptyState() {
    if (cleared) {
      return (
        <p className="px-5 py-8 text-sm text-ink-3">
          采集结果已清理，CSV 和明细文件已移除；运行摘要仍保留。
        </p>
      );
    }
    return (
      <div className="px-5 py-8 text-sm text-ink-3">
        <p>
          {query.isPending || awaitingFinalSnapshot
            ? live
              ? "正在读取 CSV…"
              : "运行已结束，正在更新结果…"
            : filtersActive
              ? "没有匹配的商品行。"
              : live
                ? "还没有可预览的 CSV 行；运行中会自动刷新。"
                : "本次运行没有 CSV 数据。"}
        </p>
        {filtersActive ? (
          <div className="mt-4">
            <Button size="sm" onClick={clearFilterAll}>
              清除搜索与筛选
            </Button>
          </div>
        ) : null}
      </div>
    );
  }

  function renderPreviewList(inFullscreen: boolean) {
    return (
      <ListTable
        tableKey="task-csv-preview"
        caption="运行 CSV 预览"
        columns={buildColumns()}
        rows={rows}
        rowKey={(row) => String(row.__csvKey ?? String(row.source_url || ""))}
        manualSorting
        sort={sort}
        onSortChange={handleSortChange}
        defaultSort={null}
        displayOptionsMode="full"
        showViewToggle={false}
        toolbarThresholds={PREVIEW_TOOLBAR_THRESHOLDS}
        fitUnavailableReason={fitUnavailableReason}
        status={toolbarStatus}
        className={inFullscreen ? "flex h-full min-h-0 flex-col" : undefined}
        toolbarStart={(tier) => (
          <>
            {tier !== "compact" ? (
              <div ref={searchWrapRef} className="w-40 min-w-0 sm:w-56 lg:w-64">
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
                    applySearchValue(event.currentTarget.value);
                  }}
                  placeholder="搜索 URL、商品名、品牌、分类"
                  aria-label="搜索 CSV 商品"
                  aria-keyshortcuts="/"
                  title="按 / 聚焦搜索"
                  clearLabel="清空 CSV 搜索"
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
              activeCount={appliedCount}
              onApply={applyFilterDraft}
              onClear={clearFilterAll}
              summary={
                searchActive
                  ? `匹配 ${formatNumber(matchedTotal)} / 共 ${formatNumber(total)} 行`
                  : `共 ${formatNumber(total)} 行`
              }
            >
              {renderFilterFields(tier)}
            </TableFilterPanel>
          </>
        )}
        toolbarEnd={(tier) => (
          <>
            <Button
              size="sm"
              variant="secondary"
              className="gap-1.5"
              onClick={() => void runRefresh(() => query.refetch())}
              disabled={refreshing || cleared}
              aria-label={tier === "compact" ? "刷新" : undefined}
              title={cleared ? "结果已清理，无法重新读取 CSV" : "重新读取 CSV 数据"}
            >
              <RefreshCw
                className={refreshing ? "animate-spin" : undefined}
                size={13}
                aria-hidden="true"
              />
              {tier === "compact" ? null : "刷新"}
            </Button>
            {!inFullscreen && tier === "wide" ? (
              <Button
                size="sm"
                variant="ghost"
                onClick={() => setFullscreenOpen(true)}
                disabled={!rows.length}
                aria-label="全屏查看 CSV 表格预览"
                title="全屏查看 CSV 表格预览"
              >
                <Maximize2 size={13} aria-hidden="true" />
                全屏
              </Button>
            ) : null}
          </>
        )}
        moreActions={(tier) => {
          const items: ToolbarMoreSheetItem[] = [];
          if (!inFullscreen && tier !== "wide") {
            items.push({
              id: "fullscreen",
              label: "全屏",
              ariaLabel: "全屏查看 CSV 表格预览",
              icon: <Maximize2 size={15} aria-hidden="true" />,
              description: "全屏查看 CSV 表格预览",
              disabled: !rows.length,
              disabledReason: "当前没有可全屏查看的行",
              onSelect: () => setFullscreenOpen(true),
            });
          }
          items.push({
            id: "preview-settings",
            label: "预览设置",
            icon: <SlidersHorizontal size={15} aria-hidden="true" />,
            description: "图片代理、缩略图与实时加载",
            onSelect: () => setSettingsOpen(true),
          });
          return items;
        }}
        moreSections={
          <div className="flex flex-col gap-2 rounded-control border border-line bg-surface-muted p-3">
            <span className="text-xs font-semibold text-ink-3">描述显示</span>
            <DescriptionModeToggle
              value={descriptionMode}
              onChange={setDescriptionMode}
              className="flex w-full [&>button]:flex-1"
            />
          </div>
        }
        subHeader={
          <>
            {renderFilterChips()}
            {lookupUrl ? <div className="shrink-0">{renderUrlStatus()}</div> : null}
          </>
        }
        empty={renderEmptyState()}
        headerAppearance="preview"
        headerTopClassName="top-0"
        tableClassName="text-xs"
        cellPaddingClassName="px-3 py-2"
        scrollerClassName={
          inFullscreen ? "h-full min-h-0 flex-1 overflow-auto" : undefined
        }
        scrollContainerRef={scrollerRef}
        footer={inFullscreen ? undefined : hasPayload ? renderFooter(true) : undefined}
      />
    );
  }

  const previewMeta = `共 ${formatNumber(total)} 行${
    searchActive ? `；匹配 ${formatNumber(matchedTotal)} 行` : ""
  }；数据源 ${payload?.source || "—"}`;

  return (
    <section className="table-card overflow-clip rounded-panel border border-line bg-surface">
      <header className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 px-4 pt-3 pb-1 sm:px-5">
        <h2 className="text-[17px] leading-6 font-semibold text-ink">CSV 表格预览</h2>
        <InfoHint content={CSV_PREVIEW_HELP} label="CSV 表格预览说明" />
        <span className="ml-auto min-w-0 truncate text-xs text-ink-3">
          来源运行 {taskId}
          {payload?.source ? ` · 数据源 ${payload.source}` : ""}
        </span>
      </header>

      {cleared ? (
        renderEmptyState()
      ) : showLoadingState ? (
        <p className="px-5 py-8 text-sm text-ink-3">
          {live ? "正在读取 CSV…" : "运行已结束，正在更新结果…"}
        </p>
      ) : (
        <>
          {query.isError ? (
            <div className="px-4 pt-4">
              <ErrorNotice
                title="读取 CSV 预览失败"
                message={
                  query.error instanceof Error
                    ? query.error.message
                    : "暂时无法读取 CSV。"
                }
                compact
                onRetry={() => void query.refetch()}
              />
            </div>
          ) : null}
          {!fullscreenOpen ? (
            renderPreviewList(false)
          ) : (
            <p className="px-5 py-8 text-sm text-ink-3">全屏查看中…</p>
          )}
        </>
      )}

      <FullscreenTableDialog
        open={fullscreenOpen}
        onOpenChange={setFullscreenOpen}
        title="CSV 表格预览"
        description={previewMeta}
        footer={hasPayload ? renderFooter(false) : undefined}
        closeLabel="关闭全屏 CSV 表格预览"
      >
        <div className="flex h-full min-h-0 flex-col">{renderPreviewList(true)}</div>
      </FullscreenTableDialog>

      <PreviewSettingsButton
        open={settingsOpen}
        onOpenChange={setSettingsOpen}
        showTrigger={false}
      />
      <ProductPreviewDialog
        key={`${previewItem?.item_id ?? "none"}-${previewTab}-${previewOpen}`}
        open={previewOpen}
        item={previewItem}
        items={previewGallery}
        taskId={taskId}
        initialTab={previewTab}
        onOpenChange={setPreviewOpen}
      />
      <AttributePreviewDialog
        open={Boolean(attributePreview)}
        attributes={attributePreview?.attributes ?? ""}
        productName={attributePreview?.name}
        sourceUrl={attributePreview?.sourceUrl}
        taskId={taskId}
        returnFocusTo={attributeTriggerRef}
        onOpenChange={(open) => {
          if (!open) setAttributePreview(null);
        }}
      />
      <p className="sr-only" role="status" aria-live="polite">
        {copyNotice}
      </p>
    </section>
  );
}
