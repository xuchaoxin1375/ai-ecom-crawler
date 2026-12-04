import { createHighlighterCore, type HighlighterCore } from "shiki/core";
import { createJavaScriptRegexEngine } from "shiki/engine/javascript";
import githubLight from "@shikijs/themes/github-light";
import githubDark from "@shikijs/themes/github-dark";
import type {
  BundledLanguage,
  CodeHighlighterPlugin,
  HighlightResult,
  ThemeInput,
} from "streamdown";

const THEMES = ["github-light", "github-dark"] as const;
const THEME_PAIR = ["github-light", "github-dark"] as [ThemeInput, ThemeInput];

const LANGUAGE_LOADERS: Record<string, () => Promise<{ default: unknown }>> = {
  css: () => import("@shikijs/langs/css"),
  diff: () => import("@shikijs/langs/diff"),
  html: () => import("@shikijs/langs/html"),
  javascript: () => import("@shikijs/langs/javascript"),
  json: () => import("@shikijs/langs/json"),
  jsonc: () => import("@shikijs/langs/jsonc"),
  jsx: () => import("@shikijs/langs/jsx"),
  markdown: () => import("@shikijs/langs/markdown"),
  python: () => import("@shikijs/langs/python"),
  shellscript: () => import("@shikijs/langs/shellscript"),
  sql: () => import("@shikijs/langs/sql"),
  toml: () => import("@shikijs/langs/toml"),
  tsx: () => import("@shikijs/langs/tsx"),
  typescript: () => import("@shikijs/langs/typescript"),
  xml: () => import("@shikijs/langs/xml"),
  yaml: () => import("@shikijs/langs/yaml"),
};

const LANGUAGE_ALIASES: Record<string, string> = {
  bash: "shellscript",
  htm: "html",
  js: "javascript",
  md: "markdown",
  mjs: "javascript",
  py: "python",
  sh: "shellscript",
  shell: "shellscript",
  ts: "typescript",
  yml: "yaml",
  zsh: "shellscript",
};

const PLAIN_LANGUAGES = new Set(["", "text", "txt", "plaintext", "plain"]);

function normalizeLanguage(language: string): string | null {
  const value = (language || "").trim().toLowerCase();
  if (PLAIN_LANGUAGES.has(value)) return null;
  const canonical = LANGUAGE_ALIASES[value] ?? value;
  return LANGUAGE_LOADERS[canonical] ? canonical : null;
}

function plainTokens(code: string): HighlightResult {
  return {
    tokens: code
      .split("\n")
      .map((line) => (line ? [{ content: line, offset: 0 }] : [])),
  };
}

let highlighter: HighlighterCore | null = null;
let highlighterPromise: Promise<HighlighterCore> | null = null;
const languagePromises = new Map<string, Promise<void>>();

function getHighlighter() {
  if (!highlighterPromise) {
    highlighterPromise = createHighlighterCore({
      themes: [githubLight, githubDark],
      langs: [],
      engine: createJavaScriptRegexEngine({ forgiving: true }),
    }).then((instance) => {
      highlighter = instance;
      return instance;
    });
  }
  return highlighterPromise;
}

function isLoaded(instance: HighlighterCore, language: string) {
  return instance.getLoadedLanguages().includes(language);
}

function loadLanguage(instance: HighlighterCore, language: string) {
  if (isLoaded(instance, language)) return Promise.resolve();
  let pending = languagePromises.get(language);
  if (!pending) {
    const loader = LANGUAGE_LOADERS[language];
    if (!loader) return Promise.resolve();
    pending = loader()
      .then((module) => instance.loadLanguage(module.default as never))
      .then(() => undefined)
      .catch(() => undefined);
    languagePromises.set(language, pending);
  }
  return pending;
}

function highlightNow(
  instance: HighlighterCore,
  code: string,
  language: string,
): HighlightResult {
  return instance.codeToTokens(code, {
    lang: language,
    themes: { light: THEMES[0], dark: THEMES[1] },
  }) as unknown as HighlightResult;
}

function scheduleHighlight(
  code: string,
  language: string,
  callback?: (result: HighlightResult) => void,
) {
  void getHighlighter()
    .then(async (instance) => {
      await loadLanguage(instance, language);
      return instance;
    })
    .then((instance) => callback?.(highlightNow(instance, code, language)))
    .catch(() => callback?.(plainTokens(code)));
}

/**
 * Fine-grained Shiki bundle for the Agent timeline.
 *
 * Only the languages that appear in the transcript are requested; each
 * language stays in its own lazy chunk. CodeMirror remains the full-source
 * viewer, so this plugin does not need search, folding or editors.
 */
export const agentCodePlugin: CodeHighlighterPlugin = {
  name: "shiki",
  type: "code-highlighter",
  getSupportedLanguages: () => Object.keys(LANGUAGE_LOADERS) as BundledLanguage[],
  getThemes: () => THEME_PAIR,
  supportsLanguage: (language) => normalizeLanguage(language) !== null,
  highlight: (options, callback) => {
    const language = normalizeLanguage(options.language);
    if (!language) {
      const result = plainTokens(options.code);
      callback?.(result);
      return result;
    }

    if (!highlighter) {
      scheduleHighlight(options.code, language, callback);
      return null;
    }

    if (!isLoaded(highlighter, language)) {
      void loadLanguage(highlighter, language)
        .then(() =>
          callback?.(
            highlightNow(highlighter as HighlighterCore, options.code, language),
          ),
        )
        .catch(() => callback?.(plainTokens(options.code)));
      return null;
    }

    try {
      return highlightNow(highlighter, options.code, language);
    } catch {
      const result = plainTokens(options.code);
      callback?.(result);
      return result;
    }
  },
};
