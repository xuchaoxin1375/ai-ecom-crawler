import { fireEvent, screen, waitFor } from "@testing-library/react";
import { Route } from "react-router-dom";
import { afterEach, expect, it, vi } from "vitest";
import type { WorkbenchTaskDetail, WorkbenchTaskRun } from "../../lib/api";
import { renderPage } from "../../test/renderPage";
import { WorkbenchTaskDetailPage } from "./WorkbenchTaskDetailPage";

const date = "2026-11-29T10:00:00Z";

function run(
  overrides: Partial<WorkbenchTaskRun> & { task_id: string },
): WorkbenchTaskRun {
  const { task_id, ...rest } = overrides;
  return {
    task_id,
    run_kind: "production",
    state: "FINISHED",
    outcome: "COMPLETED",
    stop_reason: "NATURAL_END",
    stop_detail: null,
    counts: { valid_products: 12, failed_products: 1 },
    rule_id: "fixture-local",
    rule_version: "2026.11.21-1",
    collection_mode: "formal",
    result_validity: "CURRENT",
    result_validity_reason: null,
    started_at: date,
    finished_at: date,
    created_at: date,
    updated_at: date,
    can_continue: false,
    is_delivery: false,
    sample_url: null,
    sample_baseline_task_id: null,
    feedback_id: null,
    ...rest,
  };
}

