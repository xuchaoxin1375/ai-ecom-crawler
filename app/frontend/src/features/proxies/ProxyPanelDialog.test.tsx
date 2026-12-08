import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { ProxyInstancePanel, ProxyInstanceSummary } from "../../lib/api";
import { ProxyPanelDialog } from "./ProxyPanelDialog";

const firstInstance: ProxyInstanceSummary = {
  id: "mh-1",
  label: "mihomo/ch",
  controller: "http://127.0.0.1:19097",
  status: "online",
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

const secondInstance: ProxyInstanceSummary = {
  ...firstInstance,
  id: "mh-2",
  label: "Clash Verge",
  controller: "http://127.0.0.1:19098",
  mixed_port: 17898,
};

function panelFor(instance: ProxyInstanceSummary): ProxyInstancePanel {
  return {
    instance,
    metacubexd: {
      installed: true,
      version: "1.278.1",
      available_version: "1.278.1",
      update_available: false,
      sha256: "c99b71a5bf48898d14ed7fdb71866938abe66cb4b7950e18e3162557a1b40c53",
      source_url: "https://example.com/compressed-dist.tgz",
      installed_at: "2026-12-08T08:00:00Z",
      file_count: 161,
      directory: "C:/data/proxy/metacubexd/1.278.1",
      shared_dir: "C:/data/proxy/metacubexd/1.278.1",
      external_ui_reference: "",
      license_present: true,
      versions: [],
    },
    managed: true,
    external_ui: "",
    panel_url: `/api/proxies/instances/${instance.id}/panel/ui/`,
    available: true,
    reason: "",
    http_status: null,
    elapsed_ms: 0,
  };
}

function installFetch() {
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const path = String(input).split("?")[0];
    if (path === "/api/proxies/instances/mh-1/panel") {
      return Response.json(panelFor(firstInstance));
    }
    if (path === "/api/proxies/instances/mh-2/panel") {
      return Response.json(panelFor(secondInstance));
    }
    throw new Error(`unexpected ${path}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function renderDialog(overrides: Partial<Parameters<typeof ProxyPanelDialog>[0]> = {}) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  const onOpenChange = vi.fn();
  const onSelectInstance = vi.fn();
  render(
    <QueryClientProvider client={client}>
      <ProxyPanelDialog
        open
        onOpenChange={onOpenChange}
        instanceId="mh-1"
        instances={[firstInstance, secondInstance]}
        onSelectInstance={onSelectInstance}
        readOnly={false}
        onCopy={vi.fn()}
        {...overrides}
      />
    </QueryClientProvider>,
  );
  return { onOpenChange, onSelectInstance };
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("ProxyPanelDialog", () => {
  it("fills the workspace with the app-hosted panel and its instance switcher", async () => {
    installFetch();
    renderDialog();

    const dialog = await screen.findByRole("dialog", { name: "metacubexd 面板" });
    expect(
      await within(dialog).findByText("自动连接当前实例，secret 由服务端注入"),
    ).toBeInTheDocument();
    expect(await within(dialog).findByText("应用内托管 1.278.1")).toBeInTheDocument();

    const frame = await within(dialog).findByTitle("metacubexd · mihomo/ch");
    expect(frame).toHaveAttribute("src", "/api/proxies/instances/mh-1/panel/ui/");

    const select = within(dialog).getByRole("combobox", { name: "切换面板实例" });
    expect(select).toHaveValue("mh-1");
    expect(within(select).getAllByRole("option")).toHaveLength(2);
  });

  it("switches instances without closing the dialog", async () => {
    installFetch();
    const { onSelectInstance } = renderDialog();

    const dialog = await screen.findByRole("dialog", { name: "metacubexd 面板" });
    fireEvent.change(within(dialog).getByRole("combobox", { name: "切换面板实例" }), {
      target: { value: "mh-2" },
    });

    expect(onSelectInstance).toHaveBeenCalledWith("mh-2");
    expect(onSelectInstance).toHaveBeenCalledTimes(1);
  });

  it("reloads the iframe from the toolbar and closes from the header", async () => {
    installFetch();
    const { onOpenChange } = renderDialog();

    const dialog = await screen.findByRole("dialog", { name: "metacubexd 面板" });
    const before = await within(dialog).findByTitle("metacubexd · mihomo/ch");
    fireEvent.click(within(dialog).getByRole("button", { name: "刷新" }));
    const after = within(dialog).getByTitle("metacubexd · mihomo/ch");
    expect(after).not.toBe(before);

    fireEvent.click(
      within(dialog).getByRole("button", { name: "关闭 metacubexd 面板" }),
    );
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });
});
