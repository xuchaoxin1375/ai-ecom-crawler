import { screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { BuildMessages, BuildStatus } from "../../lib/api";
import { renderPage } from "../../test/renderPage";
import { BuildWorkSummary } from "./BuildWorkSummary";

const date = "2026-11-30T10:00:00Z";

function build(overrides: Partial<BuildStatus> = {}): BuildStatus {
  return {
    build_id: "build-1",
    batch_id: "b-1",
    site_key: "fixture.example",
    state: "FINISHED",
    outcome: "succeeded",
    mode: "build",
    workspace: null,
    session_id: "ses-1",
    model: { providerID: "fixture", id: "model-1", variant: "high" },
    proxy: null,
    proxy_configured: false,
    error: null,
    rule: null,
    source_rule: null,
    candidate_rule: null,
    validation: null,
    created_at: date,
    updated_at: date,
    started_at: date,
    finished_at: date,
    elapsed_seconds: 12,
    events: [],
    pending_permissions: [],
    pending_dependencies: [],
    trace_available: true,
    reasoning_capture_enabled: true,
    reasoning_live: true,
    reasoning_retained: false,
    repair_limit: 1,
    repair_round: 0,
    repairs: [],
    continuations: [],
    archive: null,
    archive_stats: null,
    catalog: null,
    ...overrides,
  };
}

function messages(overrides: Partial<BuildMessages> = {}): BuildMessages {
  return {
    build_id: "build-1",
    state: "FINISHED",
    live: false,
    messages: [{ created_at: date, text: "规则已生成并通过样本验证。" }],
    reasoning: [],
    reasoning_retained: false,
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
    timeline_truncated: false,
    truncated: false,
    ...overrides,
  };
}

function stubFetch(
  buildBody: BuildStatus,
  messageBody: BuildMessages,
): ReturnType<typeof vi.fn> {
  const fetchMock = vi.fn(async (input: RequestInfo | URL) => {
    const url = typeof input === "string" ? input : input.toString();
    if (url.includes("/api/builds/build-1/messages")) {
      return new Response(JSON.stringify(messageBody), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    if (url.includes("/api/builds/build-1")) {
      return new Response(JSON.stringify({ build: buildBody }), {
        status: 200,
        headers: { "Content-Type": "application/json" },
      });
    }
    throw new Error(`unexpected fetch: ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  vi.unstubAllGlobals();
});

it("shows reasoning, tool calls and the final assistant message", async () => {
  stubFetch(build(), messages());
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1" },
    <BuildWorkSummary buildId="build-1" />,
  );

  expect(await screen.findByText("Agent 活动摘要")).toBeVisible();
  expect(
    await screen.findByText(
      "先检查首页和商品页，再选择 stealth 引擎。",
      {},
      { timeout: 5000 },
    ),
  ).toBeVisible();
  expect(screen.getByText("抓取")).toBeVisible();
  expect(screen.getByText("https://fixture.example/p1.html")).toBeVisible();
  expect(screen.getByText("1.2 s")).toBeVisible();
  expect(screen.getByText("规则已生成并通过样本验证。")).toBeVisible();
  expect(
    screen.getByRole("link", { name: /打开构建详情与完整 Agent 活动/ }),
  ).toHaveAttribute("href", "/builds/build-1");
});

it("explains when the build did not capture reasoning", async () => {
  stubFetch(build({ reasoning_capture_enabled: false }), messages({ timeline: [] }));
  renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1" },
    <BuildWorkSummary buildId="build-1" />,
  );

  expect(
    await screen.findByText(
      "本次构建未开启思考记录；工具调用和模型结论仍可查看。",
      {},
      { timeout: 5000 },
    ),
  ).toBeVisible();
  expect(screen.getByText("规则已生成并通过样本验证。")).toBeVisible();
});

it("renders nothing without a build", () => {
  const { container } = renderPage(
    "/workbench/tasks/:nodeId",
    { pathname: "/workbench/tasks/n-1" },
    <BuildWorkSummary buildId={null} />,
  );
  expect(container).toBeEmptyDOMElement();
});
