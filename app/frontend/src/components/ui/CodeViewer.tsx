import { useEffect, useMemo, useRef, useState, type CSSProperties } from "react";
import {
  AlignLeft,
  Braces,
  Check,
  Copy,
  FileCode2,
  MoreHorizontal,
  Palette,
  Search,
  WrapText,
} from "lucide-react";
import { cn } from "../../lib/cn";
import { setCodeTheme, useCodeTheme } from "../../lib/codeTheme";
import { useMediaQuery } from "../../lib/useMediaQuery";
import { RowActionsMenu, type RowActionItem } from "./DropdownMenu";
import type { ReadOnlyEditorHandle } from "./codeMirrorRuntime";
import { formatCode } from "./formatCode";

export type CodeLanguage = "json" | "yaml" | "text" | "html";

// The rule-source API rejects files above 512 KiB, so every valid rule uses the
// editor. The guard only protects attribute payloads or future callers that
// bypass that limit.
const MAX_EDITOR_CHARS = 512 * 1024;

interface CodeViewerProps {
  code: string;
  language: CodeLanguage;
  fileName: string;
  badge?: string;
  meta?: string;
  ariaLabel: string;
  className?: string;
  maxHeight?: string;
  /**
   * Fill the parent height instead of stopping at `maxHeight`. Used by modal
   * shells whose height is fixed, so content stages never resize the dialog.
   */
  fill?: boolean;
  /** Start with line wrapping on; wide rule notes otherwise need horizontal scrolling. */
  defaultWrap?: boolean;
}

function normalizeCode(code: string) {
  return code.replace(/\r\n?/g, "\n");
}

/* eslint-disable jsx-a11y/no-noninteractive-tabindex -- scrollable code needs a tab stop for keyboard users. */
function PlainCode({
  lines,
  wrap,
  ariaLabel,
  large,
  fill = false,
}: {
  lines: string[];
  wrap: boolean;
  ariaLabel: string;
  large: boolean;
  fill?: boolean;
}) {
  // The fallback sits in the same grid cell as the editor so switching between
  // them never adds or removes height while the modal is animating open.
  if (large) {
    return (
      <pre
        tabIndex={0}
        aria-label={`${ariaLabel}（纯文本）`}
        className={cn(
          "code-viewer-plain overflow-auto px-3 py-2 font-mono text-[12px] leading-5",
          fill ? "h-full" : "min-h-32",
          wrap ? "whitespace-pre-wrap break-words" : "whitespace-pre",
        )}
        style={{
          maxHeight: fill ? "none" : "var(--code-viewer-max-height, 42vh)",
          tabSize: 2,
        }}
      >
        {lines.join("\n")}
      </pre>
    );
  }

  const gutter = `${Math.max(2, String(lines.length).length) + 1}ch`;
  const lineStyle = { gridTemplateColumns: `${gutter} minmax(0, 1fr)` };

  return (
    <div
      tabIndex={0}
      aria-label={`${ariaLabel}（纯文本）`}
      className={cn(
        "code-viewer-plain overflow-auto focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent/40",
        fill ? "h-full" : "min-h-32",
      )}
      style={{ maxHeight: fill ? "none" : "var(--code-viewer-max-height, 42vh)" }}
    >
      <div className={cn("py-2", wrap ? "w-full" : "min-w-max")}>
        {lines.map((line, index) => (
          <div key={index} className="grid" style={lineStyle}>
            <span
              className="code-viewer-gutter sticky left-0 z-10 select-none border-r px-2 text-right font-mono text-[11px] leading-5 tabular"
              aria-hidden="true"
            >
              {index + 1}
            </span>
            <code
              className={cn(
                "block px-3 font-mono text-[12px] leading-5",
                wrap ? "whitespace-pre-wrap break-words" : "whitespace-pre",
              )}
              style={{ tabSize: 2 }}
            >
              {line || "\u00a0"}
            </code>
          </div>
        ))}
      </div>
    </div>
  );
}
/* eslint-enable jsx-a11y/no-noninteractive-tabindex */

/**
 * Read-only source viewer shared by attribute JSON and rule YAML. CodeMirror is
 * loaded only when this component mounts, and the plain-text fallback keeps the
 * content readable and copyable while the editor chunk loads or if it fails.
 */
