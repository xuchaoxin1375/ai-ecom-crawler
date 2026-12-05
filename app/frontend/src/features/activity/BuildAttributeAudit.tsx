import { Tags } from "lucide-react";
import type {
  BuildAttributeAudit as AttributeAudit,
  BuildAttributeGroup,
} from "../../lib/api";
import { Badge } from "../../components/ui/Badge";

function statusTone(status: string): "neutral" | "info" | "warning" | "danger" {
  if (status === "complete") return "info";
  if (status === "missing") return "danger";
  if (status === "partial" || status === "unknown") return "warning";
  return "neutral";
}

function statusLabel(status: string): string {
  if (status === "complete") return "完整";
  if (status === "partial") return "部分";
  if (status === "missing") return "缺失";
  if (status === "not_applicable") return "不适用";
  if (status === "excluded") return "已排除";
  return status || "未知";
}

function kindLabel(kind: string): string {
  if (kind === "option") return "可购买选项";
  if (kind === "product_spec") return "产品规格";
  if (kind === "variant_spec") return "变体规格";
  if (kind === "excluded") return "已排除";
  return kind || "未分类";
}

function valueSummary(group: BuildAttributeGroup): string {
  const visible = group.values ?? [];
  const extracted = group.extracted_values ?? [];
  if (!visible.length && !extracted.length) return "—";
  const actual = extracted.length ? extracted.join(" / ") : "未采集";
  return `${visible.join(" / ") || "—"} → ${actual}`;
}

export function BuildAttributeAudit({ audit }: { audit?: AttributeAudit | null }) {
  if (!audit) return null;
  const groups = audit.groups ?? [];
  if (!groups.length && audit.status === "complete") return null;
  const expected = audit.category_profile?.expected ?? [];

  return (
    <div className="mt-1 rounded-control border border-line bg-surface-muted/40 px-3 py-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Tags size={14} className="text-ink-3" aria-hidden="true" />
          <h3 className="text-xs font-semibold text-ink-2">属性审阅</h3>
          <Badge tone={statusTone(audit.status)} dot={false}>
            {statusLabel(audit.status)}
          </Badge>
        </div>
        {audit.category_profile?.key ? (
          <span className="text-[10px] text-ink-3">
            品类：{audit.category_profile.key}
          </span>
        ) : null}
      </div>

      {groups.length ? (
        <ul className="mt-2 space-y-1.5">
          {groups.map((group, index) => (
            <li
              key={`${group.label}-${index}`}
              className="rounded-control border border-line/70 bg-surface px-2.5 py-2"
            >
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="text-[11px] font-medium text-ink-2">
                  {group.label || "未命名组"}
                </span>
                <Badge tone="neutral" dot={false}>
                  {kindLabel(group.kind)}
                </Badge>
                <Badge tone={statusTone(group.status)} dot={false}>
                  {statusLabel(group.status)}
                </Badge>
              </div>
              <p className="mt-1 break-words text-[11px] leading-5 text-ink-3">
                {valueSummary(group)}
              </p>
              {group.note ? (
                <p className="mt-0.5 break-words text-[10px] leading-4 text-ink-3">
                  {group.note}
                </p>
              ) : null}
            </li>
          ))}
        </ul>
      ) : (
        <p className="mt-2 text-[11px] leading-5 text-warning">
          还没有属性审阅证据。Agent 应在 `out/evidence/attributes.json` 中记录可见组。
        </p>
      )}

      {expected.length ? (
        <p className="mt-2 break-words text-[10px] leading-4 text-ink-3">
          品类检查项：{expected.join(" / ")}
          {audit.category_profile?.missing?.length
            ? ` · 未覆盖：${audit.category_profile.missing.join(" / ")}`
            : ""}
        </p>
      ) : null}
    </div>
  );
}
