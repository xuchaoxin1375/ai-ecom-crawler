import { afterEach, describe, expect, it, vi } from "vitest";
import { fireEvent, screen, waitFor, within } from "@testing-library/react";

import type {
  ProxyOverview,
  ProxySettingsView,
  ProxySnapshot,
  ProxyWebshareConfigPreview,
  ProxyWebshareConfigView,
  ProxyWebshareUsage,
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

const offlineInstance = {
  ...instance,
  id: "mh-offline",
  label: "mihomo/offline",
  status: "offline" as const,
  pid: null,
  last_error: "控制口不可达",
  config_path: "C:/Users/opcxxu/Desktop/mihomo-profiles/spider_lb_ch.generated.yaml",
  home: "C:/Users/opcxxu/mihomo-sticky/ch",
  startable: true,
  start_blocked_reason: "",
};

const overview: ProxyOverview = {
  instances: [
    {
      ...instance,
      download_rate: 1024,
      upload_rate: 512,
      active_connections: 1,
    },
    {
      ...offlineInstance,
      download_rate: null,
      upload_rate: null,
      active_connections: 0,
    },
  ],
  totals: {
    instances: 2,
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
    outbound_proxies: [],
    refresh_interval: 900,
    health_check_interval: 0,
    health_check_url: "https://cp.cloudflare.com/generate_204",
    health_expected_status: 204,
    health_failure_threshold: -1,
    block_trackers: true,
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
      term: "monthly",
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

const webshareUsage: ProxyWebshareUsage = {
  mode: "api",
  bandwidth: { used_bytes: 1024, limit_bytes: 4096, remaining_bytes: 3072 },
  subscription: {
    plan: 15087365,
    term: "monthly",
    will_renew: true,
    start_date: "2026-12-04T03:48:27Z",
    end_date: "2027-01-03T03:48:27Z",
  },
  requests: {
    total: 100,
    successful: 98,
    failed: 2,
    last_request_sent_at: "2026-12-07T08:11:50Z",
  },
  fetched_at: "2026-12-07T08:11:52Z",
  error: null,
};

const webshareActivity = {
  mode: "api" as const,
  items: [
    {
      timestamp: "2026-12-07T08:11:50Z",
      protocol: "http",
      domain: "gstatic.com",
      hostname: "gstatic.com",
      port: 443,
      bytes: 182,
      request_duration: 0.25,
      error_reason: "",
      success: true,
      proxy_address: "82.23.*.*",
    },
    {
      timestamp: "2026-12-07T08:10:30Z",
      protocol: "http",
      domain: "example.com",
      hostname: "example.com",
      port: 443,
      bytes: 64,
      request_duration: 0.5,
      error_reason: "client_connect_forbidden_host",
      success: false,
      proxy_address: "82.23.*.*",
    },
  ],
  count: 2,
  has_more: false,
  next_starting_after: "",
  minutes: 30,
  failed_only: false,
  fetched_at: "2026-12-07T08:11:52Z",
};

function installFetch(
  overrides: Record<string, (input: string) => Promise<Response>> = {},
) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const raw = String(input);
    const path = raw.split("?")[0];
    const method = init?.method ?? "GET";
    if (overrides[path]) return overrides[path](raw);
    if (path === "/api/proxies/webshare/usage") return response(webshareUsage);
    if (path === "/api/proxies/webshare/activity") return response(webshareActivity);
    if (path === "/api/proxies/webshare/healthcheck")
      return response({
        group: "WEBSHARE-ALL",
        checked: 100,
        alive: 95,
        failed: 5,
        duration_ms: 120,
        checked_at: "2026-12-08T08:11:52Z",
      });
    if (path === "/api/system") return response(systemInfo());
    if (path === "/api/proxies/overview") return response(overview);
    if (path === "/api/proxies/instances/mh-1/actions" && method === "POST") {
      const body = JSON.parse(String(init?.body ?? "{}")) as { action: string };
      return response({ ok: true, action: body.action, result: {} });
    }
    if (path === "/api/proxies/instances/mh-1") return response(snapshot);
    if (path === "/api/proxies/instances/mh-1/panel") {
      return response({
        instance,
        metacubexd: {
          installed: true,
          version: "1.278.1",
          available_version: "1.278.1",
          update_available: false,
          sha256: "c99b71a5bf48898d14ed7fdb71866938abe66cb4b7950e18e3162557a1b40c53",
          source_url: "https://example.com/compressed-dist.tgz",
          installed_at: "2026-12-08T08:00:00Z",
          file_count: 164,
          directory: "C:/data/proxy/metacubexd/1.278.1",
          shared_dir: "C:/data/proxy/metacubexd/1.278.1",
          license_present: true,
          versions: [],
        },
        managed: true,
        external_ui: "C:/data/proxy/metacubexd/1.278.1",
        panel_url: "/api/proxies/instances/mh-1/panel/ui/",
        available: true,
        reason: "",
        http_status: null,
        elapsed_ms: 0,
      });
    }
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
    if (path === "/api/proxies/webshare/nodes/test" && method === "POST") {
      const body = JSON.parse(String(init?.body ?? "{}")) as {
        proxy_ids?: string[];
      };
      const proxyIds = body.proxy_ids ?? [];
      return response({
        summary: {
          requested: proxyIds.length,
          ok: proxyIds.length,
          failed: 0,
          duration_ms: 320,
          tested_at: "2026-12-08T08:11:52Z",
          concurrency: 5,
        },
        results: proxyIds.map((proxyId) => ({
          proxy_id: proxyId,
          ok: true,
          latency_ms: 42,
          exit_ip: "1.2.3.4",
          tested_at: "2026-12-08T08:11:52Z",
          error: null,
          request: {
            method: "GET",
            url: "https://api.ipify.org?format=json",
            user_agent: "ecom-crawler-proxy-monitor",
            timeout_ms: 10000,
            connect_timeout_ms: 6000,
            status_code: 200,
          },
        })),
      });
    }
    if (path.endsWith("/test") && path.includes("/webshare/nodes/")) {
      return response({
        test: {
          proxy_id: path.split("/").at(-2),
          ok: true,
          latency_ms: 42,
          exit_ip: "1.2.3.4",
          tested_at: "2026-12-07T08:11:52Z",
          request: {
            method: "GET",
            url: "https://api.ipify.org?format=json",
            user_agent: "ecom-crawler-proxy-monitor",
            timeout_ms: 10000,
            connect_timeout_ms: 6000,
            status_code: 200,
          },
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
    await waitFor(
      () => {
        expect(screen.getByText("1.2.*.*:8000")).toBeInTheDocument();
        expect(screen.queryByText("5.6.*.*:8001")).not.toBeInTheDocument();
      },
      { timeout: 3000 },
    );
  });

  it("opens the app-hosted metacubexd panel in a workspace dialog", async () => {
    installFetch();
    renderPage("/proxies", "/proxies", <ProxiesPage />);

    const panelTab = await screen.findByRole("tab", { name: /面板/ });
    panelTab.click();
    const dialog = await screen.findByRole("dialog", { name: "metacubexd 面板" });
    const frame = await within(dialog).findByTitle("metacubexd · mihomo/ch");
    expect(frame).toHaveAttribute("src", "/api/proxies/instances/mh-1/panel/ui/");
    expect(
      await within(dialog).findByText("自动连接当前实例，secret 由服务端注入"),
    ).toBeInTheDocument();
  });

  it("opens the panel dialog from the URL and closes back to overview", async () => {
    installFetch();
    renderPage(
      "/proxies",
      { pathname: "/proxies", search: "?view=panel&instance=mh-1" },
      <ProxiesPage />,
    );

    const dialog = await screen.findByRole("dialog", { name: "metacubexd 面板" });
    fireEvent.click(
      within(dialog).getByRole("button", { name: "关闭 metacubexd 面板" }),
    );

    await waitFor(() =>
      expect(
        screen.queryByRole("dialog", { name: "metacubexd 面板" }),
      ).not.toBeInTheDocument(),
    );
    expect(await screen.findByRole("tab", { name: /概览/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    await waitFor(() =>
      expect(screen.getByRole("tab", { name: /面板/ })).toHaveFocus(),
    );
  });

  it("lists offline instances and falls back from a stale offline URL", async () => {
    installFetch();
    renderPage(
      "/proxies",
      { pathname: "/proxies", search: "?instance=mh-offline" },
      <ProxiesPage />,
    );

    expect(await screen.findByText("mihomo/ch")).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "离线实例" })).toBeInTheDocument();
    expect(screen.getByText("mihomo/offline")).toBeInTheDocument();
    expect(screen.getByText(offlineInstance.config_path)).toBeInTheDocument();
    expect(screen.getByText("在线实例")).toBeInTheDocument();
    expect(screen.getAllByText("1 个")).toHaveLength(2);
    expect(
      screen.queryByRole("option", { name: /mihomo\/offline/ }),
    ).not.toBeInTheDocument();
    expect(screen.getByRole("button", { name: "启动 mihomo/offline" })).toBeEnabled();
  });

  it("starts an offline instance and selects it when ready", async () => {
    const started = {
      ...offlineInstance,
      status: "online" as const,
      pid: 2222,
      startable: false,
      start_blocked_reason: "ALREADY_ONLINE",
    };
    let startCalled = false;
    const fetchMock = installFetch({
      "/api/proxies/overview": () =>
        Promise.resolve(
          response(
            startCalled
              ? {
                  ...overview,
                  instances: overview.instances.map((item) =>
                    item.id === "mh-offline"
                      ? {
                          ...item,
                          ...started,
                          download_rate: null,
                          upload_rate: null,
                          active_connections: 0,
                        }
                      : item,
                  ),
                  totals: { ...overview.totals, online: 2 },
                }
              : overview,
          ),
        ),
      "/api/proxies/instances/mh-offline/start": () => {
        startCalled = true;
        return Promise.resolve(
          response({
            started: true,
            instance: started,
            pid: 2222,
            log_path: "C:/data/proxy/logs/mihomo-mh-offline.log",
          }),
        );
      },
      "/api/proxies/instances/mh-offline": () =>
        Promise.resolve(response({ ...snapshot, instance: started })),
    });
    renderPage("/proxies", "/proxies?instance=mh-offline", <ProxiesPage />);

    fireEvent.click(await screen.findByRole("button", { name: "启动 mihomo/offline" }));
    expect(
      await screen.findByText(/已启动 mihomo\/offline，控制口已就绪/),
    ).toBeInTheDocument();
    await waitFor(() => expect(startCalled).toBe(true));
    await waitFor(() =>
      expect(
        screen.queryByRole("heading", { name: "离线实例" }),
      ).not.toBeInTheDocument(),
    );
    expect(await screen.findByText("2 个")).toBeInTheDocument();
    expect(
      fetchMock.mock.calls.some(
        ([input, init]) =>
          String(input).includes("/api/proxies/instances/mh-offline/start") &&
          (init as RequestInit | undefined)?.method === "POST",
      ),
    ).toBe(true);
  });

  it("disables start for an offline instance with a blocked reason", async () => {
    const blocked = {
      ...offlineInstance,
      id: "mh-blocked",
      label: "mihomo/blocked",
      startable: false,
      start_blocked_reason: "BINARY_NOT_FOUND",
      config_path: "",
    };
    installFetch({
      "/api/proxies/overview": () =>
        Promise.resolve(
          response({
            ...overview,
            instances: [
              overview.instances[0],
              {
                ...offlineInstance,
                ...blocked,
                download_rate: null,
                upload_rate: null,
                active_connections: 0,
              },
            ],
            totals: { ...overview.totals, instances: 2, online: 1 },
          }),
        ),
    });
    renderPage("/proxies", "/proxies", <ProxiesPage />);

    const button = await screen.findByRole("button", {
      name: "启动 mihomo/blocked",
    });
    expect(button).toBeDisabled();
    expect(screen.getByText(/未找到 mihomo 可执行文件/)).toBeInTheDocument();
  });

  it("previews and applies the Webshare mihomo config", async () => {
    const fetchMock = installFetch();
    renderPage("/proxies", "/proxies?tab=pools", <ProxiesPage />);

    fireEvent.click(screen.getByText("mihomo 配置"));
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

  it("loads the node list with the tab and keeps settings and mihomo config lazy", async () => {
    let finishSettings!: (value: Response) => void;
    const fetchMock = installFetch({
      "/api/proxies/webshare/settings": () =>
        new Promise((resolve) => {
          finishSettings = resolve;
        }),
    });
    renderPage("/proxies", "/proxies?tab=pools", <ProxiesPage />);

    await screen.findByText("剩余流量");
    const requests = (path: string) =>
      fetchMock.mock.calls.filter(([input]) => String(input) === path).length;
    expect(requests("/api/proxies/webshare/usage")).toBe(1);
    expect(requests("/api/proxies/webshare?nodes_only=true")).toBe(1);
    expect(requests("/api/proxies/webshare/settings")).toBe(0);
    expect(requests("/api/proxies/webshare/config")).toBe(0);

    fireEvent.click(screen.getByRole("button", { name: "刷新" }));
    await waitFor(() =>
      expect(requests("/api/proxies/webshare/usage?refresh=true")).toBe(1),
    );
    await waitFor(() =>
      expect(requests("/api/proxies/webshare?nodes_only=true")).toBe(2),
    );
    expect(requests("/api/proxies/webshare/settings")).toBe(0);
    expect(requests("/api/proxies/webshare/config")).toBe(0);

    fireEvent.click(screen.getByText("账号与实例设置"));
    await screen.findByText("正在读取 Webshare 设置");
    expect(screen.getByText("剩余流量")).toBeVisible();
    expect(requests("/api/proxies/webshare/settings")).toBe(1);
    expect(requests("/api/proxies/webshare/config")).toBe(0);
    finishSettings(response(settingsView));
    const input = await screen.findByLabelText("API key");
    expect(screen.getByLabelText(/节点健康检查/)).toHaveValue("0");
    fireEvent.change(input, { target: { value: "draft" } });
    fireEvent.click(screen.getByText("账号与实例设置"));
    await waitFor(() => expect(input).not.toBeVisible());
    fireEvent.click(screen.getByText("账号与实例设置"));
    await waitFor(() => expect(input).toBeVisible());
    expect(input).toHaveValue("draft");
    expect(requests("/api/proxies/webshare/settings")).toBe(1);

    fireEvent.click(screen.getByText("mihomo 配置"));
    expect(await screen.findByRole("button", { name: "预览配置" })).toBeVisible();
    expect(requests("/api/proxies/webshare/config")).toBe(1);
  });

  it("reports the initial pool read and keeps nodes visible during a re-pull", async () => {
    let finishLoad!: (value: Response) => void;
    let finishRefresh!: (value: Response) => void;
    installFetch({
      "/api/proxies/webshare": () =>
        new Promise((resolve) => {
          finishLoad = resolve;
        }),
      "/api/proxies/webshare/refresh": () =>
        new Promise((resolve) => {
          finishRefresh = resolve;
        }),
    });
    renderPage("/proxies", "/proxies?tab=pools", <ProxiesPage />);

    await screen.findByText("正在读取 Webshare 节点缓存");
    finishLoad(response(webshareView));
    expect(await screen.findByText("1.2.*.*:8000")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "重新拉取节点" }));
    await screen.findByText("正在重新拉取 Webshare 节点");
    expect(screen.getByText("1.2.*.*:8000")).toBeVisible();
    finishRefresh(response(webshareView));
    await waitFor(() =>
      expect(screen.queryByText("正在重新拉取 Webshare 节点")).not.toBeInTheDocument(),
    );
    expect(screen.getByText("1.2.*.*:8000")).toBeVisible();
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
    const dialog = await screen.findByRole("dialog", {
      name: "单节点测试结果",
    });
    expect(within(dialog).getAllByText("42 ms").length).toBeGreaterThan(0);
    expect(within(dialog).getByText("1.2.3.4")).toBeVisible();
    expect(
      within(dialog).getByText(/GET https:\/\/api\.ipify\.org\?format=json/),
    ).toBeVisible();
    expect(within(dialog).getByText(/ecom-crawler-proxy-monitor/)).toBeVisible();
    expect(within(dialog).getByText("HTTP 200")).toBeVisible();

    fireEvent.click(within(dialog).getByRole("button", { name: "关闭测试结果" }));
    expect(await screen.findByRole("button", { name: "测试结果" })).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "测试结果" }));
    expect(await screen.findByRole("dialog", { name: "单节点测试结果" })).toBeVisible();
  });

  it("opens the test result dialog before the node probe finishes", async () => {
    let finish: ((value: Response) => void) | null = null;
    installFetch({
      "/api/proxies/webshare/nodes/1/test": () =>
        new Promise<Response>((resolve) => {
          finish = resolve;
        }),
    });
    renderPage("/proxies", "/proxies?tab=pools", <ProxiesPage />);

    const testButtons = await screen.findAllByRole("button", { name: "测试" });
    fireEvent.click(testButtons[0]);
    const dialog = await screen.findByRole("dialog", {
      name: "单节点测试结果",
    });
    expect(within(dialog).getByText(/正在测试 1 个节点/)).toBeVisible();
    expect(within(dialog).getAllByText("测试中").length).toBeGreaterThan(0);
    expect(within(dialog).getByText("等待响应")).toBeVisible();

    await waitFor(() => expect(finish).not.toBeNull());
    finish!(
      response({
        test: {
          proxy_id: "1",
          ok: true,
          latency_ms: 42,
          exit_ip: "1.2.3.4",
          tested_at: "2026-12-07T08:11:52Z",
          request: {
            method: "GET",
            url: "https://api.ipify.org?format=json",
            user_agent: "ecom-crawler-proxy-monitor",
            timeout_ms: 10000,
            connect_timeout_ms: 6000,
            status_code: 200,
          },
        },
      }),
    );
    await waitFor(() =>
      expect(within(dialog).getAllByText("可用").length).toBeGreaterThan(0),
    );
  });

  it("tests selected Webshare nodes in one batch and fills results", async () => {
    const fetchMock = installFetch();
    renderPage("/proxies", "/proxies?tab=pools", <ProxiesPage />);

    fireEvent.click(
      await screen.findByRole("checkbox", { name: "选择节点 1.2.*.*:8000" }),
    );
    const bulk = await screen.findByRole("region", { name: "批量操作" });
    expect(bulk).toHaveTextContent("已选 1 个节点");
    fireEvent.click(within(bulk).getByRole("button", { name: /测试选中（1）/ }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input) === "/api/proxies/webshare/nodes/test" &&
          (init as RequestInit | undefined)?.method === "POST",
      );
      expect(call).toBeTruthy();
      expect(JSON.parse(String((call?.[1] as RequestInit).body))).toEqual({
        proxy_ids: ["1"],
      });
    });
    const dialog = await screen.findByRole("dialog", {
      name: "批量节点测试结果",
    });
    expect(within(dialog).getByText("320 ms")).toBeVisible();
    expect(within(dialog).getByText("5")).toBeVisible();
    expect(within(dialog).getAllByText("42 ms").length).toBeGreaterThan(0);
    expect(within(dialog).getByText("1.2.3.4")).toBeVisible();
    expect(
      within(dialog).getByText(/GET https:\/\/api\.ipify\.org\?format=json/),
    ).toBeVisible();
    expect(within(dialog).getByText(/ecom-crawler-proxy-monitor/)).toBeVisible();
    expect(within(dialog).getByText("HTTP 200")).toBeVisible();
  });

  it("tests the current Webshare page without selecting rows", async () => {
    const fetchMock = installFetch();
    renderPage("/proxies", "/proxies?tab=pools", <ProxiesPage />);

    fireEvent.click(await screen.findByRole("button", { name: "测试当前页（2）" }));
    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([input, init]) =>
          String(input) === "/api/proxies/webshare/nodes/test" &&
          (init as RequestInit | undefined)?.method === "POST",
      );
      expect(call).toBeTruthy();
      expect(JSON.parse(String((call?.[1] as RequestInit).body))).toEqual({
        proxy_ids: ["1", "2"],
      });
    });
  });

  it("marks failed nodes from a batch result", async () => {
    installFetch({
      "/api/proxies/webshare/nodes/test": () =>
        Promise.resolve(
          response({
            summary: {
              requested: 2,
              ok: 1,
              failed: 1,
              duration_ms: 600,
              tested_at: "2026-12-08T08:11:52Z",
              concurrency: 5,
            },
            results: [
              {
                proxy_id: "1",
                ok: true,
                latency_ms: 42,
                exit_ip: "1.2.3.4",
                tested_at: "2026-12-08T08:11:52Z",
                error: null,
                request: {
                  method: "GET",
                  url: "https://api.ipify.org?format=json",
                  user_agent: "ecom-crawler-proxy-monitor",
                  timeout_ms: 10000,
                  connect_timeout_ms: 6000,
                  status_code: 200,
                },
              },
              {
                proxy_id: "2",
                ok: false,
                latency_ms: 1500,
                exit_ip: "",
                tested_at: "2026-12-08T08:11:52Z",
                error: {
                  code: "WEBSHARE_PROXY_TIMEOUT",
                  message: "节点测试超时",
                },
                request: {
                  method: "GET",
                  url: "https://api.ipify.org?format=json",
                  user_agent: "ecom-crawler-proxy-monitor",
                  timeout_ms: 10000,
                  connect_timeout_ms: 6000,
                  status_code: null,
                },
              },
            ],
          }),
        ),
    });
    renderPage("/proxies", "/proxies?tab=pools", <ProxiesPage />);

    fireEvent.click(await screen.findByRole("button", { name: "测试当前页（2）" }));
    const dialog = await screen.findByRole("dialog", {
      name: "批量节点测试结果",
    });
    expect(within(dialog).getByText("600 ms")).toBeVisible();
    expect(within(dialog).getByText("不可用")).toBeVisible();
    expect(within(dialog).getByText("节点测试超时")).toBeVisible();
    expect(within(dialog).getByText("HTTP 200")).toBeVisible();
    expect(within(dialog).getByText("无响应")).toBeVisible();
  });

  it("pages the node list and lets the operator change the page size", async () => {
    const proxies = Array.from({ length: 25 }, (_, index) => ({
      id: String(index + 1),
      address: `10.0.0.${index + 1}`,
      port: 8000 + index,
      country: index % 2 ? "DE" : "US",
      city: "City",
      asn: "AS-Test",
      asn_number: 64500,
      valid: true,
      last_verification: "2026-12-07T07:41:14Z",
    }));
    const pagedView: ProxyWebshareView = {
      ...webshareView,
      pool: {
        ...webshareView.pool!,
        total: proxies.length,
        valid: proxies.length,
        groups: [
          {
            ...webshareView.pool!.groups[0],
            total: proxies.length,
            valid: proxies.length,
          },
        ],
        proxies,
      },
    };
    installFetch({
      "/api/proxies/webshare": () => Promise.resolve(response(pagedView)),
    });
    renderPage("/proxies", "/proxies?tab=pools", <ProxiesPage />);

    expect(await screen.findByText("第 1 / 2 页")).toBeVisible();
    expect(screen.getByText("全部 · 第 1–20 / 25 个")).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "下一页" }));
    expect(await screen.findByText("第 2 / 2 页")).toBeVisible();
    expect(screen.getByText("全部 · 第 21–25 / 25 个")).toBeVisible();
    expect(screen.getByText("10.0.0.21:8020")).toBeVisible();
    expect(screen.queryByText("10.0.0.1:8000")).not.toBeInTheDocument();

    fireEvent.change(await screen.findByLabelText("每页节点数"), {
      target: { value: "10" },
    });
    expect(await screen.findByText("第 1 / 3 页")).toBeVisible();
    expect(screen.getByText("全部 · 第 1–10 / 25 个")).toBeVisible();
  });

  it("opens the recent request dialog and masks private activity fields", async () => {
    installFetch();
    renderPage("/proxies", "/proxies?tab=pools", <ProxiesPage />);

    await screen.findByText("剩余流量");
    expect(await screen.findByText("成功率 98.0% · 失败 2")).toBeVisible();
    fireEvent.click(await screen.findByRole("button", { name: "最近请求" }));
    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByText("gstatic.com:443")).toBeVisible();
    expect(await within(dialog).findByText("目标站点拒绝代理")).toBeVisible();
    expect(within(dialog).getAllByText("失败").length).toBeGreaterThan(0);
    expect(within(dialog).queryByText(/120\.40\.158\.77/)).not.toBeInTheDocument();
    expect(within(dialog).getByLabelText("请求时间范围")).toHaveValue("30");
    fireEvent.click(within(dialog).getByRole("button", { name: "关闭最近请求" }));
    await waitFor(() => expect(screen.queryByRole("dialog")).not.toBeInTheDocument());
  });

  it("confirms and runs an explicit Webshare node health check", async () => {
    const fetchMock = installFetch();
    renderPage("/proxies", "/proxies?tab=pools", <ProxiesPage />);

    await screen.findByText("剩余流量");
    const healthButton = await screen.findByRole("button", { name: "检查节点" });
    expect(healthButton).not.toHaveAttribute("title");
    fireEvent.click(screen.getByRole("button", { name: "检查节点说明" }));
    expect(screen.getByRole("tooltip")).toHaveTextContent(/执行前会再次确认/);

    fireEvent.click(healthButton);
    const dialog = await screen.findByRole("dialog", {
      name: "检查全部 Webshare 节点？",
    });
    expect(within(dialog).getByText(/2 次健康检查请求/)).toBeVisible();
    expect(
      fetchMock.mock.calls.some(
        ([input]) => String(input) === "/api/proxies/webshare/healthcheck",
      ),
    ).toBe(false);

    fireEvent.click(within(dialog).getByRole("button", { name: "开始检查" }));
    expect(
      await screen.findByText("节点检查完成：95 可用 / 5 失败 · 120 ms"),
    ).toBeVisible();
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/proxies/webshare/healthcheck",
      expect.objectContaining({ method: "POST" }),
    );
  });

  it("pages recent requests with cursors and resets to page one on range change", async () => {
    const activityCalls: string[] = [];
    const activityRow = (page: number, index: number) => ({
      timestamp: `2026-12-07T08:${String(10 - page).padStart(2, "0")}:${String(
        59 - index,
      ).padStart(2, "0")}Z`,
      protocol: "http",
      domain: `page-${page}-${index}.example`,
      hostname: `page-${page}-${index}.example`,
      port: 443,
      bytes: 64,
      request_duration: 0.2,
      error_reason: "",
      success: true,
      proxy_address: "82.23.*.*",
    });
    const firstPage = {
      ...webshareActivity,
      items: Array.from({ length: 10 }, (_, index) => activityRow(1, index)),
      count: 15,
      has_more: true,
      next_starting_after: "2026-12-07T08:09:50Z",
    };
    const secondPage = {
      ...webshareActivity,
      items: Array.from({ length: 5 }, (_, index) => activityRow(2, index)),
      count: 15,
      has_more: false,
      next_starting_after: "",
    };
    installFetch({
      "/api/proxies/webshare/activity": (raw) => {
        activityCalls.push(raw);
        const startingAfter = new URL(raw, "http://localhost").searchParams.get(
          "starting_after",
        );
        return Promise.resolve(response(startingAfter ? secondPage : firstPage));
      },
    });
    renderPage("/proxies", "/proxies?tab=pools", <ProxiesPage />);

    await screen.findByText("剩余流量");
    fireEvent.click(await screen.findByRole("button", { name: "最近请求" }));
    const dialog = await screen.findByRole("dialog");
    await within(dialog).findByText("page-1-0.example:443");

    fireEvent.change(within(dialog).getByLabelText("每页请求数"), {
      target: { value: "10" },
    });
    expect(await within(dialog).findByText("15 条 · 第 1 / 2 页")).toBeVisible();
    expect(within(dialog).getByRole("button", { name: "上一页" })).toBeDisabled();

    // With previous data kept on screen, the summary can match while the
    // page-size refetch is still in flight; wait until paging is enabled.
    await waitFor(() =>
      expect(within(dialog).getByRole("button", { name: "下一页" })).toBeEnabled(),
    );
    fireEvent.click(within(dialog).getByRole("button", { name: "下一页" }));
    expect(await within(dialog).findByText("page-2-0.example:443")).toBeVisible();
    expect(await within(dialog).findByText("15 条 · 第 2 / 2 页")).toBeVisible();
    expect(activityCalls.at(-1)).toContain("starting_after=");
    // Every page (including the prefetched next page) shares one frozen
    // window anchor until the range changes or refresh re-anchors it.
    const untils = activityCalls.map((raw) =>
      new URL(raw, "http://localhost").searchParams.get("until"),
    );
    expect(untils.every(Boolean)).toBe(true);
    expect(new Set(untils).size).toBe(1);

    fireEvent.click(within(dialog).getByRole("button", { name: "上一页" }));
    expect(await within(dialog).findByText("page-1-0.example:443")).toBeVisible();
    expect(within(dialog).getByText("15 条 · 第 1 / 2 页")).toBeVisible();

    fireEvent.change(within(dialog).getByLabelText("请求时间范围"), {
      target: { value: "10" },
    });
    expect(await within(dialog).findByText("page-1-0.example:443")).toBeVisible();
    // The range change re-anchors the window and restarts at page one; a
    // background prefetch of page two may follow, so match by parameters.
    await waitFor(() =>
      expect(activityCalls.some((raw) => raw.includes("minutes=10"))).toBe(true),
    );
    const rangeCalls = activityCalls
      .map((raw) => new URL(raw, "http://localhost").searchParams)
      .filter((params) => params.get("minutes") === "10");
    expect(rangeCalls.length).toBeGreaterThan(0);
    expect(rangeCalls[0].get("starting_after")).toBeNull();
    expect(rangeCalls[0].get("until")).toBeTruthy();
    expect(within(dialog).getByText("15 条 · 第 1 / 2 页")).toBeVisible();
  });

  it("switches the activity fetch outbound from the dialog header", async () => {
    const activityCalls: string[] = [];
    installFetch({
      "/api/proxies/webshare/settings": () =>
        Promise.resolve(
          response({
            webshare: {
              ...webshareView.settings,
              outbound_proxies: ["http://127.0.0.1:7897", "http://127.0.0.1:17400"],
              outbound_active_masked: "http://127.0.0.1:7897",
            },
            instances: [],
          }),
        ),
      "/api/proxies/webshare/activity": (raw) => {
        activityCalls.push(raw);
        return Promise.resolve(response(webshareActivity));
      },
    });
    renderPage("/proxies", "/proxies?tab=pools", <ProxiesPage />);

    await screen.findByText("剩余流量");
    fireEvent.click(await screen.findByRole("button", { name: "最近请求" }));
    const dialog = await screen.findByRole("dialog");
    const outboundSelect = await within(dialog).findByLabelText("拉取出口");
    expect(outboundSelect).toHaveValue("auto");
    expect(
      within(outboundSelect as HTMLElement).getByRole("option", {
        name: "自动（http://127.0.0.1:7897）",
      }),
    ).toBeInTheDocument();
    expect(
      within(outboundSelect as HTMLElement).getByRole("option", {
        name: "http://127.0.0.1:17400",
      }),
    ).toBeInTheDocument();
    expect(
      within(outboundSelect as HTMLElement).getByRole("option", {
        name: "直连",
      }),
    ).toBeInTheDocument();
    // Default fetch carries the auto token explicitly.
    await waitFor(() =>
      expect(activityCalls.some((raw) => raw.includes("outbound=auto"))).toBe(true),
    );

    fireEvent.change(outboundSelect, { target: { value: "direct" } });
    await waitFor(() =>
      expect(activityCalls.some((raw) => raw.includes("outbound=direct"))).toBe(true),
    );

    fireEvent.change(outboundSelect, { target: { value: "1" } });
    await waitFor(() =>
      expect(activityCalls.some((raw) => raw.includes("outbound=1"))).toBe(true),
    );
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
    expect(screen.getByText("mihomo/offline")).toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "启动 mihomo/offline" }),
    ).not.toBeInTheDocument();
  });
});
