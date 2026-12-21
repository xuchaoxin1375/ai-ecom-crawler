import { useEffect, useRef, useState, type ReactNode } from "react";
import { keepPreviousData, useQuery } from "@tanstack/react-query";
import {
  Check,
  ChevronLeft,
  ChevronRight,
  Copy,
  Maximize2,
  RefreshCw,
} from "lucide-react";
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
import { DataTable, type DataTableColumn } from "../../components/ui/DataTable";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { FullscreenTableDialog } from "../../components/ui/FullscreenTableDialog";
import { RowActionsMenu } from "../../components/ui/DropdownMenu";
import { SearchInput } from "../../components/ui/SearchInput";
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
import { useDescriptionMode, type DescriptionMode } from "./descriptionMode";
import { copyRowAsCsv, isCompleteHttpUrl } from "./csvSearch";
import { htmlToText, previewImage } from "./site";
import { usePreviewDisplaySettings } from "../../lib/previewSettings";

const PAGE_SIZE = 20;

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

type CsvSortKey = "source_url" | "name" | "price_amount" | "brand" | "category";

const CSV_SORT_KEYS: Record<string, CsvSortKey> = {
  source_url: "source_url",
  name: "name",
  price_amount: "price_amount",
  brand: "brand",
  category: "category",
};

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

interface CsvPreviewTableProps {
  taskId: string;
  columns: string[];
  rows: Record<string, unknown>[];
  previewItems: TaskItem[];
  descriptionMode: DescriptionMode;
  showImageLink: boolean;
  copiedUrl: string;
  sortKey: CsvSortKey | null;
  order: "asc" | "desc";
  onSort: (key: string) => void;
  onCopy: (value: string, label: string) => void;
  onOpenPreview: (item: TaskItem, tab: "image" | "description") => void;
  onOpenAttributes: (row: Record<string, unknown>, trigger: HTMLButtonElement) => void;
  onCopyImageUrl: (url: string) => void;
  fillHeight?: boolean;
}

