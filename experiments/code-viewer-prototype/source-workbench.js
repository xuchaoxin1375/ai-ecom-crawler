/*
 * Rebuilt with `npm ci && npm run build` in this directory. The generated
 * static bundle is intentionally local and has no runtime CDN dependency.
 */
import {Compartment, EditorState} from "@codemirror/state";
import {EditorView, keymap, lineNumbers, highlightActiveLine, highlightActiveLineGutter, drawSelection} from "@codemirror/view";
import {defaultHighlightStyle, foldGutter, bracketMatching, indentOnInput, syntaxHighlighting} from "@codemirror/language";
import {history, historyKeymap, defaultKeymap, indentWithTab, redo, undo} from "@codemirror/commands";
import {SearchQuery, findNext, findPrevious, highlightSelectionMatches, replaceAll, replaceNext, search, searchKeymap, setSearchQuery} from "@codemirror/search";
import {autocompletion, closeBrackets, closeBracketsKeymap, completionKeymap} from "@codemirror/autocomplete";
import {html} from "@codemirror/lang-html";
import {javascript} from "@codemirror/lang-javascript";
import {json} from "@codemirror/lang-json";
import {markdown} from "@codemirror/lang-markdown";
import {css} from "@codemirror/lang-css";
import {python} from "@codemirror/lang-python";
import {sql} from "@codemirror/lang-sql";
import {yaml} from "@codemirror/lang-yaml";
import {StreamLanguage} from "@codemirror/language";
import {toml} from "@codemirror/legacy-modes/mode/toml";
import {ChevronDown, ChevronUp, Copy, Download, FileCode2, LockKeyhole, Redo2, Repeat2, Search, Sparkles, Undo2, WrapText, X} from "lucide";

