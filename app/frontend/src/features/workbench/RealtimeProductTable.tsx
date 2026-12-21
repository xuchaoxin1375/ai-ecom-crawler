import type { RefObject, UIEvent, WheelEvent } from "react";
import { Copy } from "lucide-react";
import type { TaskItem } from "../../lib/api";
import { usePreviewDisplaySettings } from "../../lib/previewSettings";
import {
  descriptionStatusLabel,
  descriptionStatusTone,
  formatTime,
} from "../../lib/format";
import { cn } from "../../lib/cn";
import { Badge } from "../../components/ui/Badge";
import { DataTable, type DataTableColumn } from "../../components/ui/DataTable";
import {
  ImagePreviewButton,
  PagePreviewLink,
  TaskPagePreviewButton,
} from "../preview/PagePreviewProvider";
import { ProductThumb } from "../sites/ProductThumb";
import type { DescriptionMode } from "../sites/descriptionMode";
import {
  previewAttributes,
  previewBrand,
  previewCategory,
  previewDescription,
  previewDescriptionStatusRaw,
  previewImage,
  previewName,
  previewPrice,
} from "../sites/site";

interface RealtimeProductTableProps {
  items: TaskItem[];
  taskId: string | null;
  descriptionMode: DescriptionMode;
  showImageLink: boolean;
  onOpenPreview: (item: TaskItem, tab?: "image" | "description") => void;
  onOpenAttributes: (item: TaskItem, trigger: HTMLButtonElement) => void;
  onCopyImageUrl: (url: string) => void;
  scrollerRef?: RefObject<HTMLDivElement | null>;
  onScrollerScroll?: (event: UIEvent<HTMLDivElement>) => void;
  onScrollerWheel?: (event: WheelEvent<HTMLDivElement>) => void;
  fillHeight?: boolean;
}

/**
 * Workbench realtime products. Each product field has its own column so name,
 * brand, category, description, status and links do not share a cell.
 */