export function CodeViewer({
  code,
  language,
  fileName,
  badge = language.toUpperCase(),
  meta,
  ariaLabel,
  className,
  maxHeight = "42vh",
  fill = false,
  defaultWrap = false,
}: CodeViewerProps) {
  const safeCode = typeof code === "string" ? code : "";
  const normalized = useMemo(() => normalizeCode(safeCode), [safeCode]);
  const format = useMemo(
    () => formatCode(normalized, language),
    [language, normalized],
  );
  const [formatted, setFormatted] = useState(true);
  const isYaml = language === "yaml";
  const [yamlFormat, setYamlFormat] = useState<{
    source: string;
    code: string | null;
  } | null>(null);

  useEffect(() => {
    if (!isYaml) return;
    let cancelled = false;
    void import("./formatYaml")
      .then(({ formatYaml }) => {
        if (!cancelled) {
          setYamlFormat({ source: normalized, code: formatYaml(normalized) });
        }
      })
      .catch(() => {
        if (!cancelled) {
          setYamlFormat({ source: normalized, code: null });
        }
      });
    return () => {
      cancelled = true;
    };
  }, [isYaml, normalized]);

  const yamlResult = isYaml && yamlFormat?.source === normalized ? yamlFormat : null;
  const canFormat = isYaml ? Boolean(yamlResult?.code) : format !== null;
  // YAML beautification is an async chunk import. Inside a fixed-height modal
  // shell (`fill`) the first paint waits for it, so the reader never swaps raw
  // source for the beautified text after the dialog opened. Inline viewers keep
  // showing the source immediately because their height follows the content.
  const formatPending = fill && isYaml && formatted && yamlResult === null;
  const formattedCode = isYaml ? (yamlResult?.code ?? null) : format;
  const displayCode = formatPending
    ? ""
    : formatted && formattedCode
      ? formattedCode
      : normalized;
  const showingFormatted = Boolean(formatted && formattedCode);
  const lines = useMemo(() => displayCode.split("\n"), [displayCode]);
  const isLarge = displayCode.length > MAX_EDITOR_CHARS;
  const theme = useCodeTheme();
  const themeLabel = theme === "light" ? "阅读浅色" : "深色高对比";
  const nextTheme = theme === "light" ? "contrast" : "light";
  const compactToolbar = useMediaQuery("(max-width: 639px)");

  const hostRef = useRef<HTMLDivElement | null>(null);
  const handleRef = useRef<ReadOnlyEditorHandle | null>(null);
  const codeRef = useRef(displayCode);
  const languageRef = useRef(language);
  const wrapRef = useRef(defaultWrap);
  const [ready, setReady] = useState(false);
  const [loadError, setLoadError] = useState(false);
  const [wrap, setWrap] = useState(defaultWrap);
  const [copyState, setCopyState] = useState<"idle" | "copied" | "failed">("idle");
  const timer = useRef<number | null>(null);
  const Icon = language === "json" ? Braces : FileCode2;

  useEffect(() => {
    codeRef.current = displayCode;
    if (!isLarge) handleRef.current?.setDoc(displayCode);
  }, [displayCode, isLarge]);

  useEffect(() => {
    languageRef.current = language;
    handleRef.current?.setLanguage(language);
  }, [language]);

  useEffect(() => {
    wrapRef.current = wrap;
    handleRef.current?.setWrap(wrap);
  }, [wrap]);

  useEffect(() => {
    if (isLarge) {
      handleRef.current?.destroy();
      handleRef.current = null;
      // Switching to the plain-text fallback must reset the loading state.
      // eslint-disable-next-line react-hooks/set-state-in-effect
      setReady(false);
      return;
    }

    let cancelled = false;
    // Reset before mounting a fresh editor or retrying after an import error.
    setReady(false);
    setLoadError(false);

    void import("./codeMirrorRuntime")
      .then(async ({ mountReadOnlyEditor }) => {
        if (cancelled || !hostRef.current) return;
        const htmlExtension =
          languageRef.current === "html"
            ? (await import("./codeMirrorHtml")).html()
            : undefined;
        if (cancelled || !hostRef.current) return;
        const handle = mountReadOnlyEditor({
          parent: hostRef.current,
          doc: codeRef.current,
          language: languageRef.current,
          wrap: wrapRef.current,
          ariaLabel,
          languageExtension: htmlExtension,
        });
        handleRef.current = handle;
        setReady(true);
      })
      .catch(() => {
        if (!cancelled) setLoadError(true);
      });

    return () => {
      cancelled = true;
      handleRef.current?.destroy();
      handleRef.current = null;
    };
  }, [ariaLabel, isLarge]);

  useEffect(
    () => () => {
      if (timer.current !== null) window.clearTimeout(timer.current);
    },
    [],
  );

  async function copyCode() {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(displayCode);
      } else {
        const textarea = document.createElement("textarea");
        textarea.value = displayCode;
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

  // While the beautified YAML is still loading in a fixed-height shell there is
  // no content worth painting; the placeholder below carries that state instead.
  const showFallback = isLarge || loadError || (!ready && !formatPending);
  const statusLabel = `${badge} · 只读${
    canFormat ? ` · ${showingFormatted ? "美化视图" : "源码"}` : ""
  }`;
  const viewerStyle = {
    "--code-viewer-max-height": fill ? "none" : maxHeight,
  } as CSSProperties;
  function openSearchPanel() {
    handleRef.current?.openSearch();
  }
  const moreItems: RowActionItem[] = [];
  if (canFormat || formatPending) {
    moreItems.push({
      key: "format",
      label: formatted ? "查看源码" : "查看美化视图",
      icon: <AlignLeft size={14} aria-hidden="true" />,
      disabled: formatPending,
      onSelect: () => setFormatted((value) => !value),
    });
  }
  moreItems.push(
    {
      key: "theme",
      label: theme === "light" ? "切换到深色高对比" : "切换到阅读浅色",
      icon: <Palette size={14} aria-hidden="true" />,
      hint: theme === "contrast" ? "已开启" : undefined,
      onSelect: () => setCodeTheme(nextTheme),
    },
    // The callback is invoked by the menu after render; it does not read the
    // ref while this object is being built.
    // eslint-disable-next-line react-hooks/refs
    {
      key: "find",
      label: "查找",
      icon: <Search size={14} aria-hidden="true" />,
      disabled: !ready || isLarge,
      onSelect: openSearchPanel,
    },
    {
      key: "wrap",
      label: "自动换行",
      icon: <WrapText size={14} aria-hidden="true" />,
      hint: wrap ? "已开启" : undefined,
      onSelect: () => setWrap((current) => !current),
    },
  );

  return (
    <div
      style={viewerStyle}
      data-code-theme={theme}
      data-fill={fill ? "true" : undefined}
      className={cn(
        "code-viewer min-w-0 overflow-hidden rounded-panel border border-line bg-surface",
        fill ? "flex min-h-0 flex-1 flex-col" : "block",
        className,
      )}
    >
      <div
        className={cn(
          "flex min-w-0 flex-wrap items-center gap-2 border-b border-line bg-surface-muted px-3 py-2",
          fill && "shrink-0",
        )}
      >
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
          {compactToolbar ? (
            <>
              <button
                type="button"
                className="flex h-10 w-10 items-center justify-center rounded-control text-ink-2 hover:bg-surface hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40"
                aria-label="复制"
                title="复制"
                onClick={() => void copyCode()}
              >
                {copyState === "copied" ? (
                  <Check className="text-success" size={14} aria-hidden="true" />
                ) : (
                  <Copy size={14} aria-hidden="true" />
                )}
              </button>
              <RowActionsMenu
                label="更多源码操作"
                groups={[moreItems]}
                trigger={
                  <button
                    type="button"
                    className="flex h-10 w-10 items-center justify-center rounded-control text-ink-2 hover:bg-surface hover:text-ink data-[state=open]:bg-surface data-[state=open]:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40"
                    aria-label="更多源码操作"
                    title="更多源码操作"
                  >
                    <MoreHorizontal size={16} aria-hidden="true" />
                  </button>
                }
              />
            </>
          ) : (
            <>
              {canFormat || formatPending ? (
                <button
                  type="button"
                  className={cn(
                    "flex h-7 items-center justify-center gap-1 rounded-control px-2 text-[11px] text-ink-2 hover:bg-surface hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40 disabled:cursor-progress disabled:opacity-60",
                    formatted && "bg-surface text-accent",
                  )}
                  aria-label={formatted ? "当前显示美化视图" : "当前显示源码"}
                  aria-pressed={formatted}
                  disabled={formatPending}
                  title={
                    formatPending
                      ? "正在准备美化视图…"
                      : formatted
                        ? "查看源码（实际保存内容）"
                        : "查看美化视图（仅显示，不改源文件）"
                  }
                  onClick={() => setFormatted((value) => !value)}
                >
                  <AlignLeft size={14} aria-hidden="true" />
                  {formatted ? "美化" : "源码"}
                </button>
              ) : null}
              <button
                type="button"
                className={cn(
                  "flex h-7 min-w-7 items-center justify-center rounded-control px-1.5 text-ink-2 hover:bg-surface hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40",
                  theme === "contrast" && "bg-surface text-accent",
                )}
                aria-label={`切换代码高亮主题（当前：${themeLabel}）`}
                aria-pressed={theme === "contrast"}
                title={`代码高亮主题：${themeLabel}；点击切换`}
                onClick={() => setCodeTheme(nextTheme)}
              >
                <Palette size={14} aria-hidden="true" />
              </button>
              <button
                type="button"
                className="flex h-7 min-w-7 items-center justify-center rounded-control px-1.5 text-ink-2 hover:bg-surface hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40 disabled:cursor-not-allowed disabled:opacity-40"
                aria-label="在当前源码中查找"
                title="查找（Ctrl+F）"
                disabled={!ready || isLarge}
                onClick={openSearchPanel}
              >
                <Search size={14} aria-hidden="true" />
              </button>
              <button
                type="button"
                className={cn(
                  "flex h-7 min-w-7 items-center justify-center gap-1 rounded-control px-1.5 text-[11px] text-ink-2 hover:bg-surface hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40",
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
                className="flex h-7 items-center gap-1 rounded-control px-2 text-[11px] font-medium text-ink-2 hover:bg-surface hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40"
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
            </>
          )}
          <span className="sr-only" role="status">
            {copyState === "copied"
              ? `${badge} 已复制`
              : copyState === "failed"
                ? "复制失败，请手动选择文本"
                : ""}
          </span>
        </div>
      </div>

      {isLarge || loadError ? (
        <p className="border-b border-line bg-warning-soft/40 px-3 py-1.5 text-[11px] leading-4 text-ink-2">
          {isLarge
            ? "内容较大，已切换为纯文本显示；复制和换行仍可用。"
            : "源码视图加载失败，已显示纯文本；复制仍可用。"}
        </p>
      ) : null}

      <div
        role="region"
        aria-label={ariaLabel}
        aria-busy={formatPending || (!ready && !isLarge && !loadError)}
        className={cn(
          "code-viewer-surface relative overflow-hidden focus-within:ring-2 focus-within:ring-inset focus-within:ring-accent/40",
          // `fill` keeps the reader pinned to the modal body height. The
          // fallback and the editor share this one grid cell, so the stage
          // switch replaces content without changing the dialog's size.
          fill && "grid min-h-0 flex-1 grid-rows-1",
        )}
      >
        {!isLarge ? (
          <div
            ref={hostRef}
            className={cn(fill && "col-start-1 row-start-1 min-h-0")}
          />
        ) : null}
        {showFallback ? (
          <div className={cn(fill && "col-start-1 row-start-1 min-h-0")}>
            <PlainCode
              lines={lines}
              wrap={wrap}
              ariaLabel={ariaLabel}
              large={isLarge}
              fill={fill}
            />
          </div>
        ) : null}
        {formatPending ? (
          <p
            className={cn(
              "px-3 py-3 text-[11px] leading-5 text-ink-3",
              fill && "pointer-events-none absolute inset-x-0 top-0",
            )}
          >
            正在准备美化视图…
          </p>
        ) : null}
      </div>

      <div
        className={cn(
          "flex flex-wrap items-center justify-between gap-2 border-t border-line bg-surface-muted px-3 py-1.5 text-[10.5px] text-ink-3",
          fill && "shrink-0",
        )}
      >
        <span>{statusLabel}</span>
        <span className="tabular">
          {meta ? `${meta} · ` : ""}
          {formatPending ? "格式化中…" : `${lines.length} 行`}
        </span>
      </div>
    </div>
  );
}
