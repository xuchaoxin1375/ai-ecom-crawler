import { memo } from "react";
import { Streamdown } from "streamdown";
import { cjk } from "@streamdown/cjk";
import { stripAnsi } from "../../lib/format";

/**
 * Transcript Markdown for agent output.
 *
 * Streamdown is a streaming-oriented drop-in replacement for react-markdown.
 * It completes unterminated Markdown while tokens arrive and ships GFM
 * tables, task lists, code-block controls, link hardening and CJK line-break
 * handling.  Keep the renderer behind this wrapper so the rest of the
 * timeline does not depend on the Markdown library.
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
  return (
    <Streamdown
      className={compact ? "agent-markdown agent-markdown-compact" : "agent-markdown"}
      mode={live ? "streaming" : "static"}
      isAnimating={live}
      plugins={{ cjk }}
      tableMaxHeight={280}
      codeBlockMaxHeight={320}
      lineNumbers={false}
      linkSafety={{ enabled: true }}
    >
      {stripAnsi(text)}
    </Streamdown>
  );
});
