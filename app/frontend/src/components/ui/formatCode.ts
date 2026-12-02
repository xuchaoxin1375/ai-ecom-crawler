const INLINE_TAGS = new Set([
  "a",
  "abbr",
  "b",
  "bdi",
  "bdo",
  "br",
  "cite",
  "code",
  "data",
  "dfn",
  "em",
  "i",
  "img",
  "input",
  "kbd",
  "label",
  "mark",
  "q",
  "s",
  "samp",
  "small",
  "span",
  "strong",
  "sub",
  "sup",
  "time",
  "u",
  "var",
  "wbr",
]);

const VOID_TAGS = new Set([
  "area",
  "base",
  "br",
  "col",
  "embed",
  "hr",
  "img",
  "input",
  "link",
  "meta",
  "param",
  "source",
  "track",
  "wbr",
]);

const MAX_FORMAT_CHARS = 256 * 1024;
const INDENT = "  ";

function escapeText(value: string) {
  return value.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
}

function escapeAttribute(value: string) {
  return escapeText(value).replace(/"/g, "&quot;");
}

function tagName(element: Element) {
  return element.tagName.toLowerCase();
}

function openingTag(element: Element) {
  const tag = tagName(element);
  const attributes = Array.from(element.attributes)
    .map((attribute) =>
      attribute.value
        ? ` ${attribute.name}="${escapeAttribute(attribute.value)}"`
        : ` ${attribute.name}`,
    )
    .join("");
  return `<${tag}${attributes}>`;
}

function serializeInline(node: Node): string {
  if (node.nodeType === 3) {
    return escapeText((node.textContent ?? "").replace(/\s+/g, " "));
  }
  if (node.nodeType === 8) {
    return `<!--${node.textContent ?? ""}-->`;
  }
  if (node.nodeType !== 1) return "";

  const element = node as Element;
  const tag = tagName(element);
  const open = openingTag(element);
  if (VOID_TAGS.has(tag)) return open;
  const children = Array.from(element.childNodes).map(serializeInline).join("");
  return `${open}${children}</${tag}>`;
}

function formatHtml(code: string): string {
  const template = document.createElement("template");
  template.innerHTML = code;
  const lines: string[] = [];

  function pushNode(node: Node, depth: number) {
    const prefix = INDENT.repeat(depth);
    if (node.nodeType === 3) {
      const text = (node.textContent ?? "").replace(/\s+/g, " ").trim();
      if (text) lines.push(prefix + escapeText(text));
      return;
    }
    if (node.nodeType === 8) {
      lines.push(prefix + `<!--${node.textContent ?? ""}-->`);
      return;
    }
    if (node.nodeType !== 1) return;

    const element = node as Element;
    const tag = tagName(element);
    const open = openingTag(element);
    const close = `</${tag}>`;
    if (VOID_TAGS.has(tag)) {
      lines.push(prefix + open);
      return;
    }

    const childNodes = Array.from(element.childNodes);
    const hasBlockChild = childNodes.some(
      (child) => child.nodeType === 1 && !INLINE_TAGS.has(tagName(child as Element)),
    );
    if (!hasBlockChild) {
      const inline = serializeInline(element).replace(/\s+/g, " ").trim();
      lines.push(prefix + (inline || `${open}${close}`));
      return;
    }

    lines.push(prefix + open);
    for (const child of childNodes) {
      if (child.nodeType === 1 && !INLINE_TAGS.has(tagName(child as Element))) {
        pushNode(child, depth + 1);
      } else {
        const inline = serializeInline(child).replace(/\s+/g, " ").trim();
        if (inline) lines.push(INDENT.repeat(depth + 1) + inline);
      }
    }
    lines.push(prefix + close);
  }

  for (const child of Array.from(template.content.childNodes)) {
    pushNode(child, 0);
  }
  return lines.join("\n").trim();
}

/**
 * Returns the formatted view for languages with a synchronous formatter. JSON
 * is re-serialized; HTML is rebuilt as a readable fragment. YAML uses the
 * separately loaded `formatYaml` document round-trip so this module does not
 * pay for the YAML serializer.
 */
export function formatCode(
  code: string,
  language: "json" | "yaml" | "html" | "text",
): string | null {
  if (code.length > MAX_FORMAT_CHARS) return null;
  if (language === "json") {
    try {
      return JSON.stringify(JSON.parse(code), null, 2);
    } catch {
      return null;
    }
  }
  if (language === "html") {
    try {
      const formatted = formatHtml(code);
      return formatted || null;
    } catch {
      return null;
    }
  }
  return null;
}
