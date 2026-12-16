import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import { PROXY_UNHEALTHY_EVENT, resumeTask, type ProxyHealthInfo } from "../lib/api";
import { ProxyUnhealthyDialog } from "./ProxyUnhealthyDialog";

const health: ProxyHealthInfo = {
  ok: false,
  url: "http://127.0.0.1:17211",
  host: "127.0.0.1",
  port: 17211,
  error: "连接被拒绝",
  latency_ms: null,
  instance: {
    id: "mh-offline",
    label: "mihomo/spider_lb_ch",
    status: "offline",
    startable: true,
    start_blocked_reason: "",
  },
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function renderDialog() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/"]}>
        <Routes>
          <Route path="/" element={<ProxyUnhealthyDialog />} />
          <Route path="/proxies" element={<div>代理监控页</div>} />
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

it("shows proxy failure details and starts the matched instance", async () => {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    if (
      String(input).includes("/api/proxies/instances/mh-offline/start") &&
      init?.method === "POST"
    ) {
      return json({
        started: true,
        instance: {
          id: "mh-offline",
          label: "mihomo/spider_lb_ch",
          status: "online",
        },
        pid: 4321,
        log_path: "C:/data/proxy/logs/mihomo-mh-offline.log",
      });
    }
    throw new Error(`unexpected fetch: ${String(input)}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  renderDialog();

  window.dispatchEvent(new CustomEvent(PROXY_UNHEALTHY_EVENT, { detail: health }));
  expect(await screen.findByRole("heading", { name: "代理入口不可达" })).toBeVisible();
  expect(screen.getByText("http://127.0.0.1:17211")).toBeVisible();
  expect(screen.getByText("连接被拒绝")).toBeVisible();
  expect(
    screen.getByText(/对应 mihomo 实例「mihomo\/spider_lb_ch」未运行/),
  ).toBeVisible();

  fireEvent.click(screen.getByRole("button", { name: /启动 mihomo/ }));
  expect(await screen.findByText(/已启动 mihomo 并等待控制口就绪/)).toBeVisible();
  expect(screen.queryByRole("button", { name: /启动 mihomo/ })).not.toBeInTheDocument();
  expect(fetchMock).toHaveBeenCalledTimes(1);

  fireEvent.click(screen.getByRole("button", { name: /打开代理监控/ }));
  expect(await screen.findByText("代理监控页")).toBeVisible();
});

it("opens from PROXY_UNHEALTHY API errors and guides to the proxies page", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () =>
      json(
        {
          error: {
            code: "PROXY_UNHEALTHY",
            message: "代理入口不可达：http://127.0.0.1:17211（连接被拒绝）。",
            details: {
              proxy: {
                ...health,
                instance: {
                  ...health.instance,
                  startable: false,
                  start_blocked_reason: "BINARY_NOT_FOUND",
                },
              },
            },
          },
        },
        409,
      ),
    ),
  );
  renderDialog();

  await expect(resumeTask("web-1")).rejects.toMatchObject({
    code: "PROXY_UNHEALTHY",
  });
  expect(await screen.findByRole("heading", { name: "代理入口不可达" })).toBeVisible();
  expect(screen.getByText(/未找到 mihomo 可执行文件/)).toBeVisible();
  expect(screen.queryByRole("button", { name: /启动 mihomo/ })).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: /打开代理监控/ }));
  expect(await screen.findByText("代理监控页")).toBeVisible();
});

it("shows the generic guidance when no local instance matched", async () => {
  renderDialog();
  window.dispatchEvent(
    new CustomEvent(PROXY_UNHEALTHY_EVENT, {
      detail: { ...health, instance: null },
    }),
  );
  expect(await screen.findByText(/未匹配到本机 mihomo 实例/)).toBeVisible();
  await waitFor(() =>
    expect(screen.getByRole("button", { name: /打开代理监控/ })).toBeEnabled(),
  );
  expect(screen.queryByRole("button", { name: /启动 mihomo/ })).not.toBeInTheDocument();
});
