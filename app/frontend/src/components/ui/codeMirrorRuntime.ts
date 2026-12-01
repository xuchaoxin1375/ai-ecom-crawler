import { Compartment, EditorState, type Extension } from "@codemirror/state";
import { EditorView, drawSelection, keymap, lineNumbers } from "@codemirror/view";
import {
  HighlightStyle,
  foldGutter,
  foldKeymap,
  syntaxHighlighting,
} from "@codemirror/language";
import { defaultKeymap } from "@codemirror/commands";
import { openSearchPanel, search, searchKeymap } from "@codemirror/search";
import { json } from "@codemirror/lang-json";
import { yaml } from "@codemirror/lang-yaml";
import { tags } from "@lezer/highlight";

export type CodeMirrorLanguage = "json" | "yaml" | "text" | "html";

export interface ReadOnlyEditorOptions {
  parent: HTMLElement;
  doc: string;
  language: CodeMirrorLanguage;
  wrap: boolean;
  ariaLabel: string;
  /** HTML is loaded separately so JSON/YAML viewers do not pay its bundle cost. */
  languageExtension?: Extension;
}

export interface ReadOnlyEditorHandle {
  setDoc(doc: string): void;
  setLanguage(language: CodeMirrorLanguage): void;
  setWrap(wrap: boolean): void;
  openSearch(): void;
  focus(): void;
  destroy(): void;
}

/**
 * CodeMirror stays in its own module so the route bundle only loads it when a
 * source viewer mounts. This module is read-only by construction: editing is a
 * separate product decision and must not be enabled through a prop here.
 */
const highlightStyle = HighlightStyle.define([
  {
    tag: [
      tags.propertyName,
      tags.definition(tags.propertyName),
      tags.attributeName,
      tags.tagName,
    ],
    color: "var(--code-key)",
  },
  {
    tag: [tags.string, tags.special(tags.string), tags.attributeValue],
    color: "var(--code-string)",
  },
  {
    tag: [tags.number, tags.integer, tags.float, tags.bool, tags.null],
    color: "var(--code-number)",
  },
  {
    tag: [tags.atom, tags.keyword, tags.operator],
    color: "var(--code-atom)",
  },
  {
    tag: [tags.comment, tags.lineComment, tags.blockComment],
    color: "var(--code-comment)",
    fontStyle: "italic",
  },
  {
    tag: [
      tags.punctuation,
      tags.separator,
      tags.bracket,
      tags.brace,
      tags.squareBracket,
    ],
    color: "var(--code-punctuation)",
  },
  { tag: tags.invalid, color: "var(--code-atom)", textDecoration: "underline" },
]);

const editorTheme = EditorView.theme({
  "&": {
    backgroundColor: "var(--color-surface)",
    color: "var(--color-ink-2)",
    fontSize: "12px",
  },
  "&.cm-focused": {
    outline: "none",
  },
  ".cm-scroller": {
    fontFamily: "var(--font-mono)",
    lineHeight: "1.25rem",
    maxHeight: "var(--code-viewer-max-height, 42vh)",
    overflow: "auto",
  },
  ".cm-content": {
    padding: "8px 0",
    caretColor: "transparent",
  },
  ".cm-line": {
    padding: "0 12px",
  },
  ".cm-gutters": {
    backgroundColor: "var(--color-surface-muted)",
    color: "var(--color-ink-3)",
    borderRight: "1px solid var(--color-line)",
  },
  ".cm-lineNumbers .cm-gutterElement": {
    minWidth: "3ch",
    padding: "0 8px 0 12px",
  },
  ".cm-foldGutter .cm-gutterElement": {
    color: "var(--color-ink-3)",
    padding: "0 4px",
  },
  ".cm-activeLine, .cm-activeLineGutter": {
    backgroundColor: "transparent",
  },
  ".cm-selectionBackground, ::selection": {
    backgroundColor: "var(--color-accent-soft)",
  },
  ".cm-searchMatch": {
    backgroundColor: "var(--color-warning-soft)",
    outline: "1px solid var(--color-warning)",
  },
  ".cm-searchMatch.cm-searchMatch-selected": {
    backgroundColor: "var(--color-warning)",
    color: "var(--color-surface)",
  },
  ".cm-panels": {
    backgroundColor: "var(--color-surface-muted)",
    color: "var(--color-ink)",
  },
  ".cm-panels.cm-panels-top": {
    borderBottom: "1px solid var(--color-line)",
  },
  ".cm-panel.cm-search": {
    padding: "4px 6px 6px",
  },
  ".cm-textfield": {
    backgroundColor: "var(--color-surface)",
    border: "1px solid var(--color-line-strong)",
    borderRadius: "var(--radius-control)",
    color: "var(--color-ink)",
    padding: "2px 6px",
  },
  ".cm-button": {
    backgroundColor: "var(--color-surface)",
    border: "1px solid var(--color-line-strong)",
    borderRadius: "var(--radius-control)",
    color: "var(--color-ink-2)",
    padding: "1px 6px",
  },
});

const phrases = EditorState.phrases.of({
  Find: "查找",
  next: "下一个",
  previous: "上一个",
  all: "全部",
  "match case": "区分大小写",
  regexp: "正则",
  "by word": "全词匹配",
  close: "关闭",
  replace: "替换",
  "replace all": "全部替换",
  "current match": "当前匹配",
  "on line": "行",
  "Go to line": "跳转到行",
  go: "跳转",
});

function languageExtension(language: CodeMirrorLanguage) {
  if (language === "text" || language === "html") return [];
  return language === "json" ? json() : yaml();
}

export function mountReadOnlyEditor(
  options: ReadOnlyEditorOptions,
): ReadOnlyEditorHandle {
  const language = new Compartment();
  const wrapping = new Compartment();
  const state = EditorState.create({
    doc: options.doc,
    extensions: [
      lineNumbers(),
      foldGutter(),
      drawSelection(),
      EditorState.readOnly.of(true),
      EditorState.tabSize.of(2),
      phrases,
      EditorView.contentAttributes.of({
        "aria-label": options.ariaLabel,
        "aria-readonly": "true",
        autocapitalize: "off",
        autocomplete: "off",
        spellcheck: "false",
      }),
      syntaxHighlighting(highlightStyle),
      language.of(options.languageExtension ?? languageExtension(options.language)),
      wrapping.of(options.wrap ? EditorView.lineWrapping : []),
      search({ top: true }),
      keymap.of([...searchKeymap, ...foldKeymap, ...defaultKeymap]),
      editorTheme,
    ],
  });
  const view = new EditorView({ state, parent: options.parent });
  // CodeMirror removes its content from the tab order by default. This viewer
  // is the only editor on the page, so keep one explicit tab stop for keyboard
  // scrolling and selection.
  view.contentDOM.tabIndex = 0;

  return {
    setDoc(next) {
      const current = view.state.doc.toString();
      if (current === next) return;
      view.dispatch({
        changes: { from: 0, to: view.state.doc.length, insert: next },
      });
    },
    setLanguage(next) {
      view.dispatch({ effects: language.reconfigure(languageExtension(next)) });
    },
    setWrap(next) {
      view.dispatch({
        effects: wrapping.reconfigure(next ? EditorView.lineWrapping : []),
      });
    },
    openSearch() {
      openSearchPanel(view);
    },
    focus() {
      view.focus();
    },
    destroy() {
      view.destroy();
    },
  };
}
