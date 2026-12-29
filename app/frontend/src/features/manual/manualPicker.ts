import type { ManualSelectorValue } from "../../lib/api";

export const EDITOR_CHANNEL = "ecom-manual-editor";
export const PICKER_CHANNEL = "ecom-manual-picker";

export interface PickerFieldAttribute {
  name: string;
  value: string;
}

export interface PickerFieldPayload {
  selector: string;
  rowIndex: number;
  tag: string;
  text: string;
  html: string;
  link: { selector: string; href: string } | null;
  image: { selector: string; src: string } | null;
  attrs: PickerFieldAttribute[];
}

export type PickerMessage =
  | { channel: typeof PICKER_CHANNEL; type: "ready" }
  | {
      channel: typeof PICKER_CHANNEL;
      type: "row-picked";
      selector: string;
      text: string;
    }
  | { channel: typeof PICKER_CHANNEL; type: "advance-picked"; selector: string }
  | ({ channel: typeof PICKER_CHANNEL; type: "field-picked" } & PickerFieldPayload)
  | { channel: typeof PICKER_CHANNEL; type: "field-outside" };

export interface EditorConfigureMessage {
  channel: typeof EDITOR_CHANNEL;
  type: "configure";
  mode: "idle" | "row" | "field" | "advance";
  rowSelector: ManualSelectorValue | null;
  fieldSelector: ManualSelectorValue | null;
}

export function isPickerMessage(data: unknown): data is PickerMessage {
  return (
    typeof data === "object" &&
    data !== null &&
    (data as { channel?: unknown }).channel === PICKER_CHANNEL
  );
}

