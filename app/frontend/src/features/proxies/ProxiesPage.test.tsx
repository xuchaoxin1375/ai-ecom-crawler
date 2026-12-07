import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";

import type {
  ProxyOverview,
  ProxySettingsView,
  ProxySnapshot,
  ProxyWebshareConfigPreview,
  ProxyWebshareConfigView,
  ProxyWebshareView,
} from "../../lib/api";
import { renderPage } from "../../test/renderPage";
import { systemInfo } from "../../test/settingsTestUtils";
import { ProxiesPage } from "./ProxiesPage";

const instance = {
  id: "mh-1",
  label: "mihomo/ch",
  controller: "http://127.0.0.1:19097",
  status: "online" as const,
  kind: "mihomo",
  client: "mihomo",
  pid: 13120,
  mixed_port: 17897,
  version: "v1.19.33",
  meta: true,
  listener_count: 1,
  source: "process",
  last_seen: "2026-12-07T08:11:50Z",
  last_error: "",
  secret_set: true,
};

const overview: ProxyOverview = {
  instances: [
    {
      ...instance,
      download_rate: 1024,
      upload_rate: 512,
      active_connections: 1,
    },
  ],
  totals: {
    instances: 1,
    online: 1,
    active_connections: 1,
    download_rate: 1024,
    upload_rate: 512,
  },
  webshare: null,
  errors: {},
  discovered_at: "2026-12-07T08:11:50Z",
};

const snapshot: ProxySnapshot = {
  instance,
  config: { mode: "rule", allow_lan: false, tun_enabled: false },
  listeners: [
    {
      name: "crawler-us",
      port: 17211,
      protocol: "mixed",
      listen: "127.0.0.1",
      udp: true,
      country: "US",
      bound_group: "美国-LB",
      mapping: "rule",
      active_connections: 1,
    },
  ],
  groups: [
    {
      name: "G",
      type: "Selector",
      now: "a",
      member_count: 2,
      alive_count: 1,
      untested_count: 0,
      failed_count: 1,
      disabled_count: 0,
      test_url: "",
      interval: null,
      strategy: null,
      hash_key: null,
      members: [
        { name: "a", health: "alive", delay: 10 },
        { name: "b", health: "failed", delay: null },
      ],
      members_truncated: false,
    },
  ],
  providers: [
    {
      name: "online-sub1",
      vehicle_type: "HTTP",
      type: "Proxy",
      node_count: 81,
      updated_at: "2026-12-07T03:33:44Z",
      subscription: {
        upload: 1,
        download: 2,
        total: 3,
        expire: "2027-02-19T01:09:35Z",
      },
      freshness: "fresh",
      test_url: "",
      interval: 43200,
    },
  ],
  traffic: {
    download_total: 1000,
    upload_total: 500,
    download_rate: 1024,
    upload_rate: 512,
    sampled_at: "2026-12-07T08:11:51Z",
    active_connections: 1,
  },
  traffic_history: [
    {
      sampled_at: "2026-12-07T08:11:46Z",
      download_rate: 900,
      upload_rate: 400,
      download_total: 900,
      upload_total: 400,
      active_connections: 1,
    },
    {
      sampled_at: "2026-12-07T08:11:51Z",
      download_rate: 1024,
      upload_rate: 512,
      download_total: 1000,
      upload_total: 500,
      active_connections: 1,
    },
  ],
  connections: [
    {
      id: "c1",
      host: "example.com",
      network: "tcp",
      type: "HTTP",
      chains: ["G", "a"],
      rule: "MATCH",
      rule_payload: "",
      download: 30,
      upload: 2,
      start: "2026-12-07T08:00:00Z",
      inbound_name: "crawler-us",
      inbound_port: 17211,
    },
  ],
  errors: {},
  collected_at: "2026-12-07T08:11:51Z",
};

