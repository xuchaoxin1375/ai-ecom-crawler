/**
 * 编解码工作台的纯逻辑核心：URL 百分号、Unicode 转义、HTML 实体、
 * JS 字符串转义、Base64、Hex 与摘要。
 *
 * 语义对齐后端 transforms 算子组（docs/60）：畸形转义原样保留、不吞普通
 * 反斜杠文本；URL 解码容错畸形 `%`；Base64 解码结果要求是合法 UTF-8，
 * 否则视为“这不是 Base64”的识别信号并报错。所有函数都不联网。
 */

export type CodecMode =
  "auto" | "url" | "unicode" | "html" | "escape" | "base64" | "hex" | "hash";

export type CodecDirection = "encode" | "decode";

export interface CodecOptions {
  /** URL 编码时把空格编为 `+`（对应后端 url_encode 的 plus_as_space）。 */
  urlEncodePlus: boolean;
  /** URL 解码时把 `+` 解读为空格（对应后端 url_decode 的 plus_as_space）。 */
  urlDecodePlus: boolean;
  /** Base64 编码使用 URL 安全字母表 -_（对应后端 base64_encode 的 urlsafe）。 */
  base64Urlsafe: boolean;
  /** JS 字符串编码时把非 ASCII 一并转义为 \uXXXX。 */
  escapeNonAscii: boolean;
  /** Hex 编码输出空格分隔的字节。 */
  hexSpace: boolean;
  /** HTML 编码时转义引号。 */
  htmlQuote: boolean;
}

export const DEFAULT_CODEC_OPTIONS: CodecOptions = {
  urlEncodePlus: false,
  urlDecodePlus: true,
  base64Urlsafe: false,
  escapeNonAscii: false,
  hexSpace: false,
  htmlQuote: true,
};

export interface CodecCandidate {
  id: string;
  label: string;
  value: string;
  /** 对应的后端 transforms 算子；无对应算子时为 null。 */
  op: string | null;
}

const encoder = new TextEncoder();
const HEX_DIGITS = "0123456789abcdefABCDEF";

function isHex(text: string): boolean {
  return text.length > 0 && [...text].every((ch) => HEX_DIGITS.includes(ch));
}

function utf8Bytes(text: string) {
  return encoder.encode(text);
}

function bytesToUtf8(bytes: Uint8Array, fatal: boolean): string {
  return new TextDecoder("utf-8", { fatal }).decode(bytes);
}

/** 代码点转 \uXXXX；增补平面字符输出代理对，与后端 unicode_encode 一致。 */
function unicodeEscapeChar(ch: string): string {
  const code = ch.codePointAt(0) ?? 0;
  if (code <= 0xffff) {
    return `\\u${code.toString(16).toUpperCase().padStart(4, "0")}`;
  }
  const offset = code - 0x10000;
  const high = 0xd800 + (offset >> 10);
  const low = 0xdc00 + (offset & 0x3ff);
  return `\\u${high.toString(16).toUpperCase().padStart(4, "0")}\\u${low
    .toString(16)
    .toUpperCase()
    .padStart(4, "0")}`;
}

// ---------------------------------------------------------------------------
// URL 百分号编解码
// ---------------------------------------------------------------------------

export function urlEncode(text: string, options: CodecOptions): string {
  const encoded = encodeURIComponent(text);
  return options.urlEncodePlus ? encoded.replace(/%20/g, "+") : encoded;
}

/**
 * 容错百分号解码：畸形 `%` 原样保留，非法 UTF-8 字节替换为 �，
 * 与后端 url_decode（errors=replace）一致。
 */
export function urlDecode(text: string, options: CodecOptions): string {
  let out = "";
  let pending: number[] = [];
  const flush = () => {
    if (pending.length) {
      out += bytesToUtf8(new Uint8Array(pending), false);
      pending = [];
    }
  };
  for (let i = 0; i < text.length; i += 1) {
    const ch = text[i];
    if (ch === "+" && options.urlDecodePlus) {
      flush();
      out += " ";
    } else if (ch === "%" && i + 2 < text.length && isHex(text.slice(i + 1, i + 3))) {
      pending.push(parseInt(text.slice(i + 1, i + 3), 16));
      i += 2;
    } else {
      flush();
      out += ch;
    }
  }
  flush();
  return out;
}

