import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ProxyInstancePanel, ProxyMetacubexdStatus } from "../../lib/api";
import { ProxyPanel } from "./ProxyPanel";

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

const status = {
  installed: false,
  version: "1.278.1",
  available_version: "1.278.1",
  update_available: false,
  sha256: "c99b71a5bf48898d14ed7fdb71866938abe66cb4b7950e18e3162557a1b40c53",
  source_url: "https://example.com/compressed-dist.tgz",
  installed_at: "",
  file_count: 0,
  directory: "",
  shared_dir: "",
  external_ui_reference: "",
  license_present: false,
  versions: [],
};

function panel(overrides: Partial<ProxyInstancePanel> = {}): ProxyInstancePanel {
  return {
    instance,
    metacubexd: status,
    managed: true,
    external_ui: "",
    panel_url: "/api/proxies/instances/mh-1/panel/ui/",
    available: false,
    reason: "METACUBEXD_NOT_INSTALLED",
    http_status: null,
    elapsed_ms: 0,
    ...overrides,
  };
}

function installedPanel(overrides: Partial<ProxyInstancePanel> = {}) {
  return panel({
    metacubexd: {
      ...status,
      installed: true,
      installed_at: "2026-12-08T08:00:00Z",
      file_count: 161,
      directory: "C:/data/proxy/metacubexd/1.278.1",
      shared_dir: "C:/data/proxy/metacubexd/1.278.1",
      license_present: true,
    },
    available: true,
    reason: "",
    ...overrides,
  });
}

function installFetch(
  getPanel: () => ProxyInstancePanel,
  onInstall: () => ProxyMetacubexdStatus,
) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const path = String(input).split("?")[0];
    if (path === "/api/proxies/instances/mh-1/panel") {
      return Response.json(getPanel());
    }
    if (path === "/api/proxies/metacubexd/install") {
      return Response.json(onInstall());
    }
    throw new Error(`unexpected ${path}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function renderPanel(readOnly = false) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <ProxyPanel instanceId="mh-1" readOnly={readOnly} onCopy={vi.fn()} />
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("ProxyPanel", () => {
  it("shows the install action when metacubexd is missing", async () => {
    installFetch(
      () => panel(),
      () => ({ ...status, installed: true }),
    );
    renderPanel();
    expect(await screen.findByText("未安装 1.278.1")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /安装 1.278.1/ })).toBeInTheDocument();
  });

  it("renders the app-hosted iframe after install without a secret prompt", async () => {
    let installed = false;
    const getPanel = () => (installed ? installedPanel() : panel());
    installFetch(getPanel, () => {
      installed = true;
      return { ...status, installed: true, installed_now: true };
    });
    renderPanel();
    fireEvent.click(await screen.findByRole("button", { name: /安装 1.278.1/ }));
    const frame = await screen.findByTitle("metacubexd · mihomo/ch");
    expect(frame).toHaveAttribute("src", "/api/proxies/instances/mh-1/panel/ui/");
    expect(
      screen.getByText("自动连接当前实例，secret 由服务端注入"),
    ).toBeInTheDocument();
    expect(
      screen.getByRole("link", { name: "在新标签打开" }).getAttribute("href"),
    ).toMatch(/\/api\/proxies\/instances\/mh-1\/panel\/ui\/$/);
  });

  it("explains an offline instance instead of showing a broken iframe", async () => {
    installFetch(
      () =>
        installedPanel({
          reason: "PROXY_CONTROLLER_UNREACHABLE",
          available: false,
        }),
      () => status,
    );
    renderPanel();
    expect(
      await screen.findByText("实例离线或控制口不可达，面板暂时无法转发请求。"),
    ).toBeInTheDocument();
    expect(screen.queryByTitle("metacubexd · mihomo/ch")).not.toBeInTheDocument();
  });

  it("keeps the panel read-only warning visible", async () => {
    installFetch(
      () => installedPanel(),
      () => status,
    );
    renderPanel(true);
    expect(await screen.findByText("只读预览")).toBeInTheDocument();
  });
});
