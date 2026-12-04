import { Fragment, useEffect, useMemo, useRef, useState } from "react";
import { Check, Copy, FileCode2 } from "lucide-react";
import { Button } from "../../components/ui/Button";
import { cn } from "../../lib/cn";
import { CodeTokens, normalizeCodeLanguage, useHighlightedCode } from "./agentCode";

export function AgentCodeBlock({
  code,
  language,
  fileName,
  lineCount,
  additions,
  deletions,
  truncated = false,
  ariaLabel,
  className,
}: {
  code: string;
  language: string | null;
  fileName?: string;
  lineCount?: number;
  additions?: number;
  deletions?: number;
  truncated?: boolean;
  ariaLabel?: string;
  className?: string;
}) {
  const normalized = useMemo(() => code.replace(/\r\n?/g, "\n"), [code]);
  const lines = useMemo(() => normalized.split("\n"), [normalized]);
  const totalLines = lineCount ?? lines.length;
  const highlightLanguage = normalizeCodeLanguage(language);
  const highlighted = useHighlightedCode(normalized, highlightLanguage);
  const displayName = fileName?.split(/[\\/]/).pop() || fileName;
  const [copied, setCopied] = useState(false);
  const timer = useRef<number | null>(null);

  useEffect(
    () => () => {
      if (timer.current !== null) window.clearTimeout(timer.current);
    },
    [],
  );

  async function copyCode() {
    try {
      await navigator.clipboard.writeText(code);
      setCopied(true);
      if (timer.current !== null) window.clearTimeout(timer.current);
      timer.current = window.setTimeout(() => setCopied(false), 1800);
    } catch {
      setCopied(false);
    }
  }

  return (
    <div
      role="group"
      aria-label={
        ariaLabel ??
        `${displayName ?? "代码"}，共 ${totalLines} 行${
          truncated ? "，预览已截断" : ""
        }`
      }
      className={cn(
        "isolate overflow-hidden rounded-md border border-line bg-surface-muted",
        className,
      )}
    >
      <div className="flex min-w-0 flex-wrap items-center justify-between gap-2 border-b border-line bg-surface-muted px-3 py-1.5">
        <div className="flex min-w-0 items-center gap-2">
          {displayName ? (
            <FileCode2 size={13} className="shrink-0 text-ink-3" aria-hidden="true" />
          ) : null}
          <span
            className="min-w-0 truncate font-mono text-[11px] text-ink-2"
            title={fileName}
          >
            {displayName ?? language?.toUpperCase() ?? "代码"}
          </span>
          {additions != null ? (
            <span className="shrink-0 text-[10px] text-success">+{additions}</span>
          ) : null}
          {deletions != null ? (
            <span className="shrink-0 text-[10px] text-danger">−{deletions}</span>
          ) : null}
        </div>
        <div className="flex items-center gap-2">
          <span className="text-[10px] text-ink-3">
            {totalLines} 行{truncated ? "（已截断）" : ""}
          </span>
          <Button
            size="sm"
            variant="ghost"
            className="h-6 shrink-0 px-1.5 text-[10px] text-accent max-sm:h-10"
            aria-label={`复制 ${displayName ?? "代码"}`}
            onClick={() => void copyCode()}
          >
            {copied ? (
              <Check size={12} aria-hidden="true" />
            ) : (
              <Copy size={12} aria-hidden="true" />
            )}
            {copied ? "已复制" : "复制"}
          </Button>
        </div>
      </div>
      <div className="max-h-[360px] overflow-auto bg-surface">
        <div
          className="grid min-w-max font-mono text-[11px] leading-5"
          style={{ gridTemplateColumns: "max-content max-content" }}
        >
          {lines.map((line, index) => (
            <Fragment key={`${index}:${line}`}>
              <span
                aria-hidden="true"
                className="sticky left-0 z-10 min-w-7 select-none whitespace-nowrap bg-surface px-1 text-right text-[10px] text-ink-3/70"
              >
                {index + 1}
              </span>
              <span className="whitespace-pre px-2 text-ink-2">
                <CodeTokens tokens={highlighted?.tokens[index]} fallback={line} />
              </span>
            </Fragment>
          ))}
        </div>
      </div>
      {truncated ? (
        <p className="border-t border-line px-3 py-1 text-[10px] text-ink-3">
          代码预览已截断；完整内容未写入时间线。
        </p>
      ) : null}
    </div>
  );
}