// ---------------------------------------------------------------------------
// Unicode / JS 字符串转义
// ---------------------------------------------------------------------------

const SIMPLE_ESCAPES: Record<string, string> = {
  n: "\n",
  r: "\r",
  t: "\t",
  b: "\b",
  f: "\f",
  v: "\v",
  "0": "\0",
  "\\": "\\",
  "/": "/",
  '"': '"',
  "'": "'",
};

/**
 * 解 \uXXXX（含代理对合并）、\u{...}、\UXXXXXXXX、\xXX 与简单转义、
 * 行连续（\<换行>）。畸形序列与未知转义原样保留，不吞普通反斜杠文本。
 */
export function decodeEscapes(text: string): string {
  let out = "";
  let i = 0;
  while (i < text.length) {
    const ch = text[i];
    if (ch !== "\\" || i + 1 >= text.length) {
      out += ch;
      i += 1;
      continue;
    }
    const next = text[i + 1];
    if (next === "u" && text[i + 2] === "{") {
      const end = text.indexOf("}", i + 3);
      const digits = end === -1 ? "" : text.slice(i + 3, end);
      if (
        end !== -1 &&
        digits.length >= 1 &&
        digits.length <= 6 &&
        isHex(digits) &&
        parseInt(digits, 16) <= 0x10ffff
      ) {
        out += String.fromCodePoint(parseInt(digits, 16));
        i = end + 1;
        continue;
      }
    } else if (
      next === "u" &&
      i + 6 <= text.length &&
      isHex(text.slice(i + 2, i + 6))
    ) {
      const code = parseInt(text.slice(i + 2, i + 6), 16);
      if (
        code >= 0xd800 &&
        code <= 0xdbff &&
        text[i + 6] === "\\" &&
        text[i + 7] === "u" &&
        i + 12 <= text.length &&
        isHex(text.slice(i + 8, i + 12))
      ) {
        const low = parseInt(text.slice(i + 8, i + 12), 16);
        if (low >= 0xdc00 && low <= 0xdfff) {
          out += String.fromCodePoint(
            0x10000 + ((code - 0xd800) << 10) + (low - 0xdc00),
          );
          i += 12;
          continue;
        }
      }
      out += String.fromCharCode(code);
      i += 6;
      continue;
    } else if (
      next === "U" &&
      i + 10 <= text.length &&
      isHex(text.slice(i + 2, i + 10))
    ) {
      const code = parseInt(text.slice(i + 2, i + 10), 16);
      if (code <= 0x10ffff) {
        out += String.fromCodePoint(code);
        i += 10;
        continue;
      }
    } else if (
      next === "x" &&
      i + 4 <= text.length &&
      isHex(text.slice(i + 2, i + 4))
    ) {
      out += String.fromCharCode(parseInt(text.slice(i + 2, i + 4), 16));
      i += 4;
      continue;
    } else if (next === "\n") {
      i += 2;
      continue;
    } else if (Object.prototype.hasOwnProperty.call(SIMPLE_ESCAPES, next)) {
      out += SIMPLE_ESCAPES[next];
      i += 2;
      continue;
    }
    out += "\\" + next;
    i += 2;
  }
  return out;
}

/** Unicode 编码：反斜杠与常用控制字符转义，其余非 ASCII / 控制字符转 \uXXXX。 */
export function unicodeEncode(text: string): string {
  let out = "";
  for (const ch of text) {
    if (ch === "\\") out += "\\\\";
    else if (ch === "\n") out += "\\n";
    else if (ch === "\r") out += "\\r";
    else if (ch === "\t") out += "\\t";
    else if (
      ch.codePointAt(0)! < 32 ||
      ch.codePointAt(0) === 127 ||
      ch.codePointAt(0)! > 127
    ) {
      out += unicodeEscapeChar(ch);
    } else {
      out += ch;
    }
  }
  return out;
}

