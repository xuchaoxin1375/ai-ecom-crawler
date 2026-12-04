import type { NetworkSettings } from "./types";

export function normalizeNetworkSettings(settings: NetworkSettings): NetworkSettings {
  let proxy = settings.proxy?.trim() || undefined;
  let browserDownloadHost = settings.browserDownloadHost?.trim() || undefined;
  if (proxy && !/^[a-z][a-z0-9+.-]*:\/\//i.test(proxy)) proxy = `http://${proxy}`;
  if (
    browserDownloadHost &&
    !/^[a-z][a-z0-9+.-]*:\/\//i.test(browserDownloadHost)
  ) {
    browserDownloadHost = `https://${browserDownloadHost}`;
  }
  if (proxy) {
    const parsed = new URL(proxy);
    if (!["http:", "https:", "socks5:"].includes(parsed.protocol)) {
      throw new Error("代理只支持 http、https 或 socks5 地址。");
    }
  }
  if (browserDownloadHost) {
    const parsed = new URL(browserDownloadHost);
    if (!["http:", "https:"].includes(parsed.protocol)) {
      throw new Error("浏览器下载源必须是 http 或 https 地址。");
    }
  }
  return { proxy, browserDownloadHost };
}