(() => {
  const api = window.EcomCrawler = window.EcomCrawler || {};
  const instances = new WeakMap();
  const tomlLanguage = StreamLanguage.define(toml);
  const languageExtensions = {
    toml: tomlLanguage, json: json(), yaml: yaml(), yml: yaml(), markdown: markdown(), md: markdown(),
    html: html(), xml: html(), css: css(), javascript: javascript(), js: javascript(),
    typescript: javascript({typescript: true}), ts: javascript({typescript: true}), python: python(), py: python(), sql: sql(),
  };
  const editorTheme = EditorView.theme({
    "&": {height: "100%", backgroundColor: "var(--source-workbench-code-bg)", color: "var(--source-workbench-code-ink)"},
    ".cm-scroller": {fontFamily: "var(--app-mono-font)", lineHeight: "1.65", overflow: "auto"},
    // Keep the first code character close enough to the gutter divider that
    // leading indentation remains visually distinct from editor padding.
    ".cm-content": {padding: ".74rem 0", caretColor: "var(--source-workbench-caret)"},
    ".cm-line": {padding: "0 .18rem"},
    ".cm-gutters": {border: "0", borderRight: "1px solid var(--source-workbench-border)", backgroundColor: "var(--source-workbench-gutter)", color: "var(--source-workbench-muted)"},
    ".cm-lineNumbers .cm-gutterElement": {minWidth: "2.1rem", padding: "0 .44rem 0 .28rem"},
    ".cm-activeLine": {backgroundColor: "var(--source-workbench-active-line)"},
    ".cm-activeLineGutter": {backgroundColor: "var(--source-workbench-active-gutter)"},
    ".cm-selectionBackground, &.cm-focused .cm-selectionBackground, ::selection": {backgroundColor: "var(--source-workbench-selection)"},
    ".cm-cursor, .cm-dropCursor": {borderLeftColor: "var(--source-workbench-caret)"},
    ".cm-searchMatch": {backgroundColor: "var(--source-workbench-search)", outline: "1px solid var(--source-workbench-search-outline)"},
    ".cm-searchMatch-selected": {backgroundColor: "var(--source-workbench-search-active)"},
  });
  const languageLabel = (language) => ({
    toml: "TOML", json: "JSON", yaml: "YAML", yml: "YAML", markdown: "Markdown", md: "Markdown",
    html: "HTML", xml: "XML", css: "CSS", javascript: "JavaScript", js: "JavaScript",
    typescript: "TypeScript", ts: "TypeScript", python: "Python", py: "Python", sql: "SQL",
  }[language] || "Plain text");
  const escapeAttribute = (value) => String(value).replace(/[&<>"']/g, (character) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[character]));
  const icon = (definition) => {
    const [, attributes, children] = definition;
    const attrs = {...attributes, class: "source-workbench-icon", "aria-hidden": "true", focusable: "false"};
    const serialize = (tag, values) => `<${tag}${Object.entries(values).map(([name, value]) => ` ${name}="${escapeAttribute(value)}"`).join("")}></${tag}>`;
    return `<svg${Object.entries(attrs).map(([name, value]) => ` ${name}="${escapeAttribute(value)}"`).join("")}>${children.map(([tag, values]) => serialize(tag, values)).join("")}</svg>`;
  };
  const toolButton = (action, label, iconDefinition, shortcut = "") => `<button type="button" data-source-workbench-action="${action}" aria-label="${label}" title="${escapeAttribute(`${label}${shortcut ? `（${shortcut}）` : ""}`)}">${icon(iconDefinition)}</button>`;
  const copyText = async (value) => {
    try { await navigator.clipboard.writeText(value); return true; }
    catch {
      const helper = document.createElement("textarea");
      helper.value = value;
      helper.style.cssText = "position:fixed;opacity:0;pointer-events:none";
      document.body.append(helper);
      helper.select();
      const copied = document.execCommand("copy");
      helper.remove();
      return copied;
    }
  };
  const downloadText = (value, name) => {
    const blob = new Blob([value], {type: "text/plain;charset=utf-8"});
    const link = document.createElement("a");
    link.href = URL.createObjectURL(blob);
    link.download = name || "source.txt";
    link.click();
    window.setTimeout(() => URL.revokeObjectURL(link.href), 0);
  };
  const lineColumn = (view) => {
    const position = view.state.selection.main.head;
    const line = view.state.doc.lineAt(position);
    return {line: line.number, column: position - line.from + 1};
  };
  const isSecret = (shell) => shell.matches("[data-model-secret-editor]");
  const identityMarkup = (shell, language, readonly = false) => {
    const name = escapeAttribute(shell.dataset.sourceFileName || (readonly ? "源码查看" : "源码"));
    return `<div class="source-workbench-identity"><span class="source-workbench-traffic" aria-hidden="true"><i></i><i></i><i></i></span>${icon(FileCode2)}<span class="source-workbench-file" title="${name}">${name}</span><span class="source-workbench-language">${languageLabel(language)}</span>${readonly ? '<span class="source-workbench-readonly-state">只读</span>' : ""}</div>`;
  };
  const toolbar = (shell, language, readonly = false) => {
    const bar = document.createElement("div");
    bar.className = "source-workbench-toolbar";
    const common = `${toolButton("find", readonly ? "查找" : "查找／替换", Search, "Ctrl+F")}${toolButton("wrap", "自动换行", WrapText)}${toolButton("copy", "复制源码", Copy)}`;
    const writable = `${toolButton("undo", "撤销", Undo2, "Ctrl+Z")}${toolButton("redo", "重做", Redo2, "Ctrl+Shift+Z")}<i class="source-workbench-toolbar-divider" aria-hidden="true"></i>${common}${toolButton("download", "下载源码", Download)}`;
    const secret = isSecret(shell) ? `<i class="source-workbench-toolbar-divider" aria-hidden="true"></i><button type="button" data-model-secret-source-action="mask" aria-label="密钥保护" title="密钥保护：隐藏密钥值并锁定编辑">${icon(LockKeyhole)}</button><button class="source-workbench-format" type="button" data-model-secret-source-action="format" aria-label="格式化 TOML" title="格式化 TOML">${icon(Sparkles)}<span>格式化</span></button>` : "";
    bar.innerHTML = `<div class="source-workbench-toolbar-main">${identityMarkup(shell, language, readonly)}<div class="source-workbench-actions" role="toolbar" aria-label="${readonly ? "源码查看工具" : "源码编辑工具"}">${readonly ? common : writable}${secret}</div></div>`;
    shell.prepend(bar);
    return bar;
  };
  const searchMarkup = (shell, readonly = false) => {
    const pane = document.createElement("div");
    pane.className = "source-workbench-search";
    pane.dataset.open = "false";
    pane.setAttribute("aria-hidden", "true");
    const replace = readonly ? "" : `<div class="source-workbench-search-group source-workbench-replace-group">${icon(Repeat2)}<label class="visually-hidden">替换为</label><input type="text" autocomplete="off" spellcheck="false" placeholder="替换为…" data-source-workbench-replace><button type="button" data-source-workbench-search-action="replace" title="替换当前匹配">替换</button><button type="button" data-source-workbench-search-action="replace-all" title="替换全部匹配">全部替换</button></div>`;
    pane.innerHTML = `<div class="source-workbench-search-group">${icon(Search)}<label class="visually-hidden">查找</label><input type="search" autocomplete="off" spellcheck="false" placeholder="查找…" data-source-workbench-find><span data-source-workbench-match-count>0 / 0</span><button type="button" data-source-workbench-search-action="previous" aria-label="上一个匹配" title="上一个匹配（Shift+Enter）">${icon(ChevronUp)}</button><button type="button" data-source-workbench-search-action="next" aria-label="下一个匹配" title="下一个匹配（Enter）">${icon(ChevronDown)}</button></div>${replace}<div class="source-workbench-line-jump"><label class="visually-hidden">跳转至行</label><input type="number" min="1" inputmode="numeric" placeholder="行" data-source-workbench-line><button type="button" data-source-workbench-search-action="line" title="跳转至行">行</button></div><button type="button" class="source-workbench-search-close" data-source-workbench-search-action="close" aria-label="关闭查找" title="关闭查找">${icon(X)}</button>`;
    shell.querySelector(".source-workbench-toolbar")?.after(pane);
    return pane;
  };
  const statusbar = (shell, readonly = false) => {
    const bar = document.createElement("div");
    bar.className = "source-workbench-statusbar";
    const secretAttributes = isSecret(shell) ? " data-model-secret-source-status" : "";
    const secretCursor = isSecret(shell) ? " data-model-secret-source-cursor" : "";
    const secretLines = isSecret(shell) ? " data-model-secret-source-lines" : "";
    bar.innerHTML = `<span class="source-workbench-status"${secretAttributes}><i aria-hidden="true"></i><span data-source-workbench-status-text>${readonly ? "只读浏览" : "语法正常"}</span></span><span class="source-workbench-status-meta"><span data-source-workbench-cursor${secretCursor}>行 1 · 列 1</span><i aria-hidden="true">|</i><span>空格：2</span><i aria-hidden="true">|</i><span>UTF-8</span><i aria-hidden="true">|</i><span data-source-workbench-lines${secretLines}>1 行</span></span>`;
    shell.append(bar);
    return bar;
  };
  const setStatus = (shell, text, kind = "ready") => {
    shell.dataset.sourceWorkbenchStatus = kind;
    shell.querySelector("[data-source-workbench-status-text]")?.replaceChildren(text);
  };
  const updateEditorStatus = (shell, view, status) => {
    const {line, column} = lineColumn(view);
    shell.querySelector("[data-source-workbench-cursor]")?.replaceChildren(`行 ${line} · 列 ${column}`);
    shell.querySelector("[data-source-workbench-lines]")?.replaceChildren(`${view.state.doc.lines} 行`);
    if (status) setStatus(shell, status);
  };
  const commentPrefix = (language) => ["toml", "yaml", "yml", "python", "py"].includes(language) ? "# " : ["html", "xml", "markdown", "md"].includes(language) ? "<!-- " : "// ";
  const toggleLineComment = (view, language) => {
    const selection = view.state.selection.main;
    const first = view.state.doc.lineAt(selection.from);
    const last = view.state.doc.lineAt(selection.to);
    const prefix = commentPrefix(language);
    const suffix = prefix === "<!-- " ? " -->" : "";
    const lines = [];
    for (let number = first.number; number <= last.number; number += 1) lines.push(view.state.doc.line(number));
    const escapedPrefix = prefix.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const escapedSuffix = suffix.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    const uncomment = lines.every((line) => !line.text.trim() || line.text.trimStart().startsWith(prefix.trim()));
    const replacement = lines.map((line) => {
      if (!line.text.trim()) return line.text;
      return uncomment ? line.text.replace(new RegExp(`^(\\s*)${escapedPrefix}`), "$1").replace(new RegExp(`${escapedSuffix}$`), "") : line.text.replace(/^(\s*)/, `$1${prefix}`) + suffix;
    }).join("\n");
    view.dispatch({changes: {from: first.from, to: last.to, insert: replacement}});
    return true;
  };
  const createEditorSearch = (shell, view, readonly = false) => {
    const pane = searchMarkup(shell, readonly);
    const find = pane.querySelector("[data-source-workbench-find]");
    const replace = pane.querySelector("[data-source-workbench-replace]");
    const line = pane.querySelector("[data-source-workbench-line]");
    const count = pane.querySelector("[data-source-workbench-match-count]");
    const query = () => new SearchQuery({search: find.value, replace: replace?.value || ""});
    const updateQuery = () => {
      const next = query();
      view.dispatch({effects: setSearchQuery.of(next)});
      let total = 0;
      let active = 0;
      const cursor = next.getCursor(view.state.doc);
      for (let result = cursor.next(); !result.done; result = cursor.next()) {
        const match = result.value;
        total += 1;
        if (match.from === view.state.selection.main.from && match.to === view.state.selection.main.to) active = total;
      }
      count.textContent = `${active || (total ? 1 : 0)} / ${total}`;
    };
    const open = () => { pane.dataset.open = "true"; pane.setAttribute("aria-hidden", "false"); updateQuery(); find.focus(); };
    const close = () => { pane.dataset.open = "false"; pane.setAttribute("aria-hidden", "true"); view.focus(); };
    const move = (command) => { updateQuery(); command(view); updateQuery(); };
    const jump = () => {
      const number = Number.parseInt(line.value, 10);
      if (!Number.isFinite(number) || number < 1 || number > view.state.doc.lines) return;
      const target = view.state.doc.line(number);
      view.dispatch({selection: {anchor: target.from}, scrollIntoView: true});
      updateEditorStatus(shell, view);
      view.focus();
    };
    pane.addEventListener("input", (event) => { if (event.target === find || event.target === replace) updateQuery(); });
    pane.addEventListener("keydown", (event) => {
      if (event.key === "Escape") { event.preventDefault(); close(); }
      else if (event.key === "Enter" && event.target === find) { event.preventDefault(); move(event.shiftKey ? findPrevious : findNext); }
      else if (event.key === "Enter" && event.target === line) { event.preventDefault(); jump(); }
    });
    pane.addEventListener("click", (event) => {
      const action = event.target.closest?.("[data-source-workbench-search-action]")?.dataset.sourceWorkbenchSearchAction;
      if (action === "previous") move(findPrevious);
      else if (action === "next") move(findNext);
      else if (action === "replace") { updateQuery(); replaceNext(view); updateQuery(); }
      else if (action === "replace-all") { updateQuery(); replaceAll(view); updateQuery(); }
      else if (action === "line") jump();
      else if (action === "close") close();
    });
    return {open, close};
  };
  const initialize = (shell) => {
    if (!(shell instanceof Element) || shell.dataset.sourceWorkbenchReady === "true") return null;
    const legacy = shell.matches("[data-toml-editor]");
    const source = shell.querySelector("[data-source-workbench-source], .toml-source");
    if (!(source instanceof HTMLTextAreaElement)) return null;
    if (legacy) {
      shell.classList.remove("toml-editor", "toml-editor-ready");
      shell.classList.add("source-workbench");
      shell.dataset.sourceWorkbench = "";
      shell.dataset.sourceLanguage = shell.dataset.sourceLanguage || "toml";
      source.dataset.sourceWorkbenchSource = "true";
      shell.replaceChildren(source);
    }
    shell.dataset.sourceWorkbenchReady = "true";
    const language = (shell.dataset.sourceLanguage || "text").toLowerCase();
    const editable = new Compartment();
    const wrapping = new Compartment();
    const languageCompartment = new Compartment();
    const mount = document.createElement("div");
    mount.className = "source-workbench-editor";
    toolbar(shell, language);
    source.before(mount);
    source.hidden = true;
    let writing = false;
    let searchController;
    const emit = (name, detail = {}) => shell.dispatchEvent(new CustomEvent(name, {bubbles: true, detail}));
    const view = new EditorView({
      state: EditorState.create({
        doc: source.value,
        extensions: [
          lineNumbers(), highlightActiveLineGutter(), highlightActiveLine(), drawSelection(), foldGutter(), history(), indentOnInput(), bracketMatching(), closeBrackets(), autocompletion(), highlightSelectionMatches(), search(), syntaxHighlighting(defaultHighlightStyle, {fallback: true}), editorTheme,
          languageCompartment.of(languageExtensions[language] || []),
          editable.of([EditorView.editable.of(!source.readOnly && !source.disabled), EditorState.readOnly.of(source.readOnly || source.disabled)]),
          wrapping.of(shell.dataset.sourceWrap === "true" ? EditorView.lineWrapping : []),
          keymap.of([
            {key: "Mod-f", run: () => { searchController.open(); return true; }},
            {key: "Mod-s", run: () => { emit("source-workbench:save-request"); return true; }},
            {key: "Mod-/", run: (activeView) => toggleLineComment(activeView, language)},
            ...closeBracketsKeymap, ...defaultKeymap, ...historyKeymap, ...searchKeymap, ...completionKeymap, indentWithTab,
          ]),
          EditorView.updateListener.of((update) => {
            if (update.docChanged) {
              writing = true;
              source.value = update.state.doc.toString();
              source.dispatchEvent(new Event("input", {bubbles: true}));
              writing = false;
              updateEditorStatus(shell, update.view, "已修改 · 未保存");
              emit("source-workbench:change", {value: source.value, ...lineColumn(update.view)});
            }
            if (update.selectionSet) { updateEditorStatus(shell, update.view); emit("source-workbench:cursor-change", lineColumn(update.view)); }
            if (update.geometryChanged) emit("source-workbench:scroll", {top: update.view.scrollDOM.scrollTop, height: update.view.scrollDOM.clientHeight, scrollHeight: update.view.scrollDOM.scrollHeight});
          }),
        ],
      }),
      parent: mount,
    });
    searchController = createEditorSearch(shell, view);
    statusbar(shell);
    const instance = {
      shell, source, view,
      getValue: () => view.state.doc.toString(),
      setValue: (value) => { const next = String(value); if (next !== view.state.doc.toString()) view.dispatch({changes: {from: 0, to: view.state.doc.length, insert: next}}); },
      setReadOnly: (value) => { shell.classList.toggle("is-readonly", Boolean(value)); view.dispatch({effects: editable.reconfigure([EditorView.editable.of(!value), EditorState.readOnly.of(Boolean(value))])}); },
      setWrap: (value) => { shell.dataset.sourceWrap = String(Boolean(value)); view.dispatch({effects: wrapping.reconfigure(value ? EditorView.lineWrapping : [])}); shell.querySelector("[data-source-workbench-action='wrap']")?.classList.toggle("is-active", Boolean(value)); },
      setStatus: (text, kind) => setStatus(shell, text, kind),
      undo: () => undo(view), redo: () => redo(view), find: () => searchController.open(), focus: () => view.focus(), copy: () => copyText(view.state.doc.toString()), download: () => downloadText(view.state.doc.toString(), shell.dataset.sourceFileName),
      scrollRatio: () => view.scrollDOM.scrollTop / Math.max(1, view.scrollDOM.scrollHeight - view.scrollDOM.clientHeight),
      setScrollRatio: (value) => { view.scrollDOM.scrollTop = Math.max(0, Math.min(1, value)) * Math.max(0, view.scrollDOM.scrollHeight - view.scrollDOM.clientHeight); },
      destroy: () => { view.destroy(); source.hidden = false; instances.delete(source); },
    };
    instances.set(source, instance);
    updateEditorStatus(shell, view);
    view.scrollDOM.addEventListener("scroll", () => emit("source-workbench:scroll", {top: view.scrollDOM.scrollTop, height: view.scrollDOM.clientHeight, scrollHeight: view.scrollDOM.scrollHeight}), {passive: true});
    shell.querySelector(".source-workbench-toolbar")?.addEventListener("click", async (event) => {
      const action = event.target.closest?.("[data-source-workbench-action]")?.dataset.sourceWorkbenchAction;
      if (!action) return;
      if (action === "undo") instance.undo();
      else if (action === "redo") instance.redo();
      else if (action === "find") instance.find();
      else if (action === "wrap") instance.setWrap(shell.dataset.sourceWrap !== "true");
      else if (action === "copy") emit("source-workbench:copy-result", {copied: await instance.copy()});
      else if (action === "download") { instance.download(); emit("source-workbench:download"); }
    });
    source.addEventListener("input", () => { if (!writing && source.value !== view.state.doc.toString()) instance.setValue(source.value); });
    const observer = new MutationObserver(() => instance.setReadOnly(source.readOnly || source.disabled));
    observer.observe(source, {attributes: true, attributeFilter: ["readonly", "disabled"]});
    shell.addEventListener("source-workbench:destroy", () => { observer.disconnect(); instance.destroy(); }, {once: true});
    instance.setWrap(shell.dataset.sourceWrap === "true");
    return instance;
  };
  const initializeReadonly = (viewer) => {
    if (!(viewer instanceof Element) || viewer.dataset.sourceWorkbenchReadonlyReady === "true") return;
    viewer.dataset.sourceWorkbenchReadonlyReady = "true";
    viewer.classList.add("source-workbench", "source-workbench-readonly");
    const language = (viewer.dataset.sourceLanguage || "text").toLowerCase();
    const bar = toolbar(viewer, language, true);
    const pane = searchMarkup(viewer, true);
    const status = statusbar(viewer, true);
    const find = pane.querySelector("[data-source-workbench-find]");
    const line = pane.querySelector("[data-source-workbench-line]");
    const count = pane.querySelector("[data-source-workbench-match-count]");
    const sourceHost = viewer.querySelector("[data-source-workbench-content]")
      || viewer.querySelector(":scope > .code-highlight")
      || viewer;
    // Pygments puts the sticky line-number `<pre>` before the source `<pre>`.
    // Resolve the code cell first so search, line counts and copy never read
    // the gutter instead of the actual source.
    const sourceNode = () => sourceHost.querySelector(".code pre")
      || sourceHost.querySelector("pre code")
      || sourceHost.querySelector(".code-highlight > pre")
      || sourceHost.querySelector("pre")
      || sourceHost;
    const sourceText = () => sourceNode().textContent || "";
    const sourceLines = () => {
      const text = sourceText();
      return (text.endsWith("\n") ? text.slice(0, -1) : text).split("\n");
    };
    const textNodes = () => {
      const walker = document.createTreeWalker(sourceNode(), NodeFilter.SHOW_TEXT);
      const nodes = [];
      for (let node = walker.nextNode(); node; node = walker.nextNode()) nodes.push(node);
      return nodes;
    };
    const rangeForOffsets = (start, end) => {
      const nodes = textNodes();
      let offset = 0;
      let startNode = null;
      let startOffset = 0;
      let endNode = null;
      let endOffset = 0;
      for (const node of nodes) {
        const nextOffset = offset + node.data.length;
        if (!startNode && start <= nextOffset) {
          startNode = node;
          startOffset = Math.max(0, Math.min(node.data.length, start - offset));
        }
        if (startNode && end <= nextOffset) {
          endNode = node;
          endOffset = Math.max(0, Math.min(node.data.length, end - offset));
          break;
        }
        offset = nextOffset;
      }
      if (!startNode || !endNode) return null;
      const range = document.createRange();
      range.setStart(startNode, startOffset);
      range.setEnd(endNode, endOffset);
      return range;
    };
    const supportsHighlights = typeof Highlight === "function" && Boolean(CSS?.highlights);
    const clearHighlights = () => {
      if (!supportsHighlights) return;
      CSS.highlights.delete("source-workbench-search-match");
      CSS.highlights.delete("source-workbench-search-active");
    };
    let matches = [];
    let active = 0;
    const updateStatus = (lineNumber = 1) => {
      const total = sourceLines().length || 1;
      status.querySelector("[data-source-workbench-cursor]")?.replaceChildren(`行 ${Math.min(Math.max(lineNumber, 1), total)} · 列 1`);
      status.querySelector("[data-source-workbench-lines]")?.replaceChildren(`${total} 行`);
    };
    const paintHighlights = () => {
      clearHighlights();
      if (!supportsHighlights || !matches.length) return;
      CSS.highlights.set("source-workbench-search-match", new Highlight(...matches.map((match) => match.range)));
      CSS.highlights.set("source-workbench-search-active", new Highlight(matches[active].range));
    };
    const update = () => {
      const term = find.value.trim().toLocaleLowerCase();
      const text = sourceText();
      const comparable = text.toLocaleLowerCase();
      matches = [];
      if (term) {
        let offset = 0;
        while (offset <= comparable.length - term.length) {
          const index = comparable.indexOf(term, offset);
          if (index < 0) break;
          const range = rangeForOffsets(index, index + term.length);
          if (range) {
            matches.push({range, line: text.slice(0, index).split("\n").length});
          }
          offset = index + Math.max(term.length, 1);
        }
      }
      active = Math.min(active, Math.max(matches.length - 1, 0));
      count.textContent = `${matches.length ? active + 1 : 0} / ${matches.length}`;
      paintHighlights();
    };
    const reveal = (match) => {
      const rect = match.range.getBoundingClientRect();
      const hostRect = sourceHost.getBoundingClientRect();
      if (rect.height > 0 && hostRect.height > 0) {
        sourceHost.scrollTop += rect.top - hostRect.top - (sourceHost.clientHeight / 2) + (rect.height / 2);
      }
      updateStatus(match.line);
    };
    const move = (direction) => {
      update();
      if (!matches.length) return;
      active = (active + direction + matches.length) % matches.length;
      paintHighlights();
      reveal(matches[active]);
      count.textContent = `${active + 1} / ${matches.length}`;
    };
    const jump = () => {
      const number = Number.parseInt(line.value, 10);
      const text = sourceText();
      const lines = sourceLines();
      if (!Number.isInteger(number) || number < 1 || number > lines.length) return;
      let offset = 0;
      for (let index = 1; index < number; index += 1) offset += lines[index - 1].length + 1;
      const range = rangeForOffsets(offset, Math.min(offset + Math.max(lines[number - 1].length, 1), text.length));
      if (range) reveal({range, line: number});
    };
    const open = () => { pane.dataset.open = "true"; pane.setAttribute("aria-hidden", "false"); update(); find.focus(); };
    const close = () => { pane.dataset.open = "false"; pane.setAttribute("aria-hidden", "true"); clearHighlights(); bar.querySelector("[data-source-workbench-action='find']")?.focus(); };
    pane.addEventListener("input", (event) => { if (event.target === find) { active = 0; update(); } });
    pane.addEventListener("keydown", (event) => {
      if (event.key === "Escape") { event.preventDefault(); close(); }
      else if (event.key === "Enter" && event.target === find) { event.preventDefault(); move(event.shiftKey ? -1 : 1); }
      else if (event.key === "Enter" && event.target === line) { event.preventDefault(); jump(); }
    });
    pane.addEventListener("click", (event) => {
      const action = event.target.closest?.("[data-source-workbench-search-action]")?.dataset.sourceWorkbenchSearchAction;
      if (action === "previous") move(-1);
      else if (action === "next") move(1);
      else if (action === "line") jump();
      else if (action === "close") close();
    });
    bar.addEventListener("click", async (event) => {
      const action = event.target.closest?.("[data-source-workbench-action]")?.dataset.sourceWorkbenchAction;
      if (action === "find") open();
      else if (action === "wrap") {
        const wrapped = viewer.classList.toggle("is-wrapped");
        const button = bar.querySelector("[data-source-workbench-action='wrap']");
        button?.classList.toggle("is-active", wrapped);
        button?.setAttribute("aria-pressed", String(wrapped));
      }
      else if (action === "copy") {
        viewer.dispatchEvent(new CustomEvent("source-workbench:copy-result", {bubbles: true, detail: {copied: await copyText(sourceText())}}));
      }
    });
    viewer.addEventListener("keydown", (event) => {
      if ((event.ctrlKey || event.metaKey) && event.key.toLocaleLowerCase() === "f") {
        event.preventDefault();
        open();
      }
    });
    const observer = new MutationObserver(() => {
      updateStatus();
      if (pane.dataset.open === "true") update();
    });
    observer.observe(sourceHost, {childList: true, subtree: true, characterData: true});
    updateStatus();
  };
  api.initializeSourceWorkbenches = (root = document) => {
    if (root instanceof Element && root.matches("[data-source-workbench], [data-toml-editor]")) initialize(root);
    root.querySelectorAll?.("[data-source-workbench], [data-toml-editor]").forEach(initialize);
    if (root instanceof Element && root.matches("[data-source-workbench-readonly]")) initializeReadonly(root);
    root.querySelectorAll?.("[data-source-workbench-readonly]").forEach(initializeReadonly);
  };
  api.sourceWorkbenchFor = (source) => instances.get(source) || null;
  document.addEventListener("DOMContentLoaded", () => api.initializeSourceWorkbenches());
  document.body?.addEventListener("htmx:afterSwap", (event) => api.initializeSourceWorkbenches(event.detail.target));
})();