const JS_NAMED_ESCAPES: Record<string, string> = {
  '"': '\\"',
  "\\": "\\\\",
  "\n": "\\n",
  "\r": "\\r",
  "\t": "\\t",
  "\b": "\\b",
  "\f": "\\f",
  "\v": "\\v",
};

/** JS 字符串编码：供双引号字符串内嵌；<>& 转 \uXXXX，可选非 ASCII 一并转义。 */
export function jsStringEncode(text: string, options: CodecOptions): string {
  let out = "";
  for (const ch of text) {
    const code = ch.codePointAt(0) ?? 0;
    if (Object.prototype.hasOwnProperty.call(JS_NAMED_ESCAPES, ch)) {
      out += JS_NAMED_ESCAPES[ch];
    } else if (ch === "<" || ch === ">" || ch === "&" || code < 32 || code === 127) {
      out += unicodeEscapeChar(ch);
    } else if (options.escapeNonAscii && code > 127) {
      out += unicodeEscapeChar(ch);
    } else {
      out += ch;
    }
  }
  return out;
}

// ---------------------------------------------------------------------------
// HTML 实体
// ---------------------------------------------------------------------------

export function htmlEncode(text: string, options: CodecOptions): string {
  let out = "";
  for (const ch of text) {
    if (ch === "&") out += "&amp;";
    else if (ch === "<") out += "&lt;";
    else if (ch === ">") out += "&gt;";
    else if (ch === '"' && options.htmlQuote) out += "&quot;";
    else if (ch === "'" && options.htmlQuote) out += "&#39;";
    else out += ch;
  }
  return out;
}

const NAMED_ENTITIES: Record<string, string> = {
  amp: "&",
  lt: "<",
  gt: ">",
  quot: '"',
  apos: "'",
  nbsp: "\u00a0",
  copy: "©",
  reg: "®",
  trade: "™",
  hellip: "…",
  mdash: "—",
  ndash: "–",
  lsquo: "‘",
  rsquo: "’",
  ldquo: "“",
  rdquo: "”",
  laquo: "«",
  raquo: "»",
  times: "×",
  divide: "÷",
  plusmn: "±",
  deg: "°",
  cent: "¢",
  pound: "£",
  yen: "¥",
  euro: "€",
  sect: "§",
  para: "¶",
  middot: "·",
  bull: "•",
  dagger: "†",
  Dagger: "‡",
  permil: "‰",
  prime: "′",
  Prime: "″",
  lsaquo: "‹",
  rsaquo: "›",
  oline: "‾",
  frasl: "⁄",
  iexcl: "¡",
  iquest: "¿",
  szlig: "ß",
  agrave: "à",
  aacute: "á",
  acirc: "â",
  atilde: "ã",
  auml: "ä",
  aring: "å",
  aelig: "æ",
  ccedil: "ç",
  egrave: "è",
  eacute: "é",
  ecirc: "ê",
  euml: "ë",
  igrave: "ì",
  iacute: "í",
  icirc: "î",
  iuml: "ï",
  ntilde: "ñ",
  ograve: "ò",
  oacute: "ó",
  ocirc: "ô",
  otilde: "õ",
  ouml: "ö",
  oslash: "ø",
  ugrave: "ù",
  uacute: "ú",
  ucirc: "û",
  uuml: "ü",
  yacute: "ý",
  yuml: "ÿ",
};

