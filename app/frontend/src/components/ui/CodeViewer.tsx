import { useEffect, useMemo, useRef, useState } from "react";
import Prism from "prismjs";
import "prismjs/components/prism-json";
import "prismjs/components/prism-yaml";
import { Braces, Check, Copy, FileCode2, WrapText } from "lucide-react";
import { cn } from "../../lib/cn";

// Only highlight the strings passed to Prism, never scan the whole document
// looking for `language-*` code blocks.
Prism.manual = true;

export type CodeLanguage = "json" | "yaml";

interface CodeViewerProps {
  code: string;
  language: CodeLanguage;
  fileName: string;
  badge?: string;
  meta?: string;
  ariaLabel: string;
  className?: string;
}

/**
 * Read-only source viewer used by attribute previews and rule YAML. Prism
 * supplies token markup; one grid row per logical line keeps the gutter
 * aligned even when wrapping is enabled.
 */
export function CodeViewer({
  code,
  language,
  fileName,
  badge = language.toUpperCase(),
  meta,
  ariaLabel,
  className,
}: CodeViewerProps) {
  const safeCode = typeof code === "string" ? code : "";
  const lines = useMemo(() => safeCode.split("\n"), [safeCode]);
  const highlighted = useMemo(() => {
    const grammar = Prism.languages[language] ?? Prism.languages.plain;
    return lines.map((line) => Prism.highlight(line, grammar, language));
  }, [language, lines]);
  const [wrap, setWrap] = useState(false);
  const [copyState, setCopyState] = useState<"idle" | "copied" | "failed">("idle");
  const timer = useRef<number | null>(null);
  const gutter = `${Math.max(2, String(lines.length).length) + 1}ch`;
  const lineStyle = { gridTemplateColumns: `${gutter} minmax(0, 1fr)` };
  const Icon = language === "json" ? Braces : FileCode2;

  useEffect(
    () => () => {
      if (timer.current !== null) window.clearTimeout(timer.current);
    },
    [],
  );

  async function copyCode() {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(safeCode);
      } else {
        const textarea = document.createElement("textarea");
        textarea.value = safeCode;
        textarea.style.position = "fixed";
        textarea.style.opacity = "0";
        document.body.appendChild(textarea);
        textarea.select();
        const copied = document.execCommand("copy");
        textarea.remove();
        if (!copied) throw new Error("浏览器拒绝复制");
      }
      setCopyState("copied");
    } catch {
      setCopyState("failed");
    }
    if (timer.current !== null) window.clearTimeout(timer.current);
    timer.current = window.setTimeout(() => setCopyState("idle"), 1800);
  }

  return (
    <div
      className={cn(
        "code-viewer min-w-0 overflow-hidden rounded-panel border border-line bg-surface",
        className,
      )}
    >
      <div className="flex min-w-0 flex-wrap items-center gap-2 border-b border-line bg-surface-muted px-3 py-2">
        <div className="flex min-w-0 items-center gap-1.5">
          <Icon className="shrink-0 text-ink-3" size={14} aria-hidden="true" />
          <span className="truncate font-mono text-[11px] font-semibold text-ink">
            {fileName}
          </span>
          <span className="shrink-0 rounded border border-accent/25 bg-accent-soft px-1.5 py-0.5 text-[10px] font-semibold text-accent">
            {badge}
          </span>
          <span className="shrink-0 rounded border border-line px-1.5 py-0.5 text-[10px] text-ink-3">
            只读
          </span>
        </div>
        <div className="ml-auto flex shrink-0 items-center gap-1">
          <button
            type="button"
            className={cn(
              "flex h-7 min-w-7 items-center justify-center gap-1 rounded-control px-1.5 text-[11px] text-ink-2 hover:bg-surface hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40 max-sm:h-10",
              wrap && "bg-surface text-accent",
            )}
            aria-label="自动换行"
            aria-pressed={wrap}
            title={wrap ? "关闭自动换行" : "自动换行"}
            onClick={() => setWrap((current) => !current)}
          >
            <WrapText size={14} aria-hidden="true" />
          </button>
          <button
            type="button"
            className="flex h-7 items-center gap-1 rounded-control px-2 text-[11px] font-medium text-ink-2 hover:bg-surface hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40 max-sm:h-10"
            onClick={() => void copyCode()}
          >
            {copyState === "copied" ? (
              <Check className="text-success" size={14} aria-hidden="true" />
            ) : (
              <Copy size={14} aria-hidden="true" />
            )}
            {copyState === "copied"
              ? "已复制"
              : copyState === "failed"
                ? "复制失败"
                : "复制"}
          </button>
          <span className="sr-only" role="status">
            {copyState === "copied"
              ? `${badge} 已复制`
              : copyState === "failed"
                ? "复制失败，请手动选择文本"
                : ""}
          </span>
        </div>
      </div>

      {/* Scrollable code regions need a tab stop so keyboard users can scroll. */}
      {/* eslint-disable jsx-a11y/no-noninteractive-tabindex */}
      <div
        role="region"
        aria-label={ariaLabel}
        tabIndex={0}
        className="max-h-[42vh] min-h-32 overflow-auto bg-surface focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent/40"
      >
        <div className={cn("py-2", wrap ? "w-full" : "min-w-max")}>
          {lines.map((_line, index) => (
            <div key={index} className="grid" style={lineStyle}>
              <span
                className="sticky left-0 z-10 select-none border-r border-line bg-surface-muted px-2 text-right font-mono text-[11px] leading-5 text-ink-3 tabular"
                aria-hidden="true"
              >
                {index + 1}
              </span>
              <code
                className={cn(
                  "block px-3 font-mono text-[12px] leading-5 text-ink-2",
                  wrap ? "whitespace-pre-wrap break-words" : "whitespace-pre",
                )}
                style={{ tabSize: 2 }}
                dangerouslySetInnerHTML={{ __html: highlighted[index] || "&nbsp;" }}
              />
            </div>
          ))}
        </div>
      </div>
      {/* eslint-enable jsx-a11y/no-noninteractive-tabindex */}

      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line bg-surface-muted px-3 py-1.5 text-[10.5px] text-ink-3">
        <span>{badge} · 只读</span>
        <span className="tabular">
          {meta ? `${meta} · ` : ""}
          {lines.length} 行
        </span>
      </div>
    </div>
  );
}