const webshareView: ProxyWebshareView = {
  configured: true,
  settings: {
    configured: true,
    api_key_masked: "****test",
    download_url_masked: "",
    outbound_proxy_masked: "",
    refresh_interval: 900,
    enabled: true,
    source: "private",
  },
  pool: {
    plan_id: "15087365",
    source: "api",
    fetched_at: "2026-12-07T08:11:50Z",
    total: 2,
    valid: 2,
    groups: [
      {
        key: "all",
        label: "全部",
        countries: ["US", "DE"],
        total: 2,
        valid: 2,
        share: 1,
        last_verification: "2026-12-07T07:41:14Z",
        cities: { A: 1, B: 1 },
        asn_count: 1,
      },
      {
        key: "us",
        label: "美国",
        countries: ["US"],
        total: 1,
        valid: 1,
        share: 0.5,
        last_verification: "2026-12-07T07:41:14Z",
        cities: { A: 1 },
        asn_count: 1,
      },
      {
        key: "eu",
        label: "欧洲",
        countries: ["DE"],
        total: 1,
        valid: 1,
        share: 0.5,
        last_verification: "2026-12-07T07:41:14Z",
        cities: { B: 1 },
        asn_count: 1,
      },
      {
        key: "de",
        label: "德国",
        countries: ["DE"],
        total: 1,
        valid: 1,
        share: 0.5,
        last_verification: "2026-12-07T07:41:14Z",
        cities: { B: 1 },
        asn_count: 1,
      },
    ],
    plan: {
      id: 15087365,
      status: "active",
      bandwidth_limit_gb: 250,
      proxy_count: 100,
      proxy_type: "shared",
    },
    subscription: {
      plan: 15087365,
      will_renew: true,
      start_date: "2026-12-04T03:48:27Z",
      end_date: "2027-01-03T03:48:27Z",
    },
    stats: {
      bandwidth_total: 1024,
      bandwidth_limit_bytes: 1024 * 1024,
      used_ratio: 0.1,
      requests_total: 100,
      requests_successful: 98,
      requests_failed: 2,
      last_request_sent_at: "2026-12-07T07:40:21Z",
      bandwidth_warning: false,
    },
    list_status: { state: "completed", is_proxy_used: true },
    status: "active",
    proxies: [
      {
        id: "1",
        address: "1.2.*.*",
        port: 8000,
        country: "US",
        city: "A",
        asn: "AS-Test",
        asn_number: 64500,
        valid: true,
        last_verification: "2026-12-07T07:41:14Z",
      },
      {
        id: "2",
        address: "5.6.*.*",
        port: 8001,
        country: "DE",
        city: "B",
        asn: "AS-Test",
        asn_number: 64500,
        valid: true,
        last_verification: "2026-12-07T07:41:14Z",
      },
    ],
  },
  error: null,
};

const settingsView: ProxySettingsView = {
  webshare: webshareView.settings,
  instances: [],
};

const configView: ProxyWebshareConfigView = {
  target: {
    id: "mh-webshare",
    label: "mihomo/webshare",
    controller: "http://127.0.0.1:19397",
    status: "online",
    config_path: "C:/runtime/webshare.generated.yaml",
    mixed_port: 17397,
    pid: 7840,
    listener_count: 2,
  },
  generated: false,
  applied: false,
  rolled_back: false,
  provider_nodes: 0,
  provider_path: "",
  config_path: "",
  runtime_config_path: "",
  live_config_path: "C:/runtime/webshare.generated.yaml",
  state: null,
  backups: [],
  pool_fetched_at: "2026-12-07T08:11:50Z",
  provider_refreshed_at: "",
  provider_stale: false,
  warnings: [],
};