function detail(overrides: Partial<WorkbenchTaskDetail> = {}): WorkbenchTaskDetail {
  const production = run({ task_id: "web-1", is_delivery: true });
  const sample = run({
    task_id: "web-sample",
    run_kind: "sample",
    outcome: "PARTIAL",
    result_validity: "CURRENT",
    counts: { valid_products: 1, failed_products: 0 },
    sample_url: "https://fixture.example/p1.html",
    sample_baseline_task_id: "web-1",
  });
  return {
    node: {
      node_id: "n-1",
      name: "fixture.example",
      parent_id: "g-1",
      path: "英国 / fixture.example",
      created_at: date,
      updated_at: date,
    },
    definition: {
      input_url: "https://fixture.example/",
      domain: "fixture.example",
      site_key: "fixture.example",
      batch_id: null,
      country: "GB",
      language: "en-GB",
      market: "GB",
      category: "toy",
      task_type: "product",
      collection_mode: "formal",
      rule_id: "fixture-local",
      rule_version: "2026.11.21-1",
      limits: {
        max_urls: 100,
        max_products: 20,
        max_seconds: 180,
        max_attempts: 2,
      },
      proxy: null,
      note: "任务备注",
    },
    batch: null,
    site: null,
    build: null,
    rule: {
      active_version: "2026.11.22-2",
      task_version: "2026.11.21-1",
      task_status: "superseded",
      needs_update: true,
      result_stale: false,
    },
    actions: {
      can_start: true,
      needs_onboarding: false,
      blocked_reason: null,
      can_edit: true,
      export_run_id: "web-1",
      export_source: "latest_production",
    },
    runs: [sample, production],
    run_total: 2,
    production_run_total: 1,
    sample_run_total: 1,
    latest_production_run: production,
    latest_sample_run: sample,
    ...overrides,
  };
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function stubFetch(
  value: WorkbenchTaskDetail,
  options: {
    readOnly?: boolean;
    startTaskId?: string;
    buildPayload?: unknown;
    messagesPayload?: unknown;
  } = {},
) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input.toString();
    if (url.includes("/api/system")) {
      return json({
        runtime: { read_only: Boolean(options.readOnly) },
      });
    }
    if (url.includes("/messages") && url.includes("/api/builds/")) {
      return json(options.messagesPayload ?? {});
    }
    if (url.includes("/api/builds/") && !url.includes("/messages")) {
      return json({ build: options.buildPayload ?? {} });
    }
    if (
      url.includes(`/api/workbench/tasks/${value.node.node_id}/start`) &&
      init?.method === "POST"
    ) {
      return json(
        {
          created: true,
          node_id: value.node.node_id,
          task: {
            task_id: options.startTaskId || "web-new",
            state: "QUEUED",
          },
        },
        202,
      );
    }
    if (url.includes(`/api/workbench/tasks/${value.node.node_id}`)) {
      return json(value);
    }
    throw new Error(`unexpected fetch: ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

it("renders task configuration, production history and samples", async () => {
  stubFetch(detail());
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1" },
    <WorkbenchTaskDetailPage />,
    <Route path="/tasks/:taskId" element={<div>运行详情页</div>} />,
  );

  expect(await screen.findByRole("heading", { name: "fixture.example" })).toBeVisible();
  expect(screen.getByText(/英国 \/ fixture\.example/)).toBeVisible();
  expect(screen.getByText("任务版本 2026.11.21-1")).toBeVisible();
  expect(screen.getByText("站点生效 2026.11.22-2")).toBeVisible();
  expect(screen.getByText("有更新版本")).toBeVisible();
  expect(screen.getAllByText("web-1").length).toBeGreaterThan(0);
  expect(screen.getByText("默认导出")).toBeVisible();
  expect(screen.getByText("最近样本")).toBeVisible();
  expect(screen.getByText("https://fixture.example/p1.html")).toBeVisible();
  expect(screen.getByText("web-sample")).toBeVisible();
  expect(screen.getByText("任务备注")).toBeVisible();
  expect(
    screen
      .getAllByRole("link", { name: "web-1" })
      .some((link) => link.getAttribute("href") === "/tasks/web-1"),
  ).toBe(true);
});

it("shows the latest build's model work summary", async () => {
  stubFetch(
    detail({
      build: { build_id: "build-1", state: "FINISHED", outcome: "succeeded" },
    }),
    {
      buildPayload: {
        build_id: "build-1",
        state: "FINISHED",
        outcome: "succeeded",
        reasoning_capture_enabled: true,
        reasoning_live: true,
        reasoning_retained: false,
        model: { providerID: "fixture", id: "model-1", variant: "high" },
        updated_at: date,
      },
      messagesPayload: {
        timeline: [
          {
            kind: "reasoning",
            created_at: date,
            text: "先检查首页和商品页，再选择 stealth 引擎。",
          },
          {
            kind: "tool",
            created_at: date,
            name: "webfetch",
            status: "success",
            input: { url: "https://fixture.example/p1.html" },
            duration_ms: 1200,
          },
        ],
        messages: [
          { created_at: date, role: "assistant", text: "规则已生成并通过样本验证。" },
        ],
      },
    },
  );
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1" },
    <WorkbenchTaskDetailPage />,
  );

  expect(await screen.findByText("Agent 活动摘要")).toBeVisible();
  expect(
    await screen.findByText(
      "先检查首页和商品页，再选择 stealth 引擎。",
      {},
      { timeout: 5000 },
    ),
  ).toBeVisible();
  expect(screen.getAllByText("https://fixture.example/p1.html").length).toBeGreaterThan(
    0,
  );
  expect(screen.getByText("规则已生成并通过样本验证。")).toBeVisible();
});

it("starts a new run from the task detail page", async () => {
  const fetchMock = stubFetch(detail());
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1" },
    <WorkbenchTaskDetailPage />,
    <Route path="/tasks/:taskId" element={<div>运行详情页</div>} />,
  );

  fireEvent.click(await screen.findByRole("button", { name: "新建运行" }));
  expect(await screen.findByText("运行详情页")).toBeInTheDocument();
  await waitFor(() =>
    expect(
      fetchMock.mock.calls.some(
        ([url, init]) =>
          String(url).includes("/api/workbench/tasks/n-1/start") &&
          init?.method === "POST",
      ),
    ).toBe(true),
  );
});

it("disables start with a blocked reason", async () => {
  stubFetch(
    detail({
      actions: {
        can_start: false,
        needs_onboarding: false,
        blocked_reason: "任务已有运行在运行中：web-active",
        can_edit: true,
        export_run_id: "web-1",
        export_source: "latest_production",
      },
    }),
  );
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1" },
    <WorkbenchTaskDetailPage />,
  );

  expect(await screen.findByText("任务已有运行在运行中：web-active")).toBeVisible();
  expect(screen.getByRole("button", { name: "新建运行" })).toBeDisabled();
});

it("disables start in read-only mode", async () => {
  stubFetch(detail(), { readOnly: true });
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1" },
    <WorkbenchTaskDetailPage />,
  );

  expect(await screen.findByText(/当前是只读服务/)).toBeVisible();
  expect(screen.getByRole("button", { name: "新建运行" })).toBeDisabled();
});
