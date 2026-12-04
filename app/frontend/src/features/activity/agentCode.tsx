import { useEffect, useState, useSyncExternalStore, type CSSProperties } from "react";
import type {
  BundledLanguage,
  CodeHighlighterPlugin,
  HighlightResult,
} from "streamdown";

export type CodeHighlight = HighlightResult;
export type CodeToken = HighlightResult["tokens"][number][number];

const LANGUAGE_BY_EXTENSION: Record<string, string> = {
  bash: "bash",
  css: "css",
  html: "html",
  htm: "html",
  js: "javascript",
  jsx: "jsx",
  json: "json",
  jsonc: "jsonc",
  md: "markdown",
  mjs: "javascript",
  py: "python",
  sh: "bash",
  sql: "sql",
  toml: "toml",
  ts: "typescript",
  tsx: "tsx",
  xml: "xml",
  yaml: "yaml",
  yml: "yaml",
};

const PLAIN_LANGUAGES = new Set(["", "text", "txt", "plaintext", "plain"]);

let plugin: CodeHighlighterPlugin | null = null;
let started = false;
let preloadLanguages: string[] | null = null;
const listeners = new Set<() => void>();

function notify() {
  for (const listener of listeners) listener();
}

function warmPreloadLanguages(instance: CodeHighlighterPlugin) {
  if (!preloadLanguages) return;
  for (const language of preloadLanguages) {
    try {
      instance.highlight(
        {
          code: "",
          language: language as BundledLanguage,
          themes: instance.getThemes(),
          isIncomplete: false,
        },
        () => undefined,
      );
    } catch {
      // A missing language chunk must not block the timeline.
    }
  }
}

function startLoading() {
  if (started) return;
  started = true;
  void import("./agentCodePlugin")
    .then(({ agentCodePlugin }) => {
      plugin = agentCodePlugin;
      warmPreloadLanguages(agentCodePlugin);
      notify();
    })
    .catch(() => {
      // The code block keeps its plain-text fallback when the highlighter
      // cannot load. Copy, line numbers and internal scrolling stay usable.
    });
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  startLoading();
  return () => {
    listeners.delete(listener);
  };
}

function noopSubscribe() {
  return () => undefined;
}

/**
 * Load Shiki only when the transcript actually contains a code fence or a
 * structured code view. The module-level store keeps every timeline row on
 * the same highlighter instance.
 */
export function useCodePlugin(enabled = true) {
  return useSyncExternalStore(
    enabled ? subscribe : noopSubscribe,
    () => plugin,
    () => null,
  );
}

/**
 * Start the highlighter before the first code block arrives. The build
 * timeline calls this while a build is live so YAML and Python snippets do not
 * wait for the lazy chunk at the moment the model starts streaming.
 */
export function preloadAgentCode(languages: string[] = ["yaml", "python"]): void {
  preloadLanguages = languages;
  if (plugin) {
    warmPreloadLanguages(plugin);
    return;
  }
  startLoading();
}

export function languageFromPath(path: string): string | null {
  const name = path.split(/[\\/]/).pop() ?? path;
  const dot = name.lastIndexOf(".");
  if (dot < 0) return null;
  const extension = name.slice(dot + 1).toLowerCase();
  return LANGUAGE_BY_EXTENSION[extension] ?? null;
}

export function normalizeCodeLanguage(language: string | null | undefined) {
  const value = (language ?? "").trim().toLowerCase();
  return PLAIN_LANGUAGES.has(value) ? null : value;
}

export function useHighlightedCode(
  code: string,
  language: string | null,
): CodeHighlight | null {
  const plugin = useCodePlugin(Boolean(code && language));
  const key = `${language ?? ""}\u0000${code}`;
  const [state, setState] = useState<{
    key: string;
    result: HighlightResult;
  } | null>(null);

  useEffect(() => {
    if (!plugin || !code || !language) return;

    let active = true;
    const nextKey = `${language}\u0000${code}`;
    try {
      const sync = plugin.highlight(
        {
          code,
          language: language as BundledLanguage,
          themes: plugin.getThemes(),
          isIncomplete: false,
        },
        (next) => {
          if (active) setState({ key: nextKey, result: next });
        },
      );
      if (sync) {
        // The highlighter is an external cache and returns a cached result
        // synchronously. This is a read from that cache, not a render loop.
        // eslint-disable-next-line react-hooks/set-state-in-effect
        setState({ key: nextKey, result: sync });
      }
    } catch {
      // Keep the plain-text fallback.
    }

    return () => {
      active = false;
    };
  }, [code, language, plugin]);

  return state?.key === key ? state.result : null;
}

/** Render Shiki tokens without adding a second markup layer. */
export function CodeTokens({
  tokens,
  fallback,
}: {
  tokens?: CodeToken[];
  fallback: string;
}) {
  if (!tokens?.length) return <>{fallback || "\u00a0"}</>;
  return (
    <>
      {tokens.map((token, index) => (
        <span key={`${index}:${token.offset}`} style={token.htmlStyle as CSSProperties}>
          {token.content}
        </span>
      ))}
    </>
  );
}