const configPreview: ProxyWebshareConfigPreview = {
  target: configView.target!,
  summary: {
    provider_nodes: 2,
    by_country: { US: 2 },
    groups: [
      {
        key: "all",
        name: "WEBSHARE-ALL",
        label: "全部",
        port: 17400,
        countries: [],
        filter: "",
        nodes: 2,
      },
      {
        key: "us",
        name: "WEBSHARE-US",
        label: "美国",
        port: 17401,
        countries: ["US"],
        filter: "ws-us-",
        nodes: 2,
      },
    ],
    listeners: [
      {
        name: "webshare-all",
        type: "mixed",
        port: 17400,
        listen: "127.0.0.1",
        udp: false,
        proxy: "WEBSHARE-ALL",
      },
      {
        name: "webshare-us",
        type: "mixed",
        port: 17401,
        listen: "127.0.0.1",
        udp: false,
        proxy: "WEBSHARE-US",
      },
    ],
    mixed_port: 17397,
    controller: "127.0.0.1:19397",
    provider_path: "C:/data/proxy/webshare/webshare-provider.yaml",
    config_hash: "abc",
    provider_hash: "def",
    warnings: [],
    skipped: [],
  },
  conflicts: [],
  validation: { ok: true, skipped: false, output: "ok" },
  provider_path: "C:/runtime/webshare-provider.yaml",
  config_path: "C:/data/proxy/webshare/config.yaml",
  runtime_config_path: "C:/runtime/webshare.generated.yaml",
  live_config_path: "C:/runtime/webshare.generated.yaml",
};

function response(data: unknown): Response {
  return Response.json(data);
}

