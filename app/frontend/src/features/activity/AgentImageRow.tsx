import { useState } from "react";
import { Check, CircleSlash, Image as ImageIcon, Loader2, X } from "lucide-react";
import type { BuildTimelineItem, BuildVisualItem } from "../../lib/api";
import {
  TraceCollapsible,
  TraceCollapsibleContent,
  TraceCollapsibleTrigger,
  TraceDescription,
  TraceIcon,
  TraceLine,
  TraceTitle,
} from "../../components/ui/trace";
import { formatBytes } from "../../lib/format";
import { formatTimelineDuration, toolVerb } from "../sites/buildTimelineModel";
import { VisualImageDialog } from "./VisualImageDialog";
import { visualKindLabel } from "./visualEvidence";

function ImageStatusIcon({ status }: { status: string | undefined }) {
  if (status === "running") {
    return <Loader2 className="animate-spin" size={14} aria-hidden="true" />;
  }
  if (status === "failed" || status === "error") {
    return <X size={14} aria-hidden="true" />;
  }
  if (status === "cancelled") {
    return <CircleSlash size={14} aria-hidden="true" />;
  }
  return <Check size={14} aria-hidden="true" />;
}

function clipName(value: string): string {
  const normalized = value.replace(/\\/g, "/");
  return normalized.split("/").filter(Boolean).pop() || value;
}

export function AgentImageRow({
  item,
  defaultOpen = true,
}: {
  item: BuildTimelineItem;
  defaultOpen?: boolean;
}) {
  const images = item.images ?? [];
  const [open, setOpen] = useState(defaultOpen);
  const [preview, setPreview] = useState<BuildVisualItem | null>(null);
  if (!images.length) return null;
  const firstName = clipName(images[0]!.name);
  const totalBytes = images.reduce((total, image) => total + image.bytes, 0);

  return (
    <>
      <TraceCollapsible open={open} onOpenChange={setOpen}>
        <TraceCollapsibleTrigger>
          <TraceLine
            status={
              item.status === "running"
                ? "running"
                : item.status === "failed" || item.status === "error"
                  ? "error"
                  : undefined
            }
          >
            <TraceIcon>
              <ImageIcon size={15} strokeWidth={1.75} aria-hidden="true" />
            </TraceIcon>
            <TraceTitle className="shrink-0">{toolVerb(item.name)}</TraceTitle>
            <TraceTitle className="flex-1 text-ink-3" title={images[0]!.name}>
              {firstName}
              {images.length > 1 ? ` 等 ${images.length} 张` : ""}
            </TraceTitle>
            <TraceDescription>
              {images.length > 1 ? `${images.length} 张 · ` : ""}
              {formatBytes(totalBytes)}
            </TraceDescription>
            <TraceDescription>
              {formatTimelineDuration(item.duration_ms) || "—"}
            </TraceDescription>
            <TraceIcon>
              <ImageStatusIcon status={item.status} />
            </TraceIcon>
          </TraceLine>
        </TraceCollapsibleTrigger>
        <TraceCollapsibleContent>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
            {images.map((image) => {
              const label = visualKindLabel(image.kind);
              return (
                <button
                  key={image.name}
                  type="button"
                  className="group min-w-0 overflow-hidden rounded-control border border-line bg-surface text-left transition hover:border-line-strong focus-visible:ring-2 focus-visible:ring-focus/40 focus-visible:outline-none"
                  aria-label={`查看${label}：${image.name}`}
                  onClick={() => setPreview(image)}
                >
                  <span className="flex aspect-[16/10] items-center justify-center overflow-hidden bg-surface-muted">
                    <img
                      src={image.url}
                      alt={`${label} ${image.name}`}
                      loading="lazy"
                      decoding="async"
                      referrerPolicy="no-referrer"
                      className="h-full w-full object-contain transition-transform duration-200 group-hover:scale-[1.02]"
                    />
                  </span>
                  <span className="block truncate px-2 py-1.5 text-[10px] text-ink-3">
                    {clipName(image.name)}
                  </span>
                </button>
              );
            })}
          </div>
        </TraceCollapsibleContent>
      </TraceCollapsible>
      <VisualImageDialog item={preview} onClose={() => setPreview(null)} />
    </>
  );
}
