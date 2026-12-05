import { useId, useMemo, useState, type KeyboardEvent, type ReactNode } from "react";
import type {
  BuildAttributeAudit as AttributeAudit,
  BuildVisualEvidence as VisualEvidence,
} from "../../lib/api";
import { cn } from "../../lib/cn";
import { BuildAttributeAudit } from "./BuildAttributeAudit";
import { BuildVisualEvidence } from "./BuildVisualEvidence";

type AgentActivityTab = "timeline" | "attributes" | "visual";

const TAB_LABELS: Record<AgentActivityTab, string> = {
  timeline: "时间线",
  attributes: "属性审阅",
  visual: "视觉证据",
};

export interface AgentActivityTabsProps {
  timeline: ReactNode;
  attributeAudit?: AttributeAudit | null;
  visualEvidence?: VisualEvidence | null;
}

function hasAttributeAudit(audit?: AttributeAudit | null): boolean {
  if (!audit) return false;
  const groups = audit.groups ?? [];
  return groups.length > 0 || audit.status !== "complete";
}

function hasVisualEvidence(evidence?: VisualEvidence | null): boolean {
  if (!evidence) return false;
  return (evidence.items?.length ?? 0) > 0 || Boolean(evidence.blocker);
}

/**
 * Keeps the Agent timeline and its review evidence on one page without stacking
 * both evidence sections below the conversation. The timeline stays mounted
 * while another tab is active so scroll position and live updates survive.
 */
export function AgentActivityTabs({
  timeline,
  attributeAudit,
  visualEvidence,
}: AgentActivityTabsProps) {
  const [requested, setRequested] = useState<AgentActivityTab>("timeline");
  const baseId = useId();
  const showAttributes = hasAttributeAudit(attributeAudit);
  const showVisual = hasVisualEvidence(visualEvidence);
  const tabs = useMemo(() => {
    const items: AgentActivityTab[] = ["timeline"];
    if (showAttributes) items.push("attributes");
    if (showVisual) items.push("visual");
    return items;
  }, [showAttributes, showVisual]);
  const attributeCount = attributeAudit?.groups?.length ?? 0;
  const visualCount = visualEvidence?.items?.length ?? 0;
  const active = tabs.includes(requested) ? requested : "timeline";

  if (tabs.length === 1) return <>{timeline}</>;

  function selectTab(tab: AgentActivityTab) {
    setRequested(tab);
  }

  function handleKeyDown(
    event: KeyboardEvent<HTMLButtonElement>,
    tab: AgentActivityTab,
  ) {
    const index = tabs.indexOf(tab);
    let next: AgentActivityTab | undefined;
    if (event.key === "ArrowRight") {
      next = tabs[(index + 1) % tabs.length];
    } else if (event.key === "ArrowLeft") {
      next = tabs[(index - 1 + tabs.length) % tabs.length];
    } else if (event.key === "Home") {
      next = tabs[0];
    } else if (event.key === "End") {
      next = tabs[tabs.length - 1];
    }
    if (!next) return;
    event.preventDefault();
    setRequested(next);
    document.getElementById(`${baseId}-tab-${next}`)?.focus();
  }

  function countFor(tab: AgentActivityTab): number | null {
    if (tab === "attributes" && attributeCount > 0) return attributeCount;
    if (tab === "visual" && visualCount > 0) return visualCount;
    return null;
  }

  return (
    <div className="space-y-3">
      <div
        className="flex gap-1 overflow-x-auto border-b border-line"
        role="tablist"
        aria-label="Agent 活动内容"
      >
        {tabs.map((tab) => {
          const selected = active === tab;
          const count = countFor(tab);
          return (
            <button
              key={tab}
              id={`${baseId}-tab-${tab}`}
              type="button"
              role="tab"
              aria-selected={selected}
              aria-controls={`${baseId}-panel-${tab}`}
              tabIndex={selected ? 0 : -1}
              className={cn(
                "flex shrink-0 items-center gap-1.5 border-b-2 px-3 py-2 text-xs font-semibold transition-colors",
                selected
                  ? "border-accent text-accent"
                  : "border-transparent text-ink-2 hover:text-ink",
              )}
              onClick={() => selectTab(tab)}
              onKeyDown={(event) => handleKeyDown(event, tab)}
            >
              {TAB_LABELS[tab]}
              {count !== null ? (
                <span
                  aria-hidden="true"
                  className="rounded-full bg-surface-sunken px-1.5 text-[10px] leading-[18px] text-ink-3"
                >
                  {count}
                </span>
              ) : null}
            </button>
          );
        })}
      </div>

      <section
        id={`${baseId}-panel-timeline`}
        role="tabpanel"
        aria-labelledby={`${baseId}-tab-timeline`}
        tabIndex={0}
        hidden={active !== "timeline"}
      >
        {timeline}
      </section>

      {showAttributes ? (
        <section
          id={`${baseId}-panel-attributes`}
          role="tabpanel"
          aria-labelledby={`${baseId}-tab-attributes`}
          tabIndex={0}
          hidden={active !== "attributes"}
          className="space-y-2"
        >
          <p className="px-1 text-xs leading-5 text-ink-3">
            Agent 对页面可见属性组的分类与采集结果；缺失组会显示在这里。
          </p>
          <BuildAttributeAudit audit={attributeAudit} />
        </section>
      ) : null}

      {showVisual ? (
        <section
          id={`${baseId}-panel-visual`}
          role="tabpanel"
          aria-labelledby={`${baseId}-tab-visual`}
          tabIndex={0}
          hidden={active !== "visual"}
          className="space-y-2"
        >
          <p className="px-1 text-xs leading-5 text-ink-3">
            构建时保存的商品页截图和商品图；点击缩略图查看大图。
          </p>
          <BuildVisualEvidence evidence={visualEvidence} />
        </section>
      ) : null}
    </div>
  );
}
