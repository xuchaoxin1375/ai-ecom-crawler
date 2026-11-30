import { useEffect, useRef, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";
import { ChevronLeft, ChevronRight, Copy, Maximize2, RefreshCw } from "lucide-react";
import { getTaskCsv, type TaskItem } from "../../lib/api";
import { formatNumber } from "../../lib/format";
import { useManualRefresh } from "../../lib/liveRefresh";
import { cn } from "../../lib/cn";
import { Button } from "../../components/ui/Button";
import { DataTable, type DataTableColumn } from "../../components/ui/DataTable";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { FullscreenTableDialog } from "../../components/ui/FullscreenTableDialog";
import { DescriptionModeToggle } from "./DescriptionModeToggle";
import { ProductThumb } from "./ProductThumb";
import { AttributePreviewDialog } from "./AttributePreviewDialog";
import { ProductPreviewDialog } from "./ProductPreviewDialog";
import { PagePreviewLink, ImagePreviewButton } from "../preview/PagePreviewProvider";
import { PreviewSettingsButton } from "./PreviewSettingsButton";
import { useDescriptionMode, type DescriptionMode } from "./descriptionMode";
import { htmlToText, previewImage } from "./site";
import { usePreviewDisplaySettings } from "../../lib/previewSettings";

const PAGE_SIZE = 20;

const COLUMN_LABELS: Record<string, string> = {
  name: "商品名",
  price_amount: "价格",
  price_currency: "币种",
  primary_image_url: "图片链接",
  description_html: "描述",
  category: "分类",
  brand: "品牌",
  attributes: "属性",
  source_url: "来源",
};

const COLUMN_WIDTHS: Record<string, { width: number; minWidth: number }> = {
  name: { width: 200, minWidth: 150 },
  price_amount: { width: 100, minWidth: 80 },
  price_currency: { width: 80, minWidth: 70 },
  primary_image_url: { width: 260, minWidth: 180 },
  description_html: { width: 320, minWidth: 220 },
  category: { width: 160, minWidth: 120 },
  brand: { width: 140, minWidth: 110 },
  attributes: { width: 180, minWidth: 130 },
  source_url: { width: 90, minWidth: 80 },
};

function displayValue(value: unknown): string {
  if (value === null || value === undefined || value === "") return "—";
  return String(value);
}

function imageUrl(value: unknown): string {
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
        primary_image_url: imageUrl(row.primary_image_url),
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

interface CsvPreviewTableProps {
  taskId: string;
  columns: string[];
  rows: Record<string, unknown>[];
  previewItems: TaskItem[];
  descriptionMode: DescriptionMode;
  showImageLink: boolean;
  copiedUrl: string;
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
  onOpenPreview,
  onOpenAttributes,
  onCopyImageUrl,
  fillHeight = false,
}: CsvPreviewTableProps) {
  function renderCell(
    column: string,
    row: Record<string, unknown>,
    rowIndex: number,
  ): ReactNode {
    const productName = String(row.name || "商品");
    if (column === "primary_image_url") {
      const url = imageUrl(row[column]);
      if (!url) return <span className="text-ink-3">—</span>;
      return (
        <div className="flex min-w-0 items-start gap-2">
          <ImagePreviewButton
            imageUrl={url}
            className="group relative block h-10 w-10 shrink-0 overflow-hidden rounded-control border border-line bg-surface-muted focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/50"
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
          <div className="min-w-0 flex-1">
            <a
              className="block truncate font-mono text-[10px] leading-4 text-accent hover:underline"
              href={url}
              target="_blank"
              rel="noreferrer"
              title={url}
            >
              {url}
            </a>
            <div className="mt-1 flex flex-wrap items-center gap-x-2 gap-y-1">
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
        </div>
      );
    }

    if (column === "source_url" && imageUrl(row[column])) {
      return (
        <PagePreviewLink
          href={imageUrl(row[column])}
          taskId={taskId}
          className="text-accent hover:underline"
        >
          来源页
        </PagePreviewLink>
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

  const tableColumns: DataTableColumn<Record<string, unknown>>[] = columns.map(
    (column) => {
      const label = COLUMN_LABELS[column] || column;
      const size = COLUMN_WIDTHS[column] ?? { width: 160, minWidth: 100 };
      return {
        key: column,
        header: label,
        label,
        width: size.width,
        minWidth: size.minWidth,
        align: column === "price_amount" ? "right" : undefined,
        cell: (row) => renderCell(column, row, rows.indexOf(row)),
      };
    },
  );

  return (
    <DataTable
      caption="运行 CSV 预览"
      columns={tableColumns}
      rows={rows}
      rowKey={(row) => `${String(row.source_url || "")}-${rows.indexOf(row)}`}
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
  const [previewItem, setPreviewItem] = useState<TaskItem | null>(null);
  const [previewTab, setPreviewTab] = useState<"image" | "description">("image");
  const [previewOpen, setPreviewOpen] = useState(false);
  const [fullscreenOpen, setFullscreenOpen] = useState(false);
  const [copiedUrl, setCopiedUrl] = useState("");
  const [attributePreview, setAttributePreview] = useState<{
    attributes: string;
    name: string;
    sourceUrl: string;
  } | null>(null);
  const attributeTriggerRef = useRef<HTMLButtonElement | null>(null);
  const copyResetRef = useRef<number | null>(null);
  const [descriptionMode, setDescriptionMode] = useDescriptionMode();
  const { thumbnailsEnabled, ready: previewSettingsReady } =
    usePreviewDisplaySettings();
  const showImageLink = previewSettingsReady && !thumbnailsEnabled;
  const { refreshing, runRefresh } = useManualRefresh();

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

  async function copyImageUrl(url: string) {
    try {
      await navigator.clipboard.writeText(url);
      setCopiedUrl(url);
      if (copyResetRef.current) window.clearTimeout(copyResetRef.current);
      copyResetRef.current = window.setTimeout(() => setCopiedUrl(""), 1600);
    } catch {
      // Clipboard access can be denied; the URL stays selectable in the cell.
    }
  }

  useEffect(() => {
    return () => {
      if (copyResetRef.current) window.clearTimeout(copyResetRef.current);
    };
  }, []);

  // The live and final snapshots come from different files. Use separate query
  // keys so a task turning terminal triggers one final read instead of keeping
  // the last live snapshot until a manual refresh.
  const query = useQuery({
    queryKey: ["task-csv", taskId, page, live ? "live" : "final"],
    queryFn: ({ signal }) => getTaskCsv(taskId, PAGE_SIZE, page * PAGE_SIZE, signal),
    enabled: Boolean(taskId) && !clearedProp,
    refetchInterval: live ? 3000 : false,
  });

  const payload = query.data;
  const cleared = Boolean(clearedProp);
  const total = cleared ? 0 : (payload?.total ?? 0);
  const pageCount = Math.max(1, Math.ceil(total / PAGE_SIZE));
  const rows = cleared ? [] : (payload?.rows ?? []);
  const columns = cleared ? [] : (payload?.columns ?? []);
  const previewItems = rows.map((row, index) => csvRowItem(row, index));
  const previewGallery = previewItems.filter((item) => Boolean(previewImage(item)));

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
        onOpenPreview={openPreview}
        onOpenAttributes={openAttributes}
        onCopyImageUrl={copyImageUrl}
        fillHeight={fillHeight}
      />
    );
  }

  function renderPagination() {
    return (
      <div className="flex flex-wrap items-center justify-between gap-3 border-t border-line px-4 py-3 sm:px-5">
        <p className="text-xs text-ink-3">
          共 {formatNumber(total)} 行；数据源 {payload?.source || "—"}。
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
          <span className="text-xs text-ink-3 tabular">
            {page + 1} / {pageCount}
          </span>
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
            按导出的 9 列结构显示；图片链接单独成列。运行中读取
            products.jsonl，结束后读取
            products.csv。描述去标签显示，可切换单行或换行，点击描述查看全文；拖动表头右缘可调整列宽。
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {renderToolbarActions(true)}
        </div>
      </div>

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
        <p className="px-5 py-8 text-sm text-ink-3">
          {cleared
            ? "采集结果已清理，CSV 和明细文件已移除；运行摘要仍保留。"
            : query.isPending
              ? live
                ? "正在读取 CSV…"
                : "运行已结束，正在更新结果…"
              : live
                ? "还没有可预览的 CSV 行；运行中会自动刷新。"
                : "本次运行没有 CSV 数据。"}
        </p>
      )}

      <FullscreenTableDialog
        open={fullscreenOpen}
        onOpenChange={setFullscreenOpen}
        title="CSV 表格预览"
        description={
          <>
            共 {formatNumber(total)} 行；数据源 {payload?.source || "—"}
            。图片链接单独成列，拖动表头右缘可调整列宽。
          </>
        }
        actions={renderToolbarActions(false)}
        footer={renderPagination()}
        closeLabel="关闭全屏 CSV 表格预览"
      >
        {renderPreviewTable(true)}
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
    </section>
  );
}
