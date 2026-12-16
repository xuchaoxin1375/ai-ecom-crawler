import { fireEvent, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { afterEach, expect, it, vi } from "vitest";
import type { WorkbenchStartPreview, WorkbenchStartResponse } from "../../lib/api";
import { renderPage } from "../../test/renderPage";
import { WorkbenchStartDialog } from "./WorkbenchStartDialogs";

const preview: WorkbenchStartPreview = {
  node_id: "n-1",
  name: "fixture.example",
  kind: "production",
  definition: {
    input_url: "https://fixture.example/",
    domain: "fixture.example",
    site_key: "fixture.example",
    country: "GB",
    language: "en-GB",
    market: "GB",
    category: null,
    task_type: "product",
    collection_mode: "formal",
    rule_id: "fixture-local",
    rule_version: "2026.11.21-1",
    limits: { max_products: null, max_seconds: null },
    proxy: null,
    note: null,
  },
  rule: {
    task_version: "2026.11.21-1",
    current_version: "2026.11.21-1",
    active_version: "2026.11.22-2",
    is_current: true,
    historical: false,
    status: "active",
    validation_status: "PASSED",
    needs_update: true,
    task_status: "superseded",
  },
  market: "GB",
  language: "en-GB",
  task_type: "product",
  collection_mode: "formal",
  browser: null,
  limits: {
    max_urls: null,
    max_products: null,
    max_seconds: null,
    max_attempts: 2,
  },
  limits_source: {
    max_urls: "task",
    max_products: "task",
    max_seconds: "task",
  },
  scope: {
    entry_url: "https://fixture.example/",
    target_entry: "https://fixture.example/",
    max_urls: null,
    max_products: null,
    max_seconds: null,
  },
  warnings: [
    {
      code: "STALE_RULE",
      message: "任务绑定旧规则，站点已有新版本。",
      requires_ack: true,
    },
    {
      code: "FORMAL_UNLIMITED",
      message: "正式采集未设置上限。",
      requires_ack: true,
    },
  ],
  blockers: [],
  can_start: true,
  requires_confirmation: true,
  acknowledge: { stale_rule: true, unlimited_limits: true },
  onboarding: null,
};

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function Harness({
  onStarted,
}: {
  onStarted: (value: WorkbenchStartResponse) => void;
}) {
  const [open, setOpen] = useState(true);
  return (
    <WorkbenchStartDialog
      open={open}
      nodeId="n-1"
      onOpenChange={setOpen}
      onStarted={onStarted}
    />
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

it("requires acknowledgements before starting a stale, unlimited run", async () => {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url.includes("/start-preview")) return json(preview);
    if (url.includes("/start") && init?.method === "POST") {
      return json({ created: true, node_id: "n-1", task: { task_id: "web-new" } });
    }
    throw new Error(`unexpected fetch: ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  const onStarted = vi.fn();
  renderPage("/", "/", <Harness onStarted={onStarted} />);

  const confirm = await screen.findByRole("button", { name: "开始采集" });
  await waitFor(() => expect(confirm).toBeDisabled());
  expect(screen.getByText(/任务绑定旧规则，站点已有新版本/)).toBeVisible();
  expect(screen.getByText(/正式采集未设置上限/)).toBeVisible();
  expect(
    screen.queryByRole("checkbox", { name: /允许可见浏览器协助/ }),
  ).not.toBeInTheDocument();

  fireEvent.click(
    screen.getByRole("checkbox", {
      name: /我确认使用任务绑定的旧规则启动/,
    }),
  );
  fireEvent.click(
    screen.getByRole("checkbox", {
      name: /我确认在正式模式下使用未设置的上限启动/,
    }),
  );
  await waitFor(() => expect(confirm).toBeEnabled());
  fireEvent.click(confirm);

  await waitFor(() => expect(onStarted).toHaveBeenCalledTimes(1));
  const startCall = fetchMock.mock.calls.find(
    ([url, init]) => String(url).includes("/start") && init?.method === "POST",
  );
  expect(startCall).toBeTruthy();
  expect(JSON.parse(String(startCall?.[1]?.body))).toMatchObject({
    acknowledge_stale: true,
    acknowledge_unlimited: true,
  });
});

it("shows the task headful setting for onboarding builds", async () => {
  const onboarding: WorkbenchStartPreview = {
    ...preview,
    kind: "onboarding",
    browser_assist: true,
    rule: {
      task_version: null,
      current_version: null,
      active_version: null,
      is_current: false,
      historical: false,
      status: null,
      validation_status: null,
      needs_update: false,
      task_status: null,
    },
    warnings: [],
    requires_confirmation: false,
    acknowledge: { stale_rule: false, unlimited_limits: false },
    limits: {
      max_urls: 100,
      max_products: 20,
      max_seconds: 180,
      max_attempts: 2,
    },
    limits_source: {
      max_urls: "sample",
      max_products: "sample",
      max_seconds: "sample",
    },
    onboarding: { max_products: 6 },
  };
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url.includes("/start-preview")) return json(onboarding);
    if (url.includes("/start") && init?.method === "POST") {
      return json({ accepted: [], task: null, onboarding: [], build: null });
    }
    throw new Error(`unexpected fetch: ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  renderPage("/", "/", <Harness onStarted={vi.fn()} />);

  expect(await screen.findByText(/任务允许有头浏览器/)).toBeVisible();
  expect(
    screen.queryByRole("checkbox", { name: /允许可见浏览器协助/ }),
  ).not.toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "启动接入" }));

  await waitFor(() => expect(fetchMock).toHaveBeenCalled());
  const startCall = fetchMock.mock.calls.find(
    ([url, init]) => String(url).includes("/start") && init?.method === "POST",
  );
  expect(startCall).toBeTruthy();
  const body = JSON.parse(String(startCall?.[1]?.body));
  expect(body).not.toHaveProperty("build_assist");
});

