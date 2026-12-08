import { formatBytes, formatNumber, formatTime } from "../../lib/format";
import type {
  ProxyFreshness,
  ProxyListenerMapping,
  ProxyNodeHealth,
  ProxyInstanceStatus,
  ProxyWebshareProxy,
  ProxyWebshareStatus,
} from "../../lib/api";

type Tone = "neutral" | "success" | "warning" | "danger" | "info";

export function proxyKey(proxy: ProxyWebshareProxy): string {
  return proxy.id || `${proxy.address}:${proxy.port}`;
}

const INSTANCE_TONES: Record<ProxyInstanceStatus, Tone> = {
  online: "success",
  degraded: "warning",
  offline: "danger",
  unknown: "neutral",
};

const HEALTH_TONES: Record<ProxyNodeHealth, Tone> = {
  alive: "success",
  failed: "danger",
  untested: "warning",
  disabled: "neutral",
};

const FRESHNESS_TONES: Record<ProxyFreshness, Tone> = {
  fresh: "success",
  stale: "warning",
  error: "danger",
  unknown: "neutral",
};

const WEBSHARE_TONES: Record<ProxyWebshareStatus, Tone> = {
  active: "success",
  bandwidth_limit: "warning",
  auth_error: "danger",
  rate_limited: "warning",
  timeout: "danger",
  unknown: "neutral",
};

export function instanceStatusLabel(status: ProxyInstanceStatus): string {
  return {
    online: "在线",
    degraded: "部分可用",
    offline: "离线",
    unknown: "未探测",
  }[status];
}

export function instanceStatusTone(status: ProxyInstanceStatus): Tone {
  return INSTANCE_TONES[status];
}

export function healthLabel(health: ProxyNodeHealth): string {
  return {
    alive: "可用",
    failed: "失败",
    untested: "未测速",
    disabled: "禁用",
  }[health];
}

export function healthTone(health: ProxyNodeHealth): Tone {
  return HEALTH_TONES[health];
}

export function providerFreshnessLabel(freshness: ProxyFreshness): string {
  return {
    fresh: "已更新",
    stale: "待更新",
    error: "更新失败",
    unknown: "未知",
  }[freshness];
}

export function providerFreshnessTone(freshness: ProxyFreshness): Tone {
  return FRESHNESS_TONES[freshness];
}

export function webshareStatusLabel(status: ProxyWebshareStatus): string {
  return {
    active: "正常",
    bandwidth_limit: "带宽或套餐限制",
    auth_error: "API key 无效",
    rate_limited: "请求限流",
    timeout: "请求超时",
    unknown: "未知",
  }[status];
}

export function webshareStatusTone(status: ProxyWebshareStatus): Tone {
  return WEBSHARE_TONES[status];
}

export function modeLabel(mode: string): string {
  return (
    {
      rule: "规则",
      global: "全局",
      direct: "直连",
    }[mode] ??
    (mode || "—")
  );
}

export function groupTypeLabel(type: string): string {
  return (
    {
      Selector: "手动选择",
      URLTest: "自动测速",
      Fallback: "故障转移",
      LoadBalance: "负载均衡",
      Relay: "链式",
      GLOBAL: "全局",
    }[type] ?? type
  );
}

export function listenerMappingLabel(mapping: ProxyListenerMapping): string {
  return {
    bound: "显式绑定",
    rule: "按规则",
    rules: "规则分流",
    unknown: "未知",
  }[mapping];
}

export function countryLabel(code: string, fallback = "—"): string {
  if (!code) return fallback;
  return (
    {
      US: "美国",
      GB: "英国",
      DE: "德国",
      FR: "法国",
      IT: "意大利",
      ES: "西班牙",
      EU: "欧洲",
      JP: "日本",
      HK: "香港",
      SG: "新加坡",
      TH: "泰国",
      RU: "俄罗斯",
      TW: "台湾",
    }[code] ?? code
  );
}

export function formatRate(value: number | null | undefined): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return `${formatBytes(Math.round(value))}/s`;
}

export function formatPercent(value: number | null | undefined, digits = 1): string {
  if (value === null || value === undefined || Number.isNaN(value)) return "—";
  return `${(value * 100).toFixed(digits)}%`;
}

export function formatDelay(value: number | null | undefined): string {
  if (value === null || value === undefined || value <= 0) return "—";
  return `${formatNumber(value)} ms`;
}

export function formatCount(value: number | null | undefined): string {
  if (value === null || value === undefined) return "—";
  return formatNumber(value);
}

export function formatTimestamp(value: string | null | undefined): string {
  return formatTime(value, true);
}

export function formatDate(value: string | null | undefined): string {
  if (!value) return "—";
  const date = new Date(value);
  if (Number.isNaN(date.getTime())) return value;
  const pad = (part: number) => String(part).padStart(2, "0");
  return `${date.getFullYear()}-${pad(date.getMonth() + 1)}-${pad(date.getDate())}`;
}

export function formatSubscriptionExpire(value: string | null | undefined): string {
  if (!value) return "—";
  return formatTime(value);
}

export function planStatusLabel(status: string | null | undefined): string {
  if (!status) return "未知";
  return (
    {
      active: "生效中",
      cancelled: "已取消",
      expired: "已过期",
      trialing: "试用中",
    }[status] ?? status
  );
}
