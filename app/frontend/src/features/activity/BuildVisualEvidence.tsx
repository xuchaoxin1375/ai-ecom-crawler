import { useState } from "react";
import { Image as ImageIcon, Maximize2 } from "lucide-react";
import type {
  BuildVisualEvidence as VisualEvidence,
  BuildVisualItem,
} from "../../lib/api";
import { Badge } from "../../components/ui/Badge";
import { formatBytes } from "../../lib/format";
import { VisualImageDialog } from "./VisualImageDialog";
import { visualKindLabel } from "./visualEvidence";

function statusTone(status: string): "neutral" | "info" | "warning" | "danger" {
  if (status === "complete") return "info";
  if (status === "blocked") return "danger";
  if (status === "missing" || status === "partial") return "warning";
  return "neutral";
}

function statusLabel(status: string): string {
  if (status === "complete") return "完整";
  if (status === "blocked") return "已阻断";
  if (status === "partial") return "部分";
  if (status === "missing") return "缺失";
  return "不可用";
}

function reviewStatusLabel(status?: string): string {
  if (status === "completed") return "已核对";
  if (status === "pending_manual") return "待人工复核";
  if (status === "blocked") return "已阻断";
  return status || "未记录";
}

function visionLabel(status?: string): string {
  if (status === "supported") return "模型支持";
  if (status === "unsupported") return "模型不支持";
  return status || "未记录";
}

function expectedLine(evidence: VisualEvidence): string | null {
  const expected = evidence.baseline?.expected;
  if (!expected?.name) return null;
  const price =
    expected.price_amount === null || expected.price_amount === undefined
      ? ""
      : `${expected.price_amount} ${expected.price_currency ?? ""}`.trim();
  return price ? `${expected.name} · ${price}` : expected.name;
}

export function BuildVisualEvidence({
  evidence,
}: {
  evidence?: VisualEvidence | null;
}) {
  const [preview, setPreview] = useState<BuildVisualItem | null>(null);
  const items = evidence?.items ?? [];
  if (!items.length) {
    if (!evidence?.blocker) return null;
    return (
      <div className="mt-1 rounded-control border border-warning/30 bg-warning-soft px-3 py-2 text-[11px] leading-5 text-warning">
        视觉证据阻断：{evidence.blocker}
      </div>
    );
  }
  const expected = expectedLine(evidence!);
  const partial = evidence!.status === "missing";
  const displayStatus = partial ? "partial" : evidence!.status;

  return (
    <div className="mt-1 rounded-control border border-line bg-surface-muted/40 px-3 py-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <ImageIcon size={14} className="text-ink-3" aria-hidden="true" />
          <h3 className="text-xs font-semibold text-ink-2">视觉证据</h3>
          <Badge tone={statusTone(displayStatus)} dot={false}>
            {statusLabel(displayStatus)}
          </Badge>
        </div>
        <span className="text-[10px] text-ink-3">点击缩略图查看大图</span>
      </div>

      <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-3">
        {items.map((item) => {
          const label = visualKindLabel(item.kind);
          return (
            <button
              key={item.name}
              type="button"
              className="group min-w-0 overflow-hidden rounded-control border border-line bg-surface text-left transition hover:border-line-strong focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-focus/40"
              aria-label={`查看${label}：${item.name}`}
              onClick={() => setPreview(item)}
            >
              <span className="flex aspect-[16/10] items-center justify-center overflow-hidden bg-surface-muted">
                <img
                  src={item.url}
                  alt={`${label} ${item.name}`}
                  loading="lazy"
                  decoding="async"
                  referrerPolicy="no-referrer"
                  className="h-full w-full object-contain transition-transform duration-200 group-hover:scale-[1.02]"
                />
              </span>
              <span className="flex items-center justify-between gap-2 px-2 py-1.5">
                <span className="min-w-0 truncate text-[11px] font-medium text-ink-2">
                  {label}
                </span>
                <span className="flex shrink-0 items-center gap-1 text-[10px] text-ink-3">
                  {formatBytes(item.bytes)}
                  <Maximize2 size={10} aria-hidden="true" />
                </span>
              </span>
            </button>
          );
        })}
      </div>

      {expected ? (
        <p className="mt-2 truncate text-[11px] text-ink-3" title={expected}>
          预期：{expected}
        </p>
      ) : null}
      {partial ? (
        <p className="mt-2 text-[11px] leading-5 text-warning">
          已捕获图片，清单待补
          {evidence!.missing?.length
            ? `：${evidence!.missing.slice(0, 3).join("、")}${
                evidence!.missing.length > 3 ? " 等" : ""
              }`
            : "。"}
        </p>
      ) : null}
      {evidence?.review_status || evidence?.vision_supported ? (
        <p className="mt-1 text-[11px] text-ink-3">
          审阅：{reviewStatusLabel(evidence?.review_status)} · 识图：
          {visionLabel(evidence?.vision_supported)}
        </p>
      ) : null}
      {evidence?.blocker ? (
        <p className="mt-2 text-[11px] leading-5 text-warning">
          视觉证据阻断：{evidence.blocker}
        </p>
      ) : null}

      <VisualImageDialog item={preview} onClose={() => setPreview(null)} />
    </div>
  );
}