const PICKER_SCRIPT = [
  "(function () {",
  "  var CHANNEL = 'ecom-manual-picker';",
  "  var mode = 'idle';",
  "  var rowSelector = null;",
  "  var fieldSelector = null;",
  "  var matchedRows = [];",
  "  var matchedFields = [];",
  "  var hoverEl = null;",
  "  var overlay = null;",
  "  var scheduled = false;",
  "  function send(payload) {",
  "    payload.channel = CHANNEL;",
  "    try { window.parent.postMessage(payload, '*'); } catch (e) {}",
  "  }",
  "  function stableClasses(el) {",
  "    var out = [];",
  "    if (!el || !el.classList) return out;",
  "    for (var i = 0; i < el.classList.length; i++) {",
  "      var c = el.classList[i];",
  "      if (/^[A-Za-z_][A-Za-z0-9_-]*$/.test(c) && out.indexOf(c) < 0) out.push(c);",
  "    }",
  "    return out.slice(0, 3);",
  "  }",
  "  function nthOfType(el) {",
  "    var index = 1;",
  "    var sib = el;",
  "    while ((sib = sib.previousElementSibling)) {",
  "      if (sib.tagName === el.tagName) index += 1;",
  "    }",
  "    return index;",
  "  }",
  "  function basePart(el) {",
  "    var tag = el.tagName.toLowerCase();",
  "    var classes = stableClasses(el);",
  "    return tag + classes.map(function (c) { return '.' + c; }).join('');",
  "  }",
  "  function xpathElements(expression, context) {",
  "    var out = [];",
  "    try {",
  "      var result = document.evaluate(expression, context || document, null, XPathResult.ORDERED_NODE_SNAPSHOT_TYPE, null);",
  "      for (var i = 0; i < result.snapshotLength; i++) {",
  "        var node = result.snapshotItem(i);",
  "        if (node && node.nodeType === 1) out.push(node);",
  "      }",
  "    } catch (e) {}",
  "    return out;",
  "  }",
  "  function queryAll(selector) {",
  "    if (!selector) return [];",
  "    if (typeof selector === 'string') {",
  "      var text = selector.trim();",
  "      if (!text) return [];",
  "      try { return Array.prototype.slice.call(document.querySelectorAll(text)); } catch (e) { return []; }",
  "    }",
  "    if (selector && typeof selector === 'object' && typeof selector.xpath === 'string') {",
  "      return xpathElements(selector.xpath, document);",
  "    }",
  "    return [];",
  "  }",
  "  function queryWithin(root, selector) {",
  "    if (!selector || !root) return [];",
  "    if (typeof selector === 'string') {",
  "      var text = selector.trim();",
  "      if (!text) return [];",
  "      var out = [];",
  "      try { if (root.matches && root.matches(text)) out.push(root); } catch (e) {}",
  "      try { out = out.concat(Array.prototype.slice.call(root.querySelectorAll(text))); } catch (e) {}",
  "      return out;",
  "    }",
  "    if (selector && typeof selector === 'object' && typeof selector.xpath === 'string') {",
  "      return xpathElements(selector.xpath, root);",
  "    }",
  "    return [];",
  "  }",
  "  function relativeSelector(el, row) {",
  "    var chain = [];",
  "    var node = el;",
  "    while (node && node !== row && node.nodeType === 1) {",
  "      chain.unshift(basePart(node));",
  "      var candidate = chain.join(' > ');",
  "      var hits = queryWithin(row, candidate);",
  "      if (hits.length === 1 && hits[0] === el) return candidate;",
  "      node = node.parentElement;",
  "    }",
  "    chain = [];",
  "    node = el;",
  "    while (node && node !== row && node.nodeType === 1) {",
  "      chain.unshift(basePart(node) + ':nth-of-type(' + nthOfType(node) + ')');",
  "      var fallback = chain.join(' > ');",
  "      var fallbackHits = queryWithin(row, fallback);",
  "      if (fallbackHits.length === 1 && fallbackHits[0] === el) return fallback;",
  "      node = node.parentElement;",
  "    }",
  "    return chain.join(' > ');",
  "  }",
  "  function rowSelectorFor(el) {",
  "    var tag = el.tagName.toLowerCase();",
  "    var classes = stableClasses(el);",
  "    var candidates = [];",
  "    if (classes.length) {",
  "      candidates.push(tag + '.' + classes.join('.'));",
  "      if (classes.length > 1) candidates.push(tag + '.' + classes[0]);",
  "    }",
  "    var parent = el.parentElement;",
  "    if (parent && parent !== document.documentElement) {",
  "      var ptag = parent.tagName.toLowerCase();",
  "      var pclasses = stableClasses(parent);",
  "      if (parent.id && /^[A-Za-z][A-Za-z0-9_-]*$/.test(parent.id)) {",
  "        candidates.push('#' + parent.id + ' > ' + tag + (classes.length ? '.' + classes.join('.') : ''));",
  "      }",
  "      if (pclasses.length) {",
  "        candidates.push(ptag + '.' + pclasses[0] + ' > ' + tag + (classes.length ? '.' + classes.join('.') : ''));",
  "        candidates.push('.' + pclasses[0] + ' > ' + tag + (classes.length ? '.' + classes.join('.') : ''));",
  "      }",
  "    }",
  "    candidates.push(basePart(el));",
  "    var chain = [];",
  "    var node = el;",
  "    while (node && node.nodeType === 1 && node !== document.documentElement) {",
  "      chain.unshift(basePart(node) + ':nth-of-type(' + nthOfType(node) + ')');",
  "      candidates.push(chain.join(' > '));",
  "      node = node.parentElement;",
  "      if (node && node.id && /^[A-Za-z][A-Za-z0-9_-]*$/.test(node.id)) {",
  "        chain.unshift('#' + node.id);",
  "        candidates.push(chain.join(' > '));",
  "        break;",
  "      }",
  "    }",
  "    for (var i = 0; i < candidates.length; i++) {",
  "      var candidate = candidates[i];",
  "      if (!candidate) continue;",
  "      try {",
  "        var list = document.querySelectorAll(candidate);",
  "        if (Array.prototype.indexOf.call(list, el) >= 0) return candidate;",
  "      } catch (e) {}",
  "    }",
  "    return tag;",
  "  }",
  "  function previewText(value) {",
  "    return String(value || '').replace(/\\s+/g, ' ').trim().slice(0, 200);",
  "  }",
  "  function ensureOverlay() {",
  "    if (overlay && overlay.isConnected) return overlay;",
  "    overlay = document.createElement('div');",
  "    overlay.setAttribute('data-ecom-picker-overlay', 'true');",
  "    overlay.style.cssText = 'position:fixed;inset:0;pointer-events:none;z-index:2147483646;';",
  "    (document.body || document.documentElement).appendChild(overlay);",
  "    return overlay;",
  "  }",
  "  function addBox(layer, rect, color, badge, dashed) {",
  "    if (rect.width <= 0 || rect.height <= 0) return;",
  "    var box = document.createElement('div');",
  "    box.style.cssText = 'position:fixed;left:' + rect.left + 'px;top:' + rect.top + 'px;width:' + rect.width + 'px;height:' + rect.height + 'px;box-sizing:border-box;border:2px ' + (dashed ? 'dashed ' : 'solid ') + color + ';background:' + color + '12;border-radius:2px;';",
  "    if (badge) {",
  "      var label = document.createElement('span');",
  "      label.textContent = badge;",
  "      label.style.cssText = 'position:absolute;left:-2px;top:-18px;background:' + color + ';color:#fff;font:600 10px/16px sans-serif;padding:0 5px;border-radius:2px;white-space:nowrap;';",
  "      box.appendChild(label);",
  "    }",
  "    layer.appendChild(box);",
  "  }",
  "  function recomputeMatches() {",
  "    matchedRows = rowSelector ? queryAll(rowSelector) : [];",
  "    matchedFields = [];",
  "    if (fieldSelector && matchedRows.length) {",
  "      for (var i = 0; i < matchedRows.length; i++) {",
  "        var hits = queryWithin(matchedRows[i], fieldSelector);",
  "        if (hits.length) matchedFields.push(hits[0]);",
  "      }",
  "    }",
  "  }",
  "  function drawOverlay() {",
  "    scheduled = false;",
  "    var layer = ensureOverlay();",
  "    layer.innerHTML = '';",
  "    if (!matchedRows.length && !matchedFields.length && !hoverEl) return;",
  "    for (var i = 0; i < matchedRows.length; i++) {",
  "      var row = matchedRows[i];",
  "      if (!row || !row.isConnected) continue;",
  "      addBox(layer, row.getBoundingClientRect(), '#1f5c4a', '#' + (i + 1), false);",
  "    }",
  "    for (var j = 0; j < matchedFields.length; j++) {",
  "      var field = matchedFields[j];",
  "      if (!field || !field.isConnected) continue;",
  "      addBox(layer, field.getBoundingClientRect(), '#b45309', '字段', true);",
  "    }",
  "    if (hoverEl && hoverEl.isConnected) {",
  "      addBox(layer, hoverEl.getBoundingClientRect(), '#2563eb', '', true);",
  "    }",
  "  }",
  "  function scheduleDraw() {",
  "    if (scheduled) return;",
  "    scheduled = true;",
  "    window.requestAnimationFrame(drawOverlay);",
  "  }",
  "  function configure(data) {",
  "    mode = data.mode || 'idle';",
  "    rowSelector = data.rowSelector || null;",
  "    fieldSelector = data.fieldSelector || null;",
  "    hoverEl = null;",
  "    recomputeMatches();",
  "    scheduleDraw();",
  "    document.documentElement.style.cursor = mode === 'idle' ? '' : 'crosshair';",
  "  }",
  "  function findRowFor(target) {",
  "    var node = target;",
  "    while (node && node.nodeType === 1) {",
  "      if (matchedRows.indexOf(node) >= 0) return node;",
  "      node = node.parentElement;",
  "    }",
  "    return null;",
  "  }",
  "  function elementInfo(target, row) {",
  "    var text = previewText(target.textContent);",
  "    var html = '';",
  "    try { html = String(target.innerHTML || '').slice(0, 1000); } catch (e) {}",
  "    var link = null;",
  "    var linkEl = target.closest ? target.closest('a[href]') : null;",
  "    if (linkEl && row && row.contains(linkEl)) {",
  "      link = { selector: relativeSelector(linkEl, row), href: String(linkEl.href || linkEl.getAttribute('href') || '') };",
  "    }",
  "    var image = null;",
  "    var imgEl = target.closest ? target.closest('img') : null;",
  "    if (imgEl && row && row.contains(imgEl)) {",
  "      image = { selector: relativeSelector(imgEl, row), src: String(imgEl.currentSrc || imgEl.src || imgEl.getAttribute('src') || '') };",
  "    }",
  "    var attrs = [];",
  "    if (target.attributes) {",
  "      for (var i = 0; i < target.attributes.length; i++) {",
  "        var attr = target.attributes[i];",
  "        if (attr.name === 'style') continue;",
  "        attrs.push({ name: attr.name, value: String(attr.value || '').slice(0, 300) });",
  "      }",
  "    }",
  "    return {",
  "      selector: relativeSelector(target, row),",
  "      rowIndex: matchedRows.indexOf(row) + 1,",
  "      tag: target.tagName.toLowerCase(),",
  "      text: text,",
  "      html: html,",
  "      link: link,",
  "      image: image,",
  "      attrs: attrs,",
  "    };",
  "  }",
  "  document.addEventListener('click', function (event) {",
  "    event.preventDefault();",
  "    event.stopPropagation();",
  "    var target = event.target;",
  "    if (!target || target.nodeType !== 1) return;",
  "    if (mode === 'row') {",
  "      var selector = rowSelectorFor(target);",
  "      send({ type: 'row-picked', selector: selector, text: previewText(target.textContent) });",
  "      hoverEl = null;",
  "      scheduleDraw();",
  "    } else if (mode === 'field') {",
  "      var row = findRowFor(target);",
  "      if (!row) { send({ type: 'field-outside' }); return; }",
  "      var info = elementInfo(target, row);",
  "      info.type = 'field-picked';",
  "      send(info);",
  "      hoverEl = null;",
  "      scheduleDraw();",
  "    } else if (mode === 'advance') {",
  "      var anchor = target.closest ? target.closest('a[href]') : null;",
  "      if (!anchor) anchor = target;",
  "      send({ type: 'advance-picked', selector: rowSelectorFor(anchor) });",
  "      hoverEl = null;",
  "      scheduleDraw();",
  "    }",
  "  }, true);",
  "  document.addEventListener('submit', function (event) { event.preventDefault(); event.stopPropagation(); }, true);",
  "  document.addEventListener('mouseover', function (event) {",
  "    if (mode === 'idle') return;",
  "    var target = event.target;",
  "    if (!target || target.nodeType !== 1) return;",
  "    if (overlay && overlay.contains(target)) return;",
  "    hoverEl = target;",
  "    scheduleDraw();",
  "  }, true);",
  "  document.addEventListener('mouseleave', function () { hoverEl = null; scheduleDraw(); }, true);",
  "  window.addEventListener('scroll', function () { scheduleDraw(); }, true);",
  "  window.addEventListener('resize', function () { scheduleDraw(); });",
  "  window.addEventListener('message', function (event) {",
  "    if (event.source !== window.parent) return;",
  "    var data = event.data;",
  "    if (!data || data.channel !== 'ecom-manual-editor') return;",
  "    if (data.type === 'configure') configure(data);",
  "  });",
  "  if (document.readyState === 'loading') {",
  "    document.addEventListener('DOMContentLoaded', function () { send({ type: 'ready' }); });",
  "  } else {",
  "    send({ type: 'ready' });",
  "  }",
  "})();",
].join("\n");

