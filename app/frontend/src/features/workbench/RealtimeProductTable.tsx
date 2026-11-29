import type { RefObject, UIEvent, WheelEvent } from "react";
import { Copy } from "lucide-react";
import type { TaskItem } from "../../lib/api";
import {
  descriptionStatusLabel,
  descriptionStatusTone,
  formatTime,
} from "../../lib/format";
import { cn } from "../../lib/cn";
import { Badge } from "../../components/ui/Badge";
import { DataTable, type DataTableColumn } from "../../components/ui/DataTable";
import { ImagePreviewButton, PagePreviewLink } from "../preview/PagePreviewProvider";
import { ProductThumb } from "../sites/ProductThumb";
import type { DescriptionMode } from "../sites/descriptionMode";
import {
  previewAttributes,
  previewDescription,
  previewDescriptionStatusRaw,
  previewImage,
  previewMeta,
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
 * Workbench realtime products. The image URL has its own column so product
 * identity, description and links stay scannable without sharing a cell.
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
  const columns: DataTableColumn<TaskItem>[] = [
    {
      key: "product",
      header: "商品",
      label: "商品",
      width: 300,
      minWidth: 220,
      cell: (item) => (
        <ImagePreviewButton
          imageUrl={previewImage(item)}
          className="flex w-full min-w-0 items-center gap-2 overflow-hidden rounded-control text-left hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40"
          title={`查看大图：${previewName(item)}`}
          aria-label={`查看大图：${previewName(item)}`}
          onOpenInternal={() => onOpenPreview(item)}
        >
          <ProductThumb
            src={previewImage(item)}
            alt={previewName(item)}
            taskId={taskId}
            className="h-9 w-9 shrink-0 rounded-control border border-line bg-surface-muted"
          />
          <span className="min-w-0">
            <span className="block truncate font-medium text-ink">
              {previewName(item)}
            </span>
            <span
              className="block truncate text-[10.5px] text-ink-3"
              title={previewMeta(item) || item.url}
            >
              {previewMeta(item) || item.url}
            </span>
          </span>
        </ImagePreviewButton>
      ),
    },
    {
      key: "image_url",
      header: "图片链接",
      label: "图片链接",
      width: 260,
      minWidth: 170,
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
      minWidth: 200,
      cell: (item) => {
        const description = previewDescription(item);
        const descriptionStatus = previewDescriptionStatusRaw(item);
        return (
          <div className="flex min-w-0 flex-col gap-1">
            {description ? (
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
            )}
            {descriptionStatus && descriptionStatus.toLowerCase() !== "complete" ? (
              <Badge tone={descriptionStatusTone(descriptionStatus)} dot={false}>
                {descriptionStatusLabel(descriptionStatus)}
              </Badge>
            ) : null}
          </div>
        );
      },
    },
    {
      key: "price",
      header: "价格",
      label: "价格",
      width: 110,
      minWidth: 90,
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
      minWidth: 140,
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
      minWidth: 110,
      cell: (item) => (
        <span className="text-[10.5px] text-ink-3 tabular">
          {formatTime(item.occurred_at)}
        </span>
      ),
    },
    {
      key: "source",
      header: "来源",
      label: "来源",
      width: 80,
      minWidth: 70,
      align: "right",
      cell: (item) => (
        <PagePreviewLink
          className="text-[11px] text-accent hover:underline"
          href={item.url}
          taskId={taskId}
        >
          来源页
        </PagePreviewLink>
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
