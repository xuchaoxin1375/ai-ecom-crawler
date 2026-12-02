import { parseDocument } from "yaml";

const MAX_FORMAT_CHARS = 256 * 1024;

/**
 * Display-only YAML beautifier. `parseDocument` keeps comments, key order,
 * anchors and block styles; the viewer's source view still shows the hashed
 * file. Returning null keeps the raw source in place when the input cannot be
 * round-tripped safely.
 */
export function formatYaml(code: string): string | null {
  if (!code.trim() || code.length > MAX_FORMAT_CHARS) return null;
  try {
    const document = parseDocument(code, { prettyErrors: false });
    if (document.errors.length > 0) return null;
    const formatted = document.toString({ indent: 2, lineWidth: 0 }).trimEnd();
    return formatted || null;
  } catch {
    return null;
  }
}
