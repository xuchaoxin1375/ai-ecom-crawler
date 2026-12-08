import { describe, expect, it } from "vitest";

import { levelRank, normalizeOutbound, parseProxyLog } from "./proxyLogs";

describe("parseProxyLog", () => {
  it("projects a proxy connection into source, target, rule and outbound", () => {
    const entry = parseProxyLog(
      "[TCP] 127.0.0.1:54642 --> example.com:80 match Match using PROXY[🇭🇰香港HKT|动态家宽1]",
      "info",
      7,
      1_700_000_000_000,
    );
    expect(entry).toMatchObject({
      id: 7,
      at: 1_700_000_000_000,
      level: "info",
      kind: "TCP",
      source: "127.0.0.1:54642",
      target: "example.com:80",
      rule: "Match",
      outbound: "PROXY · 🇭🇰香港HKT|动态家宽1",
    });
  });

  it("keeps RuleSet rules intact", () => {
    const entry = parseProxyLog(
      "[TCP] 127.0.0.1:51025 --> www.qq.com:443 match RuleSet(direct_domain) using DIRECT",
      "info",
      1,
    );
    expect(entry.rule).toBe("RuleSet(direct_domain)");
    expect(entry.outbound).toBe("DIRECT");
  });

  it("marks connection errors as failed outbound", () => {
    const entry = parseProxyLog(
      "[TCP] 127.0.0.1:60001 --> blocked.example:443 error: connection refused",
      "warning",
      2,
    );
    expect(entry.target).toBe("blocked.example:443");
    expect(entry.outbound).toBe("失败");
  });

  it("marks dial errors from the dial prefix", () => {
    const entry = parseProxyLog(
      "[TCP] dial example.com:443 (match DomainSuffix/example.com) error: timeout",
      "error",
      3,
    );
    expect(entry.target).toBe("example.com:443");
    expect(entry.outbound).toBe("拨号失败");
  });

  it("keeps unstructured kernel lines readable", () => {
    const entry = parseProxyLog(
      "[DNS] resolve example.com A from udp://1.1.1.1:53",
      "debug",
      4,
    );
    expect(entry.kind).toBe("DNS");
    expect(entry.target).toBe("");
    expect(entry.message).toBe("[DNS] resolve example.com A from udp://1.1.1.1:53");
  });

  it("handles payloads without a subsystem prefix", () => {
    const entry = parseProxyLog("Auth success from 127.0.0.1:57780", "debug", 5);
    expect(entry.kind).toBe("");
    expect(entry.message).toBe("Auth success from 127.0.0.1:57780");
  });
});

describe("levelRank", () => {
  it("orders levels for the minimum-level filter", () => {
    expect(levelRank("debug")).toBeLessThan(levelRank("info"));
    expect(levelRank("info")).toBeLessThan(levelRank("warning"));
    expect(levelRank("warning")).toBeLessThan(levelRank("error"));
  });
});

describe("normalizeOutbound", () => {
  it("splits the group/proxy bracket syntax", () => {
    expect(normalizeOutbound("PROXY[美国·洛杉矶|原生-1]")).toBe(
      "PROXY · 美国·洛杉矶|原生-1",
    );
    expect(normalizeOutbound("DIRECT")).toBe("DIRECT");
  });
});