function installFetch() {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const raw = String(input);
    const path = raw.split("?")[0];
    const method = init?.method ?? "GET";
    if (path === "/api/system") return response(systemInfo());
    if (path === "/api/proxies/overview") return response(overview);
    if (path === "/api/proxies/instances/mh-1/actions" && method === "POST") {
      const body = JSON.parse(String(init?.body ?? "{}")) as { action: string };
      return response({ ok: true, action: body.action, result: {} });
    }
    if (path === "/api/proxies/instances/mh-1") return response(snapshot);
    if (path === "/api/proxies/instances")
      return response({ instances: overview.instances });
    if (path === "/api/proxies/webshare/refresh" && method === "POST")
      return response(webshareView);
    if (path === "/api/proxies/webshare/test" && method === "POST") {
      return response({ test: { plan: { status: "active" } } });
    }
    if (path === "/api/proxies/webshare/settings") {
      return response(settingsView);
    }
    if (path.endsWith("/test") && path.includes("/webshare/nodes/")) {
      return response({
        test: {
          proxy_id: path.split("/").at(-2),
          ok: true,
          latency_ms: 42,
          exit_ip: "1.2.3.4",
          tested_at: "2026-12-07T08:11:52Z",
        },
      });
    }
    if (path === "/api/proxies/webshare/config") return response(configView);
    if (path === "/api/proxies/webshare/groups/preview" && method === "POST") {
      return response(configPreview);
    }
    if (path === "/api/proxies/webshare/groups/apply" && method === "POST") {
      return response({
        ok: true,
        summary: configPreview.summary,
        validation: configPreview.validation,
      });
    }
    if (path === "/api/proxies/webshare/groups/rollback" && method === "POST") {
      return response({ ok: true, backup: "20261207T000000Z" });
    }
    if (path === "/api/proxies/webshare/provider/refresh" && method === "POST") {
      return response({ ok: true, provider_nodes: 2 });
    }
    if (path === "/api/proxies/webshare") return response(webshareView);
    if (path === "/api/proxies/manual-instances") return response({ instances: [] });
    throw new Error(`unexpected fetch: ${method} ${raw}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("ProxiesPage", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it("renders instances, listeners, groups and Webshare groups", async () => {
    installFetch();
    renderPage("/proxies", "/proxies", <ProxiesPage />);

    expect(
      await screen.findByRole("heading", { name: "代理监控" }),
    ).toBeInTheDocument();
    expect(await screen.findByText("mihomo/ch")).toBeInTheDocument();
    await screen.findByRole("tab", { name: /监听/ });
    (await screen.findByRole("tab", { name: /监听/ })).click();
    expect(await screen.findByText("crawler-us")).toBeInTheDocument();

    (await screen.findByRole("tab", { name: /分组/ })).click();
    expect(await screen.findByText("G")).toBeInTheDocument();
    expect(
      screen.queryByRole("heading", { name: "Webshare 账号与池" }),
    ).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("tab", { name: "代理池" }));
    expect(
      await screen.findByRole("heading", { name: "Webshare 账号与池" }),
    ).toBeInTheDocument();

    const usChip = await screen.findByRole("button", { name: /美国\s*1/ });
    usChip.click();
    await waitFor(() => {
      expect(screen.getByText("1.2.*.*:8000")).toBeInTheDocument();
      expect(screen.queryByText("5.6.*.*:8001")).not.toBeInTheDocument();
    });
  });

  it("previews and applies the Webshare mihomo config", async () => {
    const fetchMock = installFetch();
    renderPage("/proxies", "/proxies?tab=pools", <ProxiesPage />);

    fireEvent.click(await screen.findByRole("button", { name: "预览配置" }));
    expect(await screen.findByText("配置预览")).toBeInTheDocument();
    expect(await screen.findByText("WEBSHARE-US")).toBeInTheDocument();
    expect(screen.getByText("mihomo 校验通过")).toBeInTheDocument();

    const applyButtons = screen.getAllByRole("button", {
      name: "应用并重载",
    });
    fireEvent.click(applyButtons.at(-1)!);
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "应用并重载" }));
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          ([input, init]) =>
            String(input).includes("/api/proxies/webshare/groups/apply") &&
            (init as RequestInit | undefined)?.method === "POST",
        ),
      ).toBe(true);
    });
  });

  it("tests one Webshare node on demand", async () => {
    const fetchMock = installFetch();
    renderPage("/proxies", "/proxies?tab=pools", <ProxiesPage />);

    const testButtons = await screen.findAllByRole("button", { name: "测试" });
    fireEvent.click(testButtons[0]);
    await waitFor(() => {
      expect(
        fetchMock.mock.calls.some(
          ([input, init]) =>
            String(input).includes("/api/proxies/webshare/nodes/1/test") &&
            (init as RequestInit | undefined)?.method === "POST",
        ),
      ).toBe(true);
    });
    expect((await screen.findAllByText(/42 ms/)).length).toBeGreaterThan(0);
  });

  it("submits a native group selection action", async () => {
    const fetchMock = installFetch();
    renderPage("/proxies", "/proxies", <ProxiesPage />);
    await screen.findByText("mihomo/ch");
    (await screen.findByRole("tab", { name: /分组/ })).click();
    const select = await screen.findByLabelText("切换 G 节点");
    fireEvent.change(select, { target: { value: "b" } });
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/proxies/instances/mh-1/actions",
        expect.objectContaining({ method: "POST" }),
      );
    });
  });

  it("shows read-only state without write actions", async () => {
    const info = systemInfo();
    info.runtime.read_only = true;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const path = String(input).split("?")[0];
        if (path === "/api/system") return response(info);
        if (path === "/api/proxies/overview") return response(overview);
        if (path === "/api/proxies/instances/mh-1") return response(snapshot);
        if (path === "/api/proxies/webshare") return response(webshareView);
        if (path === "/api/proxies/webshare/settings") return response(settingsView);
        if (path === "/api/proxies/manual-instances")
          return response({ instances: [] });
        throw new Error(`unexpected fetch: ${path}`);
      }),
    );
    renderPage("/proxies", "/proxies", <ProxiesPage />);
    expect(await screen.findByText(/当前服务以只读模式运行/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "重新发现" })).toBeEnabled();
    expect(await screen.findByRole("button", { name: "关闭全部连接" })).toBeDisabled();
  });
});
