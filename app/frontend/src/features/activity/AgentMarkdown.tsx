import { memo, useMemo } from "react";
import { Streamdown } from "streamdown";
import { cjk } from "@streamdown/cjk";
import { stripAnsi } from "../../lib/format";
import { useCodePlugin } from "./agentCode";

const CODE_FENCE = /(^|\n)\s*(```|~~~)/;
const TRANSLATIONS = {
  copied: "已复制",
  copyCode: "复制代码",
  downloadFile: "下载文件",
};

/**
 * Transcript Markdown for agent output.
 *
 * Streamdown is a streaming-oriented drop-in replacement for react-markdown.
 * It completes unterminated Markdown while tokens arrive and ships GFM
 * tables, task lists, code-block controls, link hardening and CJK line-break
 * handling.  Keep the renderer behind this wrapper so the rest of the
 * timeline does not depend on the Markdown library.
 *
 * The Shiki plugin is loaded only when the text contains a code fence. Until
 * it arrives, fenced code shows its plain-text fallback with line numbers.
 */
export const AgentMarkdown = memo(function AgentMarkdown({
  text,
  live = false,
  compact = false,
}: {
  text: string;
  live?: boolean;
  compact?: boolean;
}) {
  const codePlugin = useCodePlugin(CODE_FENCE.test(text));
  const plugins = useMemo(
    () => (codePlugin ? { cjk, code: codePlugin } : { cjk }),
    [codePlugin],
  );

  return (
    <Streamdown
      className={compact ? "agent-markdown agent-markdown-compact" : "agent-markdown"}
      mode={live ? "streaming" : "static"}
      isAnimating={live}
      plugins={plugins}
      translations={TRANSLATIONS}
      tableMaxHeight={280}
      codeBlockMaxHeight={360}
      lineNumbers
      linkSafety={{ enabled: true }}
    >
      {stripAnsi(text)}
    </Streamdown>
  );
});
