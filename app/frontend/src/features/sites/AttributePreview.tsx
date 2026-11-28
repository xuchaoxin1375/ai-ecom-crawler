import { useId, useMemo } from "react";
import { JsonCodeViewer } from "../../components/ui/JsonCodeViewer";
import { attributeValueCount, parseAttributeGroups } from "./attributes";

interface AttributePreviewProps {
  attributes: string;
  className?: string;
}

/**
 * The attribute value has two equivalent presentations: grouped values for
 * scanning and the canonical JSON array for copying into other tools. Both are
 * visible at once so users do not have to switch modes to check the shape.
 */
export function AttributePreview({ attributes, className }: AttributePreviewProps) {
  const groups = useMemo(() => parseAttributeGroups(attributes), [attributes]);
  const valueCount = attributeValueCount(groups);
  const raw = attributes.trim();
  const headingId = useId();

  return (
    <div className={className ? `space-y-4 ${className}` : "space-y-4"}>
      <section aria-labelledby={headingId}>
        <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
          <h3 id={headingId} className="text-sm font-semibold text-ink">
            结构化属性
          </h3>
          <span className="text-[11px] text-ink-3 tabular">
            {groups.length} 组 · {valueCount} 个值
          </span>
        </div>
        {groups.length ? (
          <dl className="divide-y divide-line overflow-hidden rounded-panel border border-line bg-surface">
            {groups.map((group, groupIndex) => (
              <div
                key={`${group.name}-${groupIndex}`}
                className="grid gap-1 px-3 py-2.5 sm:grid-cols-[minmax(7rem,0.3fr)_minmax(0,1fr)] sm:gap-4"
              >
                <dt className="break-words text-xs font-medium text-ink">
                  {group.name}
                </dt>
                <dd className="flex min-w-0 flex-wrap gap-1.5">
                  {group.values.map((value, valueIndex) => (
                    <span
                      key={`${value}-${valueIndex}`}
                      className="max-w-full break-words rounded-control border border-line bg-surface-muted px-2 py-0.5 text-[11px] leading-5 text-ink-2"
                    >
                      {value}
                    </span>
                  ))}
                </dd>
              </div>
            ))}
          </dl>
        ) : raw ? (
          <div className="space-y-2 rounded-panel border border-line bg-surface-muted px-3 py-3">
            <p className="text-xs text-ink-2">
              属性串无法解析为分组；请检查原始值是否包含未转义的
              <code className="mx-1 font-mono">#</code>、
              <code className="mx-1 font-mono">|</code> 或{" "}
              <code className="mx-1 font-mono">~</code>。
            </p>
            <pre className="max-h-40 overflow-auto whitespace-pre-wrap break-all rounded-control border border-line bg-surface px-2.5 py-2 font-mono text-[11px] leading-5 text-ink-2">
              {raw}
            </pre>
          </div>
        ) : (
          <p className="rounded-panel border border-line bg-surface-muted px-3 py-3 text-xs text-ink-3">
            这个商品没有属性值。
          </p>
        )}
      </section>

      <JsonCodeViewer
        value={groups}
        fileName="attributes.json"
        meta={`${groups.length} 组 · ${valueCount} 个值`}
        ariaLabel="属性 JSON 代码"
      />
    </div>
  );
}
