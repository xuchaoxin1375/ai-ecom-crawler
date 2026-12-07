import { useQuery } from "@tanstack/react-query";
import { FileCode2 } from "lucide-react";
import {
  getRuleVersionSource,
  getWorkbenchTaskRuleSource,
  type RuleSourceResponse,
} from "../../lib/api";
import { Badge } from "../../components/ui/Badge";
import { CodeViewer } from "../../components/ui/CodeViewer";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { InlineNotice } from "../../components/ui/InlineNotice";
import { cn } from "../../lib/cn";

interface RuleSourceViewerProps {
  nodeId?: string | null;
  ruleId?: string | null;
  ruleVersion?: string | null;
  title?: string;
  className?: string;
  /** Hide the inner heading when the surrounding dialog already shows the title. */
  showHeading?: boolean;
  /** Stretch the viewer to the container height instead of a fixed reading height. */
  fill?: boolean;
}

function sourceLabel(source: RuleSourceResponse): string {
  if (source.kind === "template") return "空模板";
  return source.kind === "candidate" ? "候选规则" : "当前规则";
}

function sourceTone(source: RuleSourceResponse) {
  if (source.kind === "template") return "info" as const;
  if (source.kind === "candidate") return "warning" as const;
  return "success" as const;
}

/**
 * Read-only rule YAML viewer. Uses the task endpoint when a task is known so
 * an unconfigured task can show its empty template; otherwise reads one rule
 * version for a build candidate.
 *
 * Every stage keeps the same outer height: the loading text, the error notice
 * and the code viewer all live in one flex column, so a modal that hosts this
 * viewer does not resize when the source request or the editor chunk resolves.
 */
export function RuleSourceViewer({
  nodeId,
  ruleId,
  ruleVersion,
  title = "规则源码",
  className,
  showHeading = true,
  fill = false,
}: RuleSourceViewerProps) {
  const versionSource = Boolean(ruleId && ruleVersion);
  const enabled = Boolean(nodeId || versionSource);
  const query = useQuery({
    queryKey: ["rule-source", nodeId ?? "", ruleId ?? "", ruleVersion ?? ""],
    queryFn: ({ signal }) =>
      versionSource
        ? getRuleVersionSource(ruleId!, ruleVersion!, signal)
        : getWorkbenchTaskRuleSource(nodeId!, signal),
    enabled,
  });
  const source = query.data;

  return (
    <section
      className={cn(fill && "flex min-h-0 flex-1 flex-col", className)}
      aria-label={title}
    >
      <div className="mb-2 flex flex-wrap items-center gap-2">
        {showHeading ? (
          <>
            <FileCode2 className="text-ink-3" size={15} aria-hidden="true" />
            <h2 className="text-sm font-semibold text-ink">{title}</h2>
          </>
        ) : null}
        {source ? (
          <Badge tone={sourceTone(source)} dot={false}>
            {sourceLabel(source)}
          </Badge>
        ) : null}
        {source && !source.empty ? (
          <span className="font-mono text-[10.5px] text-ink-3">
            {source.rule_id}@{source.rule_version}
          </span>
        ) : null}
        {source?.sha256 ? (
          <span className="font-mono text-[10.5px] text-ink-3" title={source.sha256}>
            sha256 {source.sha256.slice(0, 12)}
          </span>
        ) : null}
        {source?.sha256_matches === false ? (
          <Badge tone="warning" dot={false}>
            哈希不一致
          </Badge>
        ) : null}
      </div>

      {query.isLoading ? (
        <p
          className={cn(
            "px-1 py-3 text-xs text-ink-3",
            fill && "min-h-0 flex-1 overflow-y-auto",
          )}
        >
          正在读取规则源码…
        </p>
      ) : query.isError ? (
        <div className={cn(fill && "min-h-0 flex-1 overflow-y-auto")}>
          <ErrorNotice
            title="读取规则源码失败"
            message={
              query.error instanceof Error ? query.error.message : String(query.error)
            }
            compact
          />
        </div>
      ) : source ? (
        <div className={cn(fill && "flex min-h-0 flex-1 flex-col")}>
          {source.empty ? (
            <div className="mb-2">
              <InlineNotice tone="info" title="空采集任务模板">
                这是任务定义占位，不是可执行规则。接入构建后由 Agent 分析站点并填写。
              </InlineNotice>
            </div>
          ) : null}
          <CodeViewer
            code={source.content}
            language="yaml"
            fileName={
              source.empty
                ? "rule-template.yaml"
                : `${source.rule_id}-${source.rule_version}.yaml`
            }
            meta={source.status || undefined}
            ariaLabel={`${title} YAML`}
            fill={fill}
            defaultWrap={fill}
          />
        </div>
      ) : null}
    </section>
  );
}