export function RealtimeProductTable({
  items,
  taskId,
  descriptionMode,
  showImageLink,
  onOpenPreview,
  onOpenAttributes,
  onCopyImageUrl,
  scrollerRef,
  onScrollerScroll,
  onScrollerWheel,
  fillHeight = false,
}: RealtimeProductTableProps) {
  const { sourceLinkMode } = usePreviewDisplaySettings();
  const columns: DataTableColumn<TaskItem>[] = [
    {
      key: "image",
      header: "商品图",
      label: "商品图",
      width: 64,
      minWidth: 42,
      cellClassName: "px-1",
      cell: (item) => (
        <ImagePreviewButton
          imageUrl={previewImage(item)}
          className="flex h-8 w-8 items-center justify-center overflow-hidden rounded-control text-left hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40"
          title={`查看大图：${previewName(item)}`}
          aria-label={`查看大图：${previewName(item)}`}
          onOpenInternal={() => onOpenPreview(item)}
        >
          <ProductThumb
            src={previewImage(item)}
            alt={previewName(item)}
            taskId={taskId}
            className="h-8 w-8 shrink-0 rounded-control border border-line bg-surface-muted"
          />
        </ImagePreviewButton>
      ),
    },
    {
      key: "name",
      header: "商品名称",
      label: "商品名称",
      width: 220,
      minWidth: 140,
      cell: (item) => (
        <button
          type="button"
          className="block w-full min-w-0 rounded-control text-left font-medium text-ink hover:text-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40"
          title={previewName(item)}
          aria-label={`查看商品：${previewName(item)}`}
          onClick={() => onOpenPreview(item)}
        >
          <span className="line-clamp-2 break-words">{previewName(item)}</span>
        </button>
      ),
    },
    {
      key: "brand",
      header: "品牌",
      label: "品牌",
      width: 120,
      minWidth: 70,
      cell: (item) => {
        const brand = previewBrand(item);
        return (
          <span
            className="block truncate text-[11px] text-ink-2"
            title={brand || undefined}
          >
            {brand || "—"}
          </span>
        );
      },
    },
    {
      key: "category",
      header: "分类",
      label: "分类",
      width: 180,
      minWidth: 100,
      cell: (item) => {
        const category = previewCategory(item);
        return (
          <span
            className="line-clamp-2 break-words text-[11px] text-ink-2"
            title={category || undefined}
          >
            {category || "—"}
          </span>
        );
      },
    },
    {
      key: "image_url",
      header: "图片链接",
      label: "图片链接",
      width: 260,
      minWidth: 150,
      cell: (item) => {
        const imageUrl = previewImage(item);
        if (!imageUrl) return <span className="text-ink-3">—</span>;
        return (
          <div className="flex min-w-0 flex-col gap-1">
            <a
              className="block max-w-full truncate font-mono text-[10px] leading-4 text-accent hover:underline"
              href={imageUrl}
              target="_blank"
              rel="noreferrer"
              title={imageUrl}
            >
              {imageUrl}
            </a>
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <button
                type="button"
                className="inline-flex shrink-0 items-center gap-0.5 rounded-control px-1 py-0.5 text-[10px] font-medium text-accent hover:bg-accent-soft focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40"
                title="复制图片链接"
                aria-label={`复制图片链接：${previewName(item)}`}
                onClick={() => onCopyImageUrl(imageUrl)}
              >
                <Copy size={11} aria-hidden="true" />
                复制
              </button>
              {showImageLink ? (
                <ImagePreviewButton
                  imageUrl={imageUrl}
                  className="inline-flex shrink-0 items-center text-[10px] font-medium leading-4 text-accent hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40"
                  title={`查看大图：${previewName(item)}`}
                  aria-label={`预览图片：${previewName(item)}`}
                  onOpenInternal={() => onOpenPreview(item)}
                >
                  图片
                </ImagePreviewButton>
              ) : null}
            </div>
          </div>
        );
      },
    },
    {
      key: "description",
      header: "描述",
      label: "描述",
      width: 300,
      minWidth: 180,
      cell: (item) => {
        const description = previewDescription(item);
        return description ? (
          <button
            type="button"
            className={cn(
              "block w-full text-left text-[11px] leading-4 text-ink-2 hover:text-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40",
              descriptionMode === "wrap"
                ? "whitespace-pre-wrap break-words"
                : "truncate",
            )}
            title="点击查看完整描述"
            aria-label={`查看完整描述：${previewName(item)}`}
            onClick={() => onOpenPreview(item, "description")}
          >
            {description}
          </button>
        ) : (
          <span className="text-[11px] text-ink-3">—</span>
        );
      },
    },
    {
      key: "description_status",
      header: "描述状态",
      label: "描述状态",
      width: 100,
      minWidth: 60,
      cell: (item) => {
        const status = previewDescriptionStatusRaw(item);
        if (!status) return <span className="text-[11px] text-ink-3">—</span>;
        return (
          <Badge tone={descriptionStatusTone(status)} dot={false}>
            {descriptionStatusLabel(status)}
          </Badge>
        );
      },
    },
    {
      key: "price",
      header: "价格",
      label: "价格",
      width: 110,
      minWidth: 70,
      align: "right",
      cell: (item) => (
        <span className="text-xs text-ink-2 tabular">{previewPrice(item)}</span>
      ),
    },
    {
      key: "attributes",
      header: "属性",
      label: "属性",
      width: 200,
      minWidth: 120,
      cell: (item) => {
        const attributes = previewAttributes(item);
        if (!attributes) return <span className="text-[11px] text-ink-3">—</span>;
        return (
          <button
            type="button"
            className="line-clamp-2 w-full break-words rounded-control text-left text-[11px] text-ink-2 hover:text-accent focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40"
            title="查看属性结构与 JSON"
            aria-label={`查看属性：${previewName(item)}`}
            onClick={(event) => onOpenAttributes(item, event.currentTarget)}
          >
            {attributes}
          </button>
        );
      },
    },
    {
      key: "occurred_at",
      header: "采集时间",
      label: "采集时间",
      width: 130,
      minWidth: 80,
      cell: (item) => (
        <span className="text-[10.5px] text-ink-3 tabular">
          {formatTime(item.occurred_at)}
        </span>
      ),
    },
    {
      key: "source_url",
      header: "商品页链接",
      label: "商品页链接",
      width: 320,
      minWidth: 200,
      cell: (item) => (
        <div className="flex min-w-0 items-center gap-1">
          <PagePreviewLink
            className="block min-w-0 break-all text-[10px] leading-4 text-accent hover:underline"
            href={item.url}
            taskId={taskId}
            title={item.url}
            plain={sourceLinkMode === "tab"}
          >
            {item.url}
          </PagePreviewLink>
          {sourceLinkMode === "tab" && taskId && (
            <TaskPagePreviewButton url={item.url} taskId={taskId} />
          )}
        </div>
      ),
    },
  ];

  return (
    <DataTable
      caption="实时数据商品列表"
      columns={columns}
      rows={items}
      rowKey={(item) => item.item_id}
      resizeKey="workbench-realtime"
      headerAppearance="preview"
      headerTopClassName="top-0"
      tableClassName="text-xs"
      cellPaddingClassName="px-3 py-2"
      scrollerClassName={
        fillHeight ? "h-full min-h-0 overflow-auto" : "min-h-0 flex-1 overflow-auto"
      }
      onScrollerScroll={onScrollerScroll}
      onScrollerWheel={onScrollerWheel}
      scrollContainerRef={scrollerRef}
    />
  );
}
