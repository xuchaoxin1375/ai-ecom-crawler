import { describe, expect, it } from "vitest";

import { normalizeNetworkSettings } from "./network";

describe("normalizeNetworkSettings", () => {
  it("adds missing schemes and clears empty values", () => {
    expect(
      normalizeNetworkSettings({
        proxy: "127.0.0.1:7890",
        browserDownloadHost: "cdn.npmmirror.com/binaries/playwright",
      }),
    ).toEqual({
      proxy: "http://127.0.0.1:7890",
      browserDownloadHost: "https://cdn.npmmirror.com/binaries/playwright",
    });
    expect(normalizeNetworkSettings({ proxy: " ", browserDownloadHost: "" })).toEqual({
      proxy: undefined,
      browserDownloadHost: undefined,
    });
  });

  it("keeps supported proxy schemes and rejects unsupported ones", () => {
    expect(normalizeNetworkSettings({ proxy: "socks5://127.0.0.1:1080" }).proxy).toBe(
      "socks5://127.0.0.1:1080",
    );
    expect(() => normalizeNetworkSettings({ proxy: "file:///tmp/proxy" })).toThrow(
      /代理只支持/,
    );
    expect(() =>
      normalizeNetworkSettings({ browserDownloadHost: "ftp://example.test/playwright" }),
    ).toThrow(/浏览器下载源/);
  });
});