/** HTML 实体解码：浏览器走 textarea 解码全量命名实体，无 DOM 时用子集回退。 */
export function htmlDecode(text: string): string {
  if (typeof document !== "undefined") {
    const scratch = document.createElement("textarea");
    scratch.innerHTML = text;
    return scratch.value;
  }
  return text.replace(
    /&(#x[0-9a-fA-F]+|#\d+|[A-Za-z][A-Za-z0-9]*);/g,
    (match, body: string) => {
      if (body.startsWith("#x") || body.startsWith("#X")) {
        const code = parseInt(body.slice(2), 16);
        return code <= 0x10ffff ? String.fromCodePoint(code) : match;
      }
      if (body.startsWith("#")) {
        const code = parseInt(body.slice(1), 10);
        return code <= 0x10ffff ? String.fromCodePoint(code) : match;
      }
      return Object.prototype.hasOwnProperty.call(NAMED_ENTITIES, body)
        ? NAMED_ENTITIES[body]
        : match;
    },
  );
}

// ---------------------------------------------------------------------------
// Base64 / Hex
// ---------------------------------------------------------------------------

export function base64Encode(text: string, options: CodecOptions): string {
  const bytes = utf8Bytes(text);
  let binary = "";
  const CHUNK = 0x8000;
  for (let i = 0; i < bytes.length; i += CHUNK) {
    binary += String.fromCharCode(...bytes.subarray(i, i + CHUNK));
  }
  const encoded = btoa(binary);
  if (!options.base64Urlsafe) return encoded;
  return encoded.replace(/\+/g, "-").replace(/\//g, "_");
}

/**
 * Base64 解码：忽略空白、兼容缺失填充与 URL 安全字母表。
 * 非法字符或结果不是合法 UTF-8 时抛错（自动识别靠这个信号排除误判）。
 */
export function base64Decode(text: string): string {
  const compact = text.replace(/\s+/g, "");
  if (!compact) throw new Error("没有可解码的 Base64 内容。");
  let normalized = compact.replace(/-/g, "+").replace(/_/g, "/");
  if (!/^[A-Za-z0-9+/]*={0,2}$/.test(normalized)) {
    throw new Error("不是有效的 Base64 内容：包含 Base64 字母表之外的字符。");
  }
  normalized += "=".repeat(-normalized.length % 4);
  let binary: string;
  try {
    binary = atob(normalized);
  } catch {
    throw new Error("不是有效的 Base64 内容：填充不正确。");
  }
  const bytes = Uint8Array.from(binary, (ch) => ch.charCodeAt(0));
  try {
    return bytesToUtf8(bytes, true);
  } catch {
    throw new Error(
      "Base64 解码结果不是有效的 UTF-8 文本；它可能不是 UTF-8 的 Base64，或本来就不是 Base64。",
    );
  }
}

export function hexEncode(text: string, options: CodecOptions): string {
  const bytes = utf8Bytes(text);
  const parts = [...bytes].map((b) => b.toString(16).padStart(2, "0"));
  return options.hexSpace ? parts.join(" ") : parts.join("");
}

/** Hex 解码：忽略空白，兼容 \xNN 与 0x 前缀；结果按 UTF-8 容错解码。 */
export function hexDecode(text: string): string {
  const compact = text.replace(/\s+/g, "").replace(/\\x/gi, "").replace(/0x/gi, "");
  if (!compact) throw new Error("没有可解码的十六进制内容。");
  if (!/^[0-9a-fA-F]+$/.test(compact)) {
    throw new Error("不是有效的十六进制内容：包含十六进制字符之外的字符。");
  }
  if (compact.length % 2 !== 0) {
    throw new Error("十六进制内容长度为奇数：每个字节应为两位。");
  }
  const bytes = new Uint8Array(compact.length / 2);
  for (let i = 0; i < bytes.length; i += 1) {
    bytes[i] = parseInt(compact.slice(i * 2, i * 2 + 2), 16);
  }
  return bytesToUtf8(bytes, false);
}

// ---------------------------------------------------------------------------
// 摘要：MD5 纯实现 + SHA-1/SHA-256（SubtleCrypto）
// ---------------------------------------------------------------------------

const MD5_SHIFTS = [
  7, 12, 17, 22, 7, 12, 17, 22, 7, 12, 17, 22, 7, 12, 17, 22, 5, 9, 14, 20, 5, 9, 14,
  20, 5, 9, 14, 20, 5, 9, 14, 20, 4, 11, 16, 23, 4, 11, 16, 23, 4, 11, 16, 23, 4, 11,
  16, 23, 6, 10, 15, 21, 6, 10, 15, 21, 6, 10, 15, 21, 6, 10, 15, 21,
];
const MD5_K = Array.from({ length: 64 }, (_, i) =>
  Math.floor(Math.abs(Math.sin(i + 1)) * 2 ** 32),
);

function leftRotate(value: number, shift: number): number {
  return ((value << shift) | (value >>> (32 - shift))) >>> 0;
}

/** MD5（RFC 1321）纯实现，输入按 UTF-8 字节计算，输出小写十六进制。 */
export function md5Hex(text: string): string {
  const input = utf8Bytes(text);
  const bitLengthLow = (input.length * 8) >>> 0;
  const bitLengthHigh = Math.floor((input.length * 8) / 2 ** 32) >>> 0;
  const paddedLength = (((input.length + 8) >> 6) + 1) << 6;
  const msg = new Uint8Array(paddedLength);
  msg.set(input);
  msg[input.length] = 0x80;
  const view = new DataView(msg.buffer);
  view.setUint32(paddedLength - 8, bitLengthLow, true);
  view.setUint32(paddedLength - 4, bitLengthHigh, true);

  let a0 = 0x67452301;
  let b0 = 0xefcdab89;
  let c0 = 0x98badcfe;
  let d0 = 0x10325476;

  for (let offset = 0; offset < paddedLength; offset += 64) {
    const words: number[] = [];
    for (let i = 0; i < 16; i += 1) {
      words.push(view.getUint32(offset + i * 4, true));
    }
    let a = a0;
    let b = b0;
    let c = c0;
    let d = d0;
    for (let i = 0; i < 64; i += 1) {
      let f: number;
      let g: number;
      if (i < 16) {
        f = (b & c) | (~b & d);
        g = i;
      } else if (i < 32) {
        f = (d & b) | (~d & c);
        g = (5 * i + 1) % 16;
      } else if (i < 48) {
        f = b ^ c ^ d;
        g = (3 * i + 5) % 16;
      } else {
        f = c ^ (b | ~d);
        g = (7 * i) % 16;
      }
      const sum = (a + (f >>> 0) + MD5_K[i] + words[g]) >>> 0;
      const rotated = leftRotate(sum, MD5_SHIFTS[i]);
      a = d;
      d = c;
      c = b;
      b = (b + rotated) >>> 0;
    }
    a0 = (a0 + a) >>> 0;
    b0 = (b0 + b) >>> 0;
    c0 = (c0 + c) >>> 0;
    d0 = (d0 + d) >>> 0;
  }

  const digest = new Uint8Array(16);
  const out = new DataView(digest.buffer);
  out.setUint32(0, a0, true);
  out.setUint32(4, b0, true);
  out.setUint32(8, c0, true);
  out.setUint32(12, d0, true);
  return [...digest].map((b) => b.toString(16).padStart(2, "0")).join("");
}

/** SHA-1 / SHA-256，非安全上下文（无 SubtleCrypto）时抛错由页面提示。 */
export async function shaHex(
  text: string,
  algorithm: "SHA-1" | "SHA-256",
): Promise<string> {
  const subtle = globalThis.crypto?.subtle;
  if (!subtle) {
    throw new Error(
      "当前浏览器不支持 SHA 摘要计算（需要安全上下文，如 http://127.0.0.1 或 https）。",
    );
  }
  const digest = await subtle.digest(algorithm, utf8Bytes(text));
  return [...new Uint8Array(digest)]
    .map((b) => b.toString(16).padStart(2, "0"))
    .join("");
}

// ---------------------------------------------------------------------------
// 模式分发与自动识别
// ---------------------------------------------------------------------------

/** 当前模式+方向对应的后端 transforms 算子；Hex / 自动识别 / 哈希无对应算子。 */
export function backendOpFor(
  mode: CodecMode,
  direction: CodecDirection,
): string | null {
  switch (mode) {
    case "url":
      return direction === "encode" ? "url_encode" : "url_decode";
    case "unicode":
      return direction === "encode" ? "unicode_encode" : "unicode_decode";
    case "html":
      return direction === "encode" ? "html_encode" : "html_decode";
    case "escape":
      return direction === "encode" ? "js_string_encode" : "js_string_decode";
    case "base64":
      return direction === "encode" ? "base64_encode" : "base64_decode";
    default:
      return null;
  }
}

export function convert(
  mode: CodecMode,
  direction: CodecDirection,
  text: string,
  options: CodecOptions,
): string {
  if (mode === "hash") {
    throw new Error("哈希是单向摘要，请使用哈希模式查看结果。");
  }
  if (mode === "auto") {
    const candidates = detectCandidates(text);
    if (!candidates.length) {
      throw new Error("自动识别没有找到可解码的内容；可以手动选择具体模式再试。");
    }
    return candidates[0].value;
  }
  switch (mode) {
    case "url":
      return direction === "encode"
        ? urlEncode(text, options)
        : urlDecode(text, options);
    case "unicode":
      return direction === "encode" ? unicodeEncode(text) : decodeEscapes(text);
    case "html":
      return direction === "encode" ? htmlEncode(text, options) : htmlDecode(text);
    case "escape":
      return direction === "encode"
        ? jsStringEncode(text, options)
        : decodeEscapes(text);
    case "base64":
      return direction === "encode" ? base64Encode(text, options) : base64Decode(text);
    case "hex":
      return direction === "encode" ? hexEncode(text, options) : hexDecode(text);
    default:
      throw new Error("未知模式。");
  }
}

/** 综合解码：URL → 转义 → HTML 实体 循环至稳定（最多 5 轮），处理嵌套编码。 */
function combinedDecode(text: string): string {
  let current = text;
  for (let round = 0; round < 5; round += 1) {
    const next = htmlDecode(
      decodeEscapes(
        urlDecode(current, { ...DEFAULT_CODEC_OPTIONS, urlDecodePlus: true }),
      ),
    );
    if (next === current) break;
    current = next;
  }
  return current;
}

/**
 * 自动识别：依次尝试 URL、Base64、Hex、Unicode、HTML 实体与转义序列，
 * 成功的解码结果作为候选；综合解码（可处理嵌套编码）排在最前。
 */
export function detectCandidates(text: string): CodecCandidate[] {
  if (!text.trim()) return [];
  const found: CodecCandidate[] = [];
  const push = (id: string, label: string, op: string | null, value: string) => {
    if (value !== text && !found.some((c) => c.value === value)) {
      found.push({ id, label, value, op });
    }
  };

  if (/%[0-9a-fA-F]{2}/.test(text)) {
    push(
      "url",
      "URL 解码",
      "url_decode",
      urlDecode(text, { ...DEFAULT_CODEC_OPTIONS, urlDecodePlus: true }),
    );
  }

  const compactB64 = text.replace(/\s+/g, "");
  if (compactB64.length >= 4 && /^[A-Za-z0-9+/=_-]+$/.test(compactB64)) {
    try {
      push("base64", "Base64 解码", "base64_decode", base64Decode(text));
    } catch {
      // 不是 Base64（或不是 UTF-8 的 Base64），跳过该候选。
    }
  }

  const hexDigits = text.replace(/[\s\\]|0x/gi, "");
  if (
    /^[0-9a-fA-F\\x\s]+$/i.test(text) &&
    hexDigits.length >= 2 &&
    hexDigits.length % 2 === 0 &&
    /^[0-9a-fA-F]+$/.test(hexDigits)
  ) {
    try {
      push("hex", "Hex 解码", null, hexDecode(text));
    } catch {
      // 跳过该候选。
    }
  }

  if (/\\u[0-9a-fA-F]{4}|\\u\{|\\U[0-9a-fA-F]{8}|\\x[0-9a-fA-F]{2}/.test(text)) {
    push("unicode", "Unicode 解码", "unicode_decode", decodeEscapes(text));
  }

  if (/&(#x[0-9a-fA-F]+|#\d+|[A-Za-z][A-Za-z0-9]*);/.test(text)) {
    push("html", "HTML 实体解码", "html_decode", htmlDecode(text));
  }

  if (/\\[nrtbfv0"'\\/]/.test(text)) {
    push("escape", "转义字符解码", "js_string_decode", decodeEscapes(text));
  }

  const combined = combinedDecode(text);
  if (combined !== text && !found.some((c) => c.value === combined)) {
    found.unshift({ id: "combined", label: "综合解码", value: combined, op: null });
  }
  return found;
}

/** 输入/输出统计：字符数（码点）与 UTF-8 字节数。 */
export function textStats(text: string): { chars: number; bytes: number } {
  return { chars: [...text].length, bytes: utf8Bytes(text).length };
}