function CsvPreviewTable({
  taskId,
  columns,
  rows,
  previewItems,
  descriptionMode,
  showImageLink,
  copiedUrl,
  sortKey,
  order,
  onSort,
  onCopy,
  onOpenPreview,
  onOpenAttributes,
  onCopyImageUrl,
  fillHeight = false,
}: CsvPreviewTableProps) {
  const { sourceLinkMode } = usePreviewDisplaySettings();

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
            if (preview) onOpenPreview(preview, "image");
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
              onClick={() => onCopyImageUrl(url)}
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
                  if (preview) onOpenPreview(preview, "image");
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
            if (preview) onOpenPreview(preview, "description");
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
          onClick={(event) => onOpenAttributes(row, event.currentTarget)}
        >
          {String(row[column])}
        </button>
      );
    }

    return displayValue(row[column]);
  }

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
        cellClassName: column === "__image" ? "px-1" : undefined,
        align: column === "price_amount" ? "right" : undefined,
        sortable: Boolean(CSV_SORT_KEYS[column]),
        cell: (row) => renderCell(column, row, rows.indexOf(row)),
      };
    },
  );
  tableColumns.push({
    key: "__actions",
    header: "操作",
    label: "操作",
    width: 60,
    minWidth: 60,
    resizable: false,
    sticky: "right",
    headerClassName: "bg-surface-muted",
    cell: (row) => (
      <CopyRowMenu
        row={row}
        columns={columns}
        productName={String(row.name || "商品")}
        onCopy={onCopy}
      />
    ),
  });

  return (
    <DataTable
      caption="运行 CSV 预览"
      columns={tableColumns}
      rows={rows}
      rowKey={(row) =>
        String(row.__csvKey ?? `${String(row.source_url || "")}-${rows.indexOf(row)}`)
      }
      sort={sortKey ? { key: sortKey, direction: order } : null}
      onSort={onSort}
      resizeKey="task-csv-preview"
      headerAppearance="preview"
      headerTopClassName="top-0"
      tableClassName="text-xs"
      cellPaddingClassName="px-3 py-2"
      scrollerClassName={fillHeight ? "h-full min-h-0 overflow-auto" : undefined}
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
  const [searchDraft, setSearchDraft] = useState("");
  const [appliedQuery, setAppliedQuery] = useState("");
  const [field, setField] = useState<TaskCsvField>("all");
  const [missing, setMissing] = useState<string[]>([]);
  const [sortKey, setSortKey] = useState<CsvSortKey | null>(null);
  const [order, setOrder] = useState<"asc" | "desc">("asc");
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
  const composingRef = useRef(false);
  const [descriptionMode, setDescriptionMode] = useDescriptionMode();
  const { thumbnailsEnabled, ready: previewSettingsReady } =
    usePreviewDisplaySettings();
  const showImageLink = previewSettingsReady && !thumbnailsEnabled;
  const { refreshing, runRefresh } = useManualRefresh();

  const cleared = Boolean(clearedProp);
  const missingValue = [...missing].sort().join(",");
  const sortParam: TaskCsvSort =
    sortKey === "source_url" ? "source" : (sortKey ?? "source");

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

  function clearAll() {
    setSearchDraft("");
    setAppliedQuery("");
    setField("all");
    setMissing([]);
    setPage(0);
  }

  function toggleMissing(key: string) {
    const next = missing.includes(key)
      ? missing.filter((item) => item !== key)
      : [...missing, key];
    setMissing(next);
    applySearch();
  }

  function changeField(next: TaskCsvField) {
    setField(next);
    applySearch();
  }

  function handleSort(key: string) {
    const nextKey = CSV_SORT_KEYS[key];
    if (!nextKey) return;
    setPage(0);
    if (sortKey !== nextKey) {
      setSortKey(nextKey);
      setOrder("asc");
      return;
    }
    if (order === "asc") {
      setOrder("desc");
      return;
    }
    setSortKey(null);
    setOrder("asc");
  }

  function showCsvRow(url: string) {
    setSearchDraft(url);
    setAppliedQuery(url);
    setField("source_url");
    setMissing([]);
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
      searchRoot?.querySelector("input")?.focus();
    }
    window.addEventListener("keydown", handleShortcut);
    return () => window.removeEventListener("keydown", handleShortcut);
  }, []);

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
          limit: PAGE_SIZE,
          offset: page * PAGE_SIZE,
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
  const pageCount = Math.max(1, Math.ceil(matchedTotal / PAGE_SIZE));
  if (page > pageCount - 1) {
    setPage(pageCount - 1);
  }
  const currentPage = Math.min(page, pageCount - 1);
  const rows = cleared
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
  const searchActive = Boolean(appliedQuery.trim()) || missing.length > 0;
  const awaitingFinalSnapshot = !live && query.isFetching && query.isPlaceholderData;

  function renderFilterBar() {
    if (cleared) return null;
    return (
      <div className="flex flex-col gap-2 border-b border-line px-4 py-3 sm:flex-row sm:flex-wrap sm:items-center">
        <div ref={searchWrapRef} className="w-full min-w-0 sm:max-w-md">
          <SearchInput
            density="sm"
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
            placeholder="搜索 URL、商品名、品牌、分类；粘贴完整 URL 可核查采集状态"
            aria-label="搜索 CSV 商品"
            aria-keyshortcuts="/"
            title="按 / 聚焦搜索"
            clearLabel="清空 CSV 搜索"
          />
        </div>

        <label className="flex items-center gap-1.5 text-[11px] text-ink-3">
          <span className="hidden sm:inline">范围</span>
          <select
            aria-label="搜索范围"
            className="h-7 max-w-[150px] rounded-control border border-line-strong bg-surface px-2 text-[11px] text-ink"
            value={field}
            onChange={(event) => changeField(event.target.value as TaskCsvField)}
          >
            {SEARCH_FIELDS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </label>

        <div className="flex flex-wrap items-center gap-1.5">
          {MISSING_OPTIONS.map((option) => {
            const active = missing.includes(option.key);
            const count = facets[option.facet] ?? 0;
            return (
              <button
                key={option.key}
                type="button"
                aria-pressed={active}
                title={`${option.label}（${formatNumber(count)} 行）`}
                className={cn(
                  "inline-flex h-7 items-center gap-1 rounded-full border px-2.5 text-[11px] font-medium",
                  active
                    ? "border-accent/30 bg-accent-soft text-accent"
                    : "border-line bg-surface text-ink-2 hover:bg-surface-muted",
                )}
                onClick={() => toggleMissing(option.key)}
              >
                {active ? <Check size={11} aria-hidden="true" /> : null}
                {option.label}
                <span className="tabular text-ink-3">({formatNumber(count)})</span>
              </button>
            );
          })}
        </div>

        <div className="flex flex-wrap items-center gap-2 text-xs text-ink-3 sm:ml-auto">
          <span className="tabular">
            {searchActive
              ? `匹配 ${formatNumber(matchedTotal)} / 共 ${formatNumber(total)} 行`
              : `共 ${formatNumber(total)} 行`}
          </span>
          {searchActive ? (
            <Button size="sm" variant="ghost" onClick={clearAll}>
              清除搜索与筛选
            </Button>
          ) : null}
        </div>
      </div>
    );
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

  function renderPreviewTable(fillHeight = false) {
    return (
      <CsvPreviewTable
        taskId={taskId}
        columns={columns}
        rows={rows}
        previewItems={previewItems}
        descriptionMode={descriptionMode}
        showImageLink={showImageLink}
        copiedUrl={copiedUrl}
        sortKey={sortKey}
        order={order}
        onSort={handleSort}
        onCopy={(value, label) => void copyValue(value, label)}
        onOpenPreview={openPreview}
        onOpenAttributes={openAttributes}
        onCopyImageUrl={(url) => void copyImageUrl(url)}
        fillHeight={fillHeight}
      />
    );
  }

  function renderPagination() {
    return (
      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-4 py-3 sm:px-5">
        <p className="text-xs text-ink-3">
          共 {formatNumber(total)} 行
          {searchActive ? `；匹配 ${formatNumber(matchedTotal)} 行` : ""}；数据源{" "}
          {payload?.source || "—"}。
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
    );
  }

  function renderToolbarActions(includeFullscreen: boolean) {
    return (
      <>
        <DescriptionModeToggle value={descriptionMode} onChange={setDescriptionMode} />
        <PreviewSettingsButton />
        <Button
          size="sm"
          onClick={() => void runRefresh(() => query.refetch())}
          disabled={refreshing || cleared}
          title={cleared ? "结果已清理，无法重新读取 CSV" : undefined}
        >
          <RefreshCw
            className={refreshing ? "animate-spin" : undefined}
            size={13}
            aria-hidden="true"
          />
          刷新
        </Button>
        {includeFullscreen ? (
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
    );
  }

  return (
    <section className="rounded-panel border border-line bg-surface">
      <div className="flex flex-col gap-3 border-b border-line px-5 py-4 sm:flex-row sm:items-start sm:justify-between">
        <div>
          <h2 className="text-[17px] leading-6 font-semibold text-ink">CSV 表格预览</h2>
          <p className="mt-0.5 text-xs leading-5 text-ink-3">
            按导出的 9 列结构显示；商品图和图片链接分列，每个字段独立成列。运行中读取
            products.jsonl，结束后读取
            products.csv。描述去标签显示，可切换单行或换行，点击描述查看全文；支持关键词搜索、缺失筛选和表头排序，粘贴完整
            URL 可核查采集状态；拖动表头右缘可调整列宽。
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {renderToolbarActions(true)}
        </div>
      </div>

      {!fullscreenOpen ? (
        <>
          {renderFilterBar()}
          {renderUrlStatus()}
        </>
      ) : null}

      {query.isError && !cleared ? (
        <div className="px-4 pt-4">
          <ErrorNotice
            title="读取 CSV 预览失败"
            message={
              query.error instanceof Error ? query.error.message : "暂时无法读取 CSV。"
            }
            compact
            onRetry={() => void query.refetch()}
          />
        </div>
      ) : null}

      {rows.length ? (
        fullscreenOpen ? (
          <p className="px-5 py-8 text-sm text-ink-3">全屏查看中…</p>
        ) : (
          <>
            {renderPreviewTable()}
            {renderPagination()}
          </>
        )
      ) : (
        <>
          <p className="px-5 py-8 text-sm text-ink-3">
            {cleared
              ? "采集结果已清理，CSV 和明细文件已移除；运行摘要仍保留。"
              : query.isPending || awaitingFinalSnapshot
                ? live
                  ? "正在读取 CSV…"
                  : "运行已结束，正在更新结果…"
                : searchActive
                  ? "没有匹配的商品行。"
                  : live
                    ? "还没有可预览的 CSV 行；运行中会自动刷新。"
                    : "本次运行没有 CSV 数据。"}
          </p>
          {searchActive && !cleared ? (
            <div className="px-5 pb-5">
              <Button size="sm" onClick={clearAll}>
                清除搜索与筛选
              </Button>
            </div>
          ) : null}
        </>
      )}

      <FullscreenTableDialog
        open={fullscreenOpen}
        onOpenChange={setFullscreenOpen}
        title="CSV 表格预览"
        description={
          <>
            共 {formatNumber(total)} 行
            {searchActive ? `；匹配 ${formatNumber(matchedTotal)} 行` : ""}；数据源{" "}
            {payload?.source || "—"}。商品图和图片链接分列，拖动表头右缘可调整列宽。
          </>
        }
        actions={renderToolbarActions(false)}
        footer={renderPagination()}
        closeLabel="关闭全屏 CSV 表格预览"
      >
        <div className="flex h-full min-h-0 flex-col">
          {renderFilterBar()}
          {renderUrlStatus()}
          <div className="min-h-0 flex-1">{renderPreviewTable(true)}</div>
        </div>
      </FullscreenTableDialog>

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