it("starts the matched offline instance from the proxy blocker and refetches", async () => {
  const blocked: WorkbenchStartPreview = {
    ...preview,
    warnings: [],
    requires_confirmation: false,
    acknowledge: { stale_rule: false, unlimited_limits: false },
    can_start: false,
    blockers: [
      {
        code: "PROXY_UNHEALTHY",
        message:
          "代理入口不可达：http://127.0.0.1:17211（连接被拒绝）。 对应 mihomo 实例「mihomo/spider_lb_ch」未运行；请在「代理监控」页启动后重试。",
      },
    ],
    proxy: {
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
    },
  };
  const healthy: WorkbenchStartPreview = {
    ...blocked,
    blockers: [],
    can_start: true,
    proxy: {
      ok: true,
      url: "http://127.0.0.1:17211",
      host: "127.0.0.1",
      port: 17211,
      error: "",
      latency_ms: 1,
      instance: null,
    },
  };
  let started = false;
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    if (url.includes("/start-preview")) return json(started ? healthy : blocked);
    if (
      url.includes("/api/proxies/instances/mh-offline/start") &&
      init?.method === "POST"
    ) {
      started = true;
      return json({
        started: true,
        instance: { id: "mh-offline", label: "mihomo/spider_lb_ch", status: "online" },
        pid: 4321,
        log_path: "C:/data/proxy/logs/mihomo-mh-offline.log",
      });
    }
    throw new Error(`unexpected fetch: ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  renderPage("/", "/", <Harness onStarted={vi.fn()} />);

  expect(await screen.findByText("代理")).toBeVisible();
  expect(screen.getByText("不可达")).toBeVisible();
  expect(screen.getByText(/代理入口不可达：http:\/\/127\.0\.0\.1:17211/)).toBeVisible();
  expect(screen.getByRole("button", { name: "开始采集" })).toBeDisabled();

  fireEvent.click(screen.getByRole("button", { name: "启动 mihomo" }));
  expect(await screen.findByText("可连接")).toBeVisible();
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "开始采集" })).toBeEnabled(),
  );
  expect(
    fetchMock.mock.calls.some(
      ([input, init]) =>
        String(input).includes("/api/proxies/instances/mh-offline/start") &&
        init?.method === "POST",
    ),
  ).toBe(true);
});

it("shows the rule browser mode and headful warning", async () => {
  const headful: WorkbenchStartPreview = {
    ...preview,
    browser_assist: true,
    browser: {
      required: true,
      engines: ["stealth"],
      headless: false,
      assist_allowed: true,
      rule_headless: false,
    },
    warnings: [
      ...preview.warnings,
      {
        code: "HEADFUL_BROWSER",
        message: "本次运行将使用有头浏览器；需要本机桌面，操作员可选协助。",
        requires_ack: false,
      },
    ],
  };
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    if (String(input).includes("/start-preview")) return json(headful);
    throw new Error(`unexpected fetch: ${String(input)}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  renderPage("/", "/", <Harness onStarted={vi.fn()} />);

  expect(await screen.findByText("有头（需要本机桌面；操作员可选协助）")).toBeVisible();
  expect(screen.getByText(/本次运行将使用有头浏览器/)).toBeVisible();
});