const PICKER_NONCE = "ecom-manual-picker";

/**
 * The server returns a sanitised preview document with a strict CSP and no
 * site scripts. Our own picker is the only script allowed inside the sandboxed
 * srcDoc iframe; it reports clicks and candidate selectors to the editor via
 * postMessage and never navigates or submits anything.
 */
export function buildPreviewSrcDoc(previewHtml: string): string {
  let html = previewHtml.replace(
    /script-src\s+'none'/i,
    `script-src 'nonce-${PICKER_NONCE}'`,
  );
  // If a CSP without the exact script-src token is present, drop the meta so
  // the sandbox is still governed by the iframe sandbox attribute; site
  // scripts were already stripped by the server sanitiser.
  if (
    /Content-Security-Policy/i.test(html) &&
    !html.includes(`nonce-${PICKER_NONCE}`)
  ) {
    html = html.replace(
      /<meta[^>]+http-equiv=["']Content-Security-Policy["'][^>]*>/i,
      "",
    );
  }
  const injection = `<script nonce="${PICKER_NONCE}">${PICKER_SCRIPT}</script>`;
  const lower = html.toLowerCase();
  const bodyEnd = lower.lastIndexOf("</body>");
  if (bodyEnd >= 0) {
    return `${html.slice(0, bodyEnd)}${injection}${html.slice(bodyEnd)}`;
  }
  return `${html}${injection}`;
}
