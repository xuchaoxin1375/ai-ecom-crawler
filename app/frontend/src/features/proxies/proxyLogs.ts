/**
 * Parsing helpers for the mihomo `/logs` stream.
 *
 * mihomo emits plain text payloads such as:
 *   [TCP] 127.0.0.1:54642 --> example.com:80 match RuleSet(direct_domain) using DIRECT
 *   [TCP] 127.0.0.1:51025 --> www.qq.com:443 match Match using PROXY[🇭🇰香港HKT|动态家宽1]
 *
 * The panel keeps the raw payload for every row because kernel messages change
 * between mihomo versions; structured columns are a best-effort projection.
 */

export const PROXY_LOG_LIMIT = 500;

export const PROXY_LOG_LEVELS = ["debug", "info", "warning", "error"] as const;

export type ProxyLogLevel = (typeof PROXY_LOG_LEVELS)[number];

export interface ProxyLogEntry {
  /** Monotonic id assigned by the page; kernel payloads carry no timestamp. */
  id: number;
  /** Browser receive time in epoch milliseconds. */
  at: number;
  /** Message type from the stream envelope (debug/info/warning/error). */
  level: string;
  /** Protocol or subsystem read from the `[TCP]`/`[DNS]` prefix. */
  kind: string;
  source: string;
  target: string;
  rule: string;
  outbound: string;
  /** Original payload, always kept for copy and version differences. */
  message: string;
}

const PREFIX_RE = /^\[([^\]]+)\]\s*([\s\S]*)$/;
const MATCH_RE = /^(\S+)\s*-->\s*(\S+)\s+match\s+(.+?)\s+using\s+(.+)$/;
const TARGET_ERROR_RE = /^(\S+)\s*-->\s*(\S+)\s+error:\s*(.+)$/;
const DIAL_ERROR_RE = /^dial\s+(\S+)(?:\s+\([^)]*\))?\s+error:\s*(.+)$/;

/** Turn `PROXY[name]` into `PROXY · name` for a compact column. */
export function normalizeOutbound(value: string): string {
  const trimmed = value.trim();
  const bracket = trimmed.match(/^([A-Za-z]+)\[(.*)\]$/);
  if (!bracket) return trimmed;
  return `${bracket[1]} · ${bracket[2]}`;
}

export function levelLabel(level: string): string {
  switch (level) {
    case "debug":
      return "调试";
    case "info":
      return "信息";
    case "warning":
      return "警告";
    case "error":
      return "错误";
    default:
      return level || "—";
  }
}

export function levelRank(level: string): number {
  switch (level) {
    case "debug":
      return 0;
    case "info":
      return 1;
    case "warning":
      return 2;
    case "error":
      return 3;
    default:
      return 1;
  }
}

export function parseProxyLog(
  payload: string,
  level: string,
  id: number,
  at: number = Date.now(),
): ProxyLogEntry {
  const message = payload.trim();
  const base: ProxyLogEntry = {
    id,
    at,
    level,
    kind: "",
    source: "",
    target: "",
    rule: "",
    outbound: "",
    message,
  };
  const prefix = message.match(PREFIX_RE);
  if (!prefix) return base;

  const kind = prefix[1].trim();
  const body = prefix[2].trim();
  const matched = body.match(MATCH_RE);
  if (matched) {
    return {
      ...base,
      kind,
      source: matched[1],
      target: matched[2],
      rule: matched[3],
      outbound: normalizeOutbound(matched[4]),
    };
  }
  const connectError = body.match(TARGET_ERROR_RE);
  if (connectError) {
    return {
      ...base,
      kind,
      source: connectError[1],
      target: connectError[2],
      outbound: "失败",
    };
  }
  const dialError = body.match(DIAL_ERROR_RE);
  if (dialError) {
    return {
      ...base,
      kind,
      target: dialError[1],
      outbound: "拨号失败",
    };
  }
  return { ...base, kind };
}
