import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type {
  BuildAttributeAudit as AttributeAudit,
  BuildMessages,
  BuildStatus,
  BuildVisualEvidence as VisualEvidence,
  SiteRuleResponse,
} from "../../lib/api";
import { renderPage, type RenderEntry } from "../../test/renderPage";
import { BuildDetailPage } from "./BuildDetailPage";

const date = "2026-11-24T10:00:00Z";

function buildFixture(overrides: Partial<BuildStatus> = {}): BuildStatus {
  return {
    build_id: "build-1",
    site_key: "fixture.test",
    state: "RUNNING",
    outcome: null,
    mode: "build",
    harness: { id: "opencode", label: "OpenCode", version: null },
    capabilities: {
      pause_mode: "tool_boundary",
      permissions: "native_ask",
      dependency_requests: true,
      continue_session: true,
      fork_session: true,
      adopt_session: true,
      model_discovery: true,
      model_probe: true,
      session_link: true,
      usage: true,
    },
    workspace: null,
    session_id: null,
    model: null,
    proxy: null,
    proxy_configured: false,
    error: null,
    rule: null,
    created_at: date,
    updated_at: date,
    started_at: date,
    finished_at: null,
    elapsed_seconds: 12,
    events: [],
    pending_permissions: [],
    pending_dependencies: [],
    trace_available: false,
    harness_log_available: false,
    reasoning_capture_enabled: false,
    reasoning_live: false,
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

function messagesFixture(
  build: BuildStatus,
  overrides: Partial<BuildMessages> = {},
): BuildMessages {
  return {
    build_id: build.build_id,
    state: build.state,
    live: false,
    messages: [],
    reasoning: [],
    reasoning_retained: false,
    timeline: [],
    timeline_truncated: false,
    truncated: false,
    ...overrides,
  };
}

class FakeEventSource {
  static instances: FakeEventSource[] = [];

  closed = false;
  onopen: (() => void) | null = null;
  onerror: (() => void) | null = null;
  private listeners = new Map<string, Array<(event: { data: string }) => void>>();

  constructor(readonly url: string) {
    FakeEventSource.instances.push(this);
  }

  addEventListener(type: string, listener: (event: { data: string }) => void) {
    const list = this.listeners.get(type) ?? [];
    list.push(listener);
    this.listeners.set(type, list);
  }

  close() {
    this.closed = true;
  }

  emit(type: string, payload: unknown) {
    const event = { data: JSON.stringify(payload) };
    for (const listener of this.listeners.get(type) ?? []) listener(event);
  }
}

async function renderBuild(
  build: BuildStatus,
  config: Response | object,
  entry: RenderEntry = "/builds/build-1",
  siteRule?: SiteRuleResponse,
  messagesOverrides: Partial<BuildMessages> = {},
) {
  let currentSiteRule = siteRule;
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.split("?")[0];
    if (path === "/api/builds/build-1") return Response.json({ build });
    if (path === "/api/builds/build-1/messages")
      return Response.json(messagesFixture(build, messagesOverrides));
    if (path === "/api/builds/build-1/efficiency") {
      return Response.json({
        schema_version: 1,
        build_id: "build-1",
        available: false,
        reason: "trace_missing",
      });
    }
    if (path === "/api/builds/build-1/session-link") {
      const available = Boolean(build.session_id) && build.state !== "CANCELLED";
      return Response.json({
        session_id: build.session_id,
        url: available
          ? `http://127.0.0.1:49376/server/aHR0cDovLzEyNy4wLjAuMTo0OTM3Ng/session/${build.session_id}`
          : null,
        available,
        reason: !build.session_id
          ? "NO_SESSION"
          : build.state === "CANCELLED"
            ? "SESSION_DELETED"
            : null,
      });
    }
    if (path === "/api/builds/build-1/pause" && init?.method === "POST") {
      return Response.json({
        accepted: true,
        build: { ...build, state: "PAUSED" },
      });
    }
    if (path === "/api/builds/build-1/interject" && init?.method === "POST") {
      return Response.json({
        accepted: true,
        build: { ...build, state: "RUNNING" },
      });
    }
    if (
      (path === "/api/builds/build-1/rebuild" ||
        path === "/api/builds/build-1/rewrite" ||
        path === "/api/builds/build-1/repair-candidate") &&
      init?.method === "POST"
    ) {
      return Response.json({
        accepted: true,
        build: {
          ...build,
          build_id: "build-2",
          state: "QUEUED",
          outcome: null,
          started_at: null,
          finished_at: null,
        },
      });
    }
    if (path === "/api/builds/build-2") {
      return Response.json({
        build: {
          ...build,
          build_id: "build-2",
          state: "QUEUED",
          outcome: null,
          started_at: null,
          finished_at: null,
        },
      });
    }
    if (path === "/api/builds/build-2/messages") {
      return Response.json(
        messagesFixture({ ...build, build_id: "build-2", state: "QUEUED" }),
      );
    }
    if (path === "/api/builds/config") {
      if (config instanceof Response) return config;
      return Response.json(config);
    }
    if (path === "/api/sites/fixture.test/rule" && currentSiteRule) {
      return Response.json(currentSiteRule);
    }
    const sourceMatch = path.match(
      /^\/api\/rules\/([^/]+)\/versions\/([^/]+)\/source$/,
    );
    if (sourceMatch) {
      return Response.json({
        rule_id: decodeURIComponent(sourceMatch[1]),
        rule_version: decodeURIComponent(sourceMatch[2]),
        sha256: "a".repeat(64),
        actual_sha256: "a".repeat(64),
        sha256_matches: true,
        status: "candidate",
        path: "fixture.yaml",
        content: 'rule_id: "fixture-rule"\nrule_version: "2026.11.28-1"\n',
        format: "yaml",
        kind: "candidate",
        empty: false,
      });
    }
    if (/^\/api\/feedback\/[^/]+\/rerun$/.test(path) && init?.method === "POST") {
      return Response.json({
        accepted: true,
        created: true,
        task: { task_id: "web-rerun" },
        feedback: {},
        feedbacks: [{ feedback_id: "fb-1" }, { feedback_id: "fb-2" }],
      });
    }
    if (
      path === "/api/sites/fixture.test/rule/activate" &&
      init?.method === "POST" &&
      currentSiteRule
    ) {
      const body = JSON.parse(String(init.body));
      currentSiteRule = {
        ...currentSiteRule,
        active: {
          rule_version: body.rule_version,
          sha256: "a".repeat(64),
          path: "rules/fixture.yaml",
          activated_at: date,
        },
        candidates: [],
      };
      return Response.json({
        activated: true,
        site: {
          site_key: "fixture.test",
          active: currentSiteRule.active,
        },
        previous: { rule_version: "2026.11.27-1", sha256: "b".repeat(64) },
      });
    }
    throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  renderPage("/builds/:buildId", entry, <BuildDetailPage />);
  return fetchMock;
}

afterEach(() => vi.unstubAllGlobals());

it("does not render an empty approvals module", async () => {
  const build = buildFixture();
  await renderBuild(build, {
    available: true,
    reasoning_capture_enabled: false,
    max_repair_rounds: 0,
  });

  await screen.findByRole("heading", { name: "fixture.test" });
  expect(
    screen.queryByRole("region", { name: "构建等待审批" }),
  ).not.toBeInTheDocument();
});

it("uses the origin task name as the build title", async () => {
  const build = buildFixture({
    origin_task: { node_id: "n-1", name: "SkatePro España" },
  });
  await renderBuild(build, {
    available: true,
    reasoning_capture_enabled: false,
    max_repair_rounds: 0,
  });

  expect(await screen.findByRole("heading", { name: "SkatePro España" })).toBeVisible();
});

it("shows resume and cancel controls while a build is pausing", async () => {
  const build = buildFixture({ state: "PAUSING" });
  await renderBuild(build, {
    available: true,
    reasoning_capture_enabled: false,
    max_repair_rounds: 0,
  });

  expect(await screen.findByRole("button", { name: "继续构建" })).toBeVisible();
  expect(screen.getByRole("button", { name: "取消构建" })).toBeVisible();
});

it("shows pause and cancel controls while a build is running", async () => {
  const build = buildFixture({ state: "RUNNING" });
  await renderBuild(build, {
    available: true,
    reasoning_capture_enabled: false,
    max_repair_rounds: 0,
  });

  expect(await screen.findByRole("button", { name: "暂停构建" })).toBeVisible();
  expect(screen.getByRole("button", { name: "取消构建" })).toBeVisible();
});

it("sends an interjection when the build is paused", async () => {
  const build = buildFixture({
    state: "PAUSING",
    session_id: "ses-fixture",
    workspace: "C:/tmp/build-fixture",
  });
  const fetchMock = await renderBuild(build, {
    available: true,
    reasoning_capture_enabled: false,
    max_repair_rounds: 0,
  });

  fireEvent.click(await screen.findByRole("tab", { name: /Agent 活动/ }));
  const shell = await screen.findByTestId("agent-composer-input-shell");
  const input = shell.querySelector("textarea") as HTMLTextAreaElement;
  expect(input).toBeTruthy();
  fireEvent.change(input, {
    target: { value: "把价格口径固定为页面公开价" },
  });
  const send = await screen.findByRole("button", { name: "发送插话" });
  expect(send).toBeEnabled();
  fireEvent.click(send);

  await waitFor(() =>
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/builds/build-1/interject",
      expect.objectContaining({ method: "POST" }),
    ),
  );
});

it("blocks resume while an approval is pending", async () => {
  const build = buildFixture({
    state: "PAUSING",
    pending_permissions: [
      { id: "perm-1", action: "shell", resources: ["npm install"] },
    ],
  });
  await renderBuild(build, {
    available: true,
    reasoning_capture_enabled: false,
    max_repair_rounds: 0,
  });

  expect(await screen.findByRole("button", { name: "继续构建" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "取消构建" })).toBeEnabled();
});

it("shows the visible-browser assistance notice when enabled", async () => {
  const build = buildFixture({ build_assist: true });
  await renderBuild(build, {
    available: true,
    reasoning_capture_enabled: false,
    max_repair_rounds: 0,
  });

  expect(await screen.findByText("本次构建允许可见浏览器协助")).toBeVisible();
});

it("puts pending approvals before the build summary", async () => {
  const build = buildFixture({
    pending_permissions: [
      { id: "perm-1", action: "shell", resources: ["npm install"] },
    ],
  });
  await renderBuild(build, {
    available: true,
    reasoning_capture_enabled: false,
    max_repair_rounds: 0,
  });

  const approvals = await screen.findByRole("region", {
    name: "构建等待审批",
  });
  const summary = screen.getByRole("region", { name: "构建概览" });
  expect(
    approvals.compareDocumentPosition(summary) & Node.DOCUMENT_POSITION_FOLLOWING,
  ).toBeTruthy();
});

it("blocks continuing an interrupted build when the service is unavailable", async () => {
  const build = buildFixture({ state: "FINISHED", outcome: "interrupted" });
  await renderBuild(build, {
    available: false,
    reasoning_capture_enabled: false,
    max_repair_rounds: 0,
  });

  fireEvent.click(await screen.findByRole("tab", { name: /Agent 活动/ }));
  const button = await screen.findByRole("button", { name: "发送并继续" });
  expect(button).toBeDisabled();
  expect((await screen.findAllByText(/未配置构建 Agent/)).length).toBeGreaterThan(0);
});

it("shows a retry when build configuration cannot be read", async () => {
  const build = buildFixture({ state: "FINISHED", outcome: "interrupted" });
  await renderBuild(build, new Response("unavailable", { status: 503 }));

  expect((await screen.findAllByText(/无法读取构建服务配置/)).length).toBeGreaterThan(
    0,
  );
  expect(
    (await screen.findAllByRole("button", { name: "重试读取配置" })).length,
  ).toBeGreaterThan(0);
  fireEvent.click(screen.getByRole("tab", { name: /Agent 活动/ }));
  expect(screen.getByRole("button", { name: "发送并继续" })).toBeDisabled();
});

it("switches between build status, evidence, repairs and logs", async () => {
  const build = buildFixture({
    state: "FINISHED",
    outcome: "succeeded",
    validation: {
      status: "PASSED",
      candidate_smoke: {
        executed: true,
        valid_products: 6,
        failed_products: 0,
        excluded_products: 0,
        currencies: { GBP: 6 },
      },
      issue_checks: [],
      regression: {
        executed: true,
        required: false,
        required_checked: 0,
        checked: 0,
        regressions: [],
      },
      content_audit: { products_checked: 6, description_gaps: 0 },
      diff: { changed_fields: ["price_selector"], discovery_changed: false },
      evidence_sha256: "a".repeat(64),
    },
    repairs: [
      {
        round: 1,
        started_at: date,
        finished_at: date,
        error: "价格选择器为空",
        resolved: true,
      },
    ],
    trace_available: true,
    harness_log_available: true,
  });
  await renderBuild(build, {
    available: true,
    reasoning_capture_enabled: false,
    max_repair_rounds: 1,
  });

  expect(await screen.findByRole("heading", { name: "构建事实" })).toBeVisible();
  fireEvent.click(screen.getByRole("tab", { name: /验证证据/ }));
  expect(await screen.findByRole("heading", { name: "验证证据" })).toBeVisible();
  fireEvent.click(screen.getByRole("tab", { name: /修复轮次/ }));
  expect(await screen.findByRole("heading", { name: "自动修复轮次" })).toBeVisible();
  fireEvent.click(screen.getByRole("tab", { name: /Agent 活动/ }));
  expect(await screen.findByRole("heading", { name: "Agent 对话" })).toBeVisible();
  expect(
    within(screen.getByRole("tabpanel")).getByRole("button", {
      name: "下载构建过程",
    }),
  ).toBeVisible();
  expect(
    within(screen.getByRole("tabpanel")).getByRole("button", {
      name: "Harness 日志",
    }),
  ).toBeVisible();
});

it("shows validating as host review and explains the composer lock", async () => {
  const build = buildFixture({ state: "VALIDATING", finished_at: null });
  await renderBuild(build, {
    available: true,
    reasoning_capture_enabled: false,
    max_repair_rounds: 1,
  });

  fireEvent.click(await screen.findByRole("tab", { name: /Agent 活动/ }));
  expect(await screen.findByText(/Agent 已完成，主机验证中/)).toBeVisible();
  expect(screen.getAllByText("验证中").length).toBeGreaterThan(0);
  expect(screen.queryByText("实时")).not.toBeInTheDocument();
});

it("refreshes the build as soon as the SSE stream ends", async () => {
  const original = globalThis.EventSource;
  FakeEventSource.instances = [];
  globalThis.EventSource = FakeEventSource as unknown as typeof EventSource;
  try {
    const build = buildFixture({ state: "RUNNING", session_id: "ses-1" });
    const fetchMock = await renderBuild(build, {
      available: true,
      reasoning_capture_enabled: false,
      max_repair_rounds: 1,
    });
    await screen.findByRole("heading", { name: "构建事实" });
    await waitFor(() => expect(FakeEventSource.instances.length).toBeGreaterThan(0));
    const buildRequests = () =>
      fetchMock.mock.calls.filter(
        ([url]) => String(url).split("?")[0] === "/api/builds/build-1",
      ).length;
    const before = buildRequests();
    act(() => FakeEventSource.instances[0]!.emit("end", {}));
    await waitFor(() => expect(buildRequests()).toBeGreaterThan(before));
  } finally {
    globalThis.EventSource = original;
  }
});

it("renders visual evidence in its own agent activity tab", async () => {
  const visual: VisualEvidence = {
    available: true,
    status: "complete",
    items: [
      {
        kind: "screenshot",
        name: "product-viewport.png",
        url: "/api/builds/build-1/visual/product-viewport.png",
        bytes: 1200,
        content_type: "image/png",
      },
    ],
  };
  const build = buildFixture({
    state: "FINISHED",
    outcome: "succeeded",
    trace_available: true,
  });
  await renderBuild(
    build,
    {
      available: true,
      reasoning_capture_enabled: false,
      max_repair_rounds: 0,
    },
    "/builds/build-1",
    undefined,
    { visual_evidence: visual },
  );

  fireEvent.click(await screen.findByRole("tab", { name: /Agent 活动/ }));
  const visualTab = await screen.findByRole("tab", { name: "视觉证据" });
  const log = await screen.findByRole("log", { name: "Agent 对话" });
  expect(log).not.toContainElement(visualTab);

  fireEvent.click(visualTab);
  const visualPanel = screen.getByRole("tabpanel", { name: "视觉证据" });
  expect(
    within(visualPanel).getByRole("button", {
      name: "查看商品页截图：product-viewport.png",
    }),
  ).toBeVisible();
});

it("renders attribute audit in its own agent activity tab", async () => {
  const audit: AttributeAudit = {
    available: true,
    status: "complete",
    groups: [
      {
        label: "Talla",
        kind: "option",
        values: ["S", "M"],
        extracted_values: ["S", "M"],
        status: "complete",
      },
    ],
  };
  await renderBuild(
    buildFixture({
      state: "FINISHED",
      outcome: "succeeded",
      trace_available: true,
    }),
    {
      available: true,
      reasoning_capture_enabled: false,
      max_repair_rounds: 0,
    },
    "/builds/build-1",
    undefined,
    { attribute_audit: audit },
  );

  fireEvent.click(await screen.findByRole("tab", { name: /Agent 活动/ }));
  fireEvent.click(await screen.findByRole("tab", { name: "属性审阅" }));
  const auditPanel = screen.getByRole("tabpanel", { name: "属性审阅" });
  expect(within(auditPanel).getByText("Talla")).toBeVisible();

  fireEvent.click(screen.getByRole("tab", { name: /验证证据/ }));
  expect(screen.queryByText("属性审阅")).not.toBeInTheDocument();
});

it("keeps build list filters on the back link", async () => {
  await renderBuild(
    buildFixture({ state: "FINISHED", outcome: "succeeded" }),
    {
      available: true,
      reasoning_capture_enabled: false,
      max_repair_rounds: 0,
    },
    {
      pathname: "/builds/build-1",
      state: {
        listReturn: {
          href: "/builds?state=active&mode=repair",
          label: "构建记录",
          scrollTop: 300,
          focusKey: "build-1",
        },
      },
    },
  );

  const back = await screen.findByRole("link", { name: "返回构建记录" });
  expect(back).toHaveAttribute("href", "/builds?state=active&mode=repair");
});

it("opens the build session in OpenCode Web when available", async () => {
  const build = buildFixture({
    state: "FINISHED",
    outcome: "succeeded",
    session_id: "ses-fixture",
  });
  await renderBuild(build, {
    available: true,
    reasoning_capture_enabled: false,
    max_repair_rounds: 0,
  });

  const link = await screen.findByRole("link", {
    name: /在 OpenCode 中打开/,
  });
  expect(link).toHaveAttribute(
    "href",
    "http://127.0.0.1:49376/server/aHR0cDovLzEyNy4wLjAuMTo0OTM3Ng/session/ses-fixture",
  );
  expect(link).toHaveAttribute("target", "_blank");
  expect(screen.getByRole("button", { name: "复制 OpenCode 会话 ID" })).toBeVisible();
});

it("uses the harness label for session actions", async () => {
  const build = buildFixture({
    state: "FINISHED",
    outcome: "succeeded",
    session_id: "ses-fixture",
    harness: { id: "pi", label: "Pi Agent", version: "1.0" },
  });
  await renderBuild(build, {
    available: true,
    reasoning_capture_enabled: false,
    max_repair_rounds: 0,
  });

  expect(await screen.findByRole("link", { name: /在 Pi Agent 中打开/ })).toBeVisible();
  expect(screen.getByRole("button", { name: "复制 Pi Agent 会话 ID" })).toBeVisible();
});

it("explains why a cancelled build cannot receive another instruction", async () => {
  const build = buildFixture({
    state: "CANCELLED",
    outcome: "cancelled",
    session_id: "ses-fixture",
    workspace: "C:/tmp/build-fixture",
  });
  await renderBuild(build, {
    available: true,
    reasoning_capture_enabled: false,
    max_repair_rounds: 0,
  });

  expect(
    await screen.findByRole("heading", { name: "构建已取消，不能继续输入" }),
  ).toBeVisible();
  fireEvent.click(screen.getByRole("tab", { name: /Agent 活动/ }));
  expect(screen.getAllByText(/构建已取消，不能继续输入/).length).toBeGreaterThan(0);
  expect(screen.getAllByText(/原 OpenCode 会话已结束/).length).toBeGreaterThan(0);
  expect(screen.getByRole("button", { name: "发送并继续" })).toBeDisabled();
  const input = screen.getByLabelText("给 Agent 的补充指令");
  expect(input).toBeDisabled();
  expect(input).toHaveAttribute("tabindex", "-1");
  expect(screen.getByTestId("agent-composer-input-shell")).toHaveClass(
    "composer-locked",
  );
  fireEvent.pointerDown(screen.getByTestId("agent-composer-input-shell"));
  expect(screen.getByTestId("agent-composer-input-shell")).toHaveAttribute(
    "data-denied",
    "true",
  );
  expect(input).not.toHaveFocus();
});

it("pauses the current turn from the conversation composer", async () => {
  const build = buildFixture({
    state: "RUNNING",
    outcome: null,
    session_id: "ses-fixture",
    workspace: "C:/tmp/build-fixture",
  });
  const fetchMock = await renderBuild(build, {
    available: true,
    reasoning_capture_enabled: false,
    max_repair_rounds: 0,
  });

  fireEvent.click(await screen.findByRole("tab", { name: /Agent 活动/ }));
  const stop = await screen.findByRole("button", { name: "暂停本轮" });
  expect(stop).toBeEnabled();
  fireEvent.click(stop);

  await waitFor(() =>
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/builds/build-1/pause",
      expect.objectContaining({ method: "POST" }),
    ),
  );
});

it("keeps continuing the session separate from rebuilding", async () => {
  const build = buildFixture({
    state: "FINISHED",
    outcome: "failed",
    error: "价格选择器为空",
    session_id: "ses-fixture",
    workspace: "C:/tmp/build-fixture",
  });
  await renderBuild(build, {
    available: true,
    reasoning_capture_enabled: false,
    max_repair_rounds: 1,
  });

  expect(
    (await screen.findAllByRole("button", { name: "继续对话" })).length,
  ).toBeGreaterThan(0);
  fireEvent.click(screen.getByRole("tab", { name: /Agent 活动/ }));
  expect(screen.getByRole("button", { name: "发送并继续" })).toBeVisible();
  fireEvent.click(screen.getByRole("tab", { name: "构建状态" }));
  fireEvent.pointerDown(screen.getByRole("button", { name: "更多构建操作" }), {
    button: 0,
  });
  expect(await screen.findByRole("menuitem", { name: /重新构建…/ })).toBeVisible();
  expect(screen.getByRole("menuitem", { name: "下载诊断包（ZIP）" })).toBeVisible();
});

it("rebuilds from the build detail and opens the new build", async () => {
  const build = buildFixture({
    state: "FINISHED",
    outcome: "failed",
    error: "价格选择器为空",
  });
  const fetchMock = await renderBuild(build, {
    available: true,
    reasoning_capture_enabled: false,
    max_repair_rounds: 1,
  });

  fireEvent.pointerDown(await screen.findByRole("button", { name: "更多构建操作" }), {
    button: 0,
  });
  fireEvent.click(await screen.findByRole("menuitem", { name: /重新构建…/ }));
  const dialog = await screen.findByRole("dialog");
  expect(within(dialog).getByText(/站点已有生效规则时按规则修复处理/)).toBeVisible();
  expect(within(dialog).getByText(/模型按当前模型池重新选择/)).toBeVisible();
  fireEvent.click(within(dialog).getByRole("button", { name: "重新构建" }));

  await waitFor(() =>
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/builds/build-1/rebuild",
      expect.objectContaining({ method: "POST" }),
    ),
  );
  const rebuildCall = fetchMock.mock.calls.find(
    ([url, init]) =>
      String(url) === "/api/builds/build-1/rebuild" &&
      (init as RequestInit | undefined)?.method === "POST",
  );
  expect(
    JSON.parse(String((rebuildCall?.[1] as RequestInit | undefined)?.body)),
  ).toMatchObject({ max_seconds: 1200, max_total_seconds: 1200 });
  await waitFor(() =>
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/builds/build-2",
      expect.objectContaining({ signal: expect.anything() }),
    ),
  );
});

it("rewrites the rule from the build detail and opens the new build", async () => {
  const build = buildFixture({
    state: "FINISHED",
    outcome: "failed",
    error: "价格选择器为空",
    rule: {
      rule_id: "fixture-rule",
      rule_version: "2026.11.28-1",
      path: "rules/fixture.yaml",
    },
    source_rule: {
      rule_version: "2026.11.27-1",
      sha256: "b".repeat(64),
    },
  });
  const fetchMock = await renderBuild(build, {
    available: true,
    reasoning_capture_enabled: false,
    max_repair_rounds: 1,
  });

  fireEvent.pointerDown(await screen.findByRole("button", { name: "更多构建操作" }), {
    button: 0,
  });
  fireEvent.click(await screen.findByRole("menuitem", { name: /全量重写规则…/ }));
  const dialog = await screen.findByRole("dialog");
  expect(within(dialog).getByText(/可能改变发现源和范围/)).toBeVisible();
  expect(within(dialog).getByText(/旧规则在候选激活前继续生效/)).toBeVisible();
  fireEvent.click(within(dialog).getByRole("button", { name: "全量重写" }));

  await waitFor(() =>
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/builds/build-1/rewrite",
      expect.objectContaining({ method: "POST" }),
    ),
  );
  await waitFor(() =>
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/builds/build-2",
      expect.objectContaining({ signal: expect.anything() }),
    ),
  );
});

it("continues from a failed candidate and opens the new build", async () => {
  const validation = {
    status: "FAILED" as const,
    candidate_smoke: {
      executed: true,
      valid_products: 2,
      failed_products: 0,
      excluded_products: 0,
      currencies: { EUR: 2 },
    },
    issue_checks: [],
    regression: {
      executed: true,
      required: true,
      required_checked: 2,
      checked: 2,
      regressions: [
        {
          field: "price_amount",
          sample: "https://fixture.test/p/1",
          before: "10.00",
          after: "8.00",
        },
      ],
    },
    content_audit: { products_checked: 2, description_gaps: 0 },
    diff: { changed_fields: ["price_amount"], discovery_changed: false },
    evidence_sha256: "a".repeat(64),
  };
  const build = buildFixture({
    state: "FINISHED",
    outcome: "succeeded",
    mode: "repair",
    rule: {
      rule_id: "fixture-rule",
      rule_version: "2026.11.28-1",
      path: "rules/fixture.yaml",
    },
    source_rule: { rule_version: "2026.11.27-1", sha256: "b".repeat(64) },
    candidate_rule: { rule_version: "2026.11.28-1", sha256: "a".repeat(64) },
    validation,
  });
  const fetchMock = await renderBuild(build, {
    available: true,
    reasoning_capture_enabled: false,
    max_repair_rounds: 1,
  });

  expect(await screen.findByRole("button", { name: "沿用旧模型会话…" })).toBeDisabled();
  expect(screen.getByText(/源构建没有可复用的模型会话；只能使用回放/)).toBeVisible();

  fireEvent.click(await screen.findByRole("button", { name: "基于本次候选继续修复…" }));
  const dialog = await screen.findByRole("dialog");
  expect(within(dialog).getByText(/以这次构建的失败候选为起点/)).toBeVisible();
  expect(within(dialog).getByText(/脱敏摘要/)).toBeVisible();
  expect(within(dialog).getByText(/回归基线仍是任务当前规则/)).toBeVisible();
  fireEvent.click(within(dialog).getByRole("button", { name: "继续修复" }));

  await waitFor(() =>
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/builds/build-1/repair-candidate",
      expect.objectContaining({
        method: "POST",
        body: expect.stringContaining('"context_mode":"replay"'),
      }),
    ),
  );
  await waitFor(() =>
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/builds/build-2",
      expect.objectContaining({ signal: expect.anything() }),
    ),
  );
});

it("starts a fork repair from the build detail", async () => {
  const validation = {
    status: "FAILED" as const,
    candidate_smoke: {
      executed: true,
      valid_products: 2,
      failed_products: 0,
      excluded_products: 0,
      currencies: { EUR: 2 },
    },
    issue_checks: [],
    regression: {
      executed: false,
      required: false,
      required_checked: 0,
      checked: 0,
      regressions: [],
    },
    content_audit: { products_checked: 2, description_gaps: 0 },
    diff: { changed_fields: ["price_amount"], discovery_changed: false },
    evidence_sha256: "a".repeat(64),
  };
  const build = buildFixture({
    state: "FINISHED",
    outcome: "succeeded",
    mode: "repair",
    session_id: "ses_build-1",
    workspace: "C:\\tmp\\build-1",
    rule: {
      rule_id: "fixture-rule",
      rule_version: "2026.11.28-1",
      path: "rules/fixture.yaml",
    },
    source_rule: { rule_version: "2026.11.27-1", sha256: "b".repeat(64) },
    candidate_rule: { rule_version: "2026.11.28-1", sha256: "a".repeat(64) },
    validation,
  });
  const fetchMock = await renderBuild(build, {
    available: true,
    reasoning_capture_enabled: false,
    max_repair_rounds: 1,
  });

  fireEvent.click(await screen.findByRole("button", { name: "沿用旧模型会话…" }));
  const dialog = await screen.findByRole("dialog");
  expect(
    within(dialog).getByRole("heading", { name: "沿用旧模型会话继续修复？" }),
  ).toBeVisible();
  expect(within(dialog).getByText(/旧构建、旧会话和旧工作区不被追加/)).toBeVisible();
  fireEvent.click(within(dialog).getByRole("button", { name: "沿用旧会话" }));

  await waitFor(() =>
    expect(fetchMock).toHaveBeenCalledWith(
      "/api/builds/build-1/repair-candidate",
      expect.objectContaining({
        method: "POST",
        body: expect.stringContaining('"context_mode":"fork"'),
      }),
    ),
  );
});

it("activates a verified candidate from the build detail", async () => {
  const validation = {
    status: "PASSED" as const,
    candidate_smoke: {
      executed: true,
      valid_products: 6,
      failed_products: 0,
      excluded_products: 0,
      currencies: { GBP: 6 },
    },
    issue_checks: [],
    regression: {
      executed: true,
      required: false,
      required_checked: 0,
      checked: 0,
      regressions: [],
    },
    content_audit: { products_checked: 6, description_gaps: 0 },
    diff: { changed_fields: ["description_selector"], discovery_changed: false },
    evidence_sha256: "a".repeat(64),
  };
  const build = buildFixture({
    state: "FINISHED",
    outcome: "succeeded",
    mode: "repair",
    rule: {
      rule_id: "fixture-rule",
      rule_version: "2026.11.28-1",
      path: "rules/fixture.yaml",
    },
    source_rule: { rule_version: "2026.11.27-1", sha256: "b".repeat(64) },
    candidate_rule: { rule_version: "2026.11.28-1", sha256: "a".repeat(64) },
    change_summary: {
      rule_id: "fixture-rule",
      rule_version: "2026.11.28-1",
      parent_version: "2026.11.27-1",
      changed_fields: ["description_selector"],
      discovery_changed: false,
      scope_changed: false,
      market_changed: false,
      currency_changed: false,
    },
    validation,
  });
  const siteRule: SiteRuleResponse = {
    site_key: "fixture.test",
    rule_id: "fixture-rule",
    active: {
      rule_version: "2026.11.27-1",
      sha256: "b".repeat(64),
      path: "rules/fixture.yaml",
      activated_at: date,
    },
    candidates: [
      {
        rule_version: "2026.11.28-1",
        sha256: "a".repeat(64),
        build_id: "build-1",
        validation_status: "PASSED",
        validation,
        change_summary: {
          rule_id: "fixture-rule",
          rule_version: "2026.11.28-1",
          parent_version: "2026.11.27-1",
          changed_fields: ["description_selector"],
          discovery_changed: false,
          scope_changed: false,
          market_changed: false,
          currency_changed: false,
        },
        created_at: date,
      },
    ],
    stale_tasks: 0,
    open_feedback: 0,
    retired_at: null,
    retired_by: null,
  };
  const fetchMock = await renderBuild(
    build,
    {
      available: true,
      reasoning_capture_enabled: false,
      max_repair_rounds: 1,
    },
    "/builds/build-1",
    siteRule,
  );

  expect(await screen.findByRole("heading", { name: "规则候选" })).toBeVisible();
  expect(
    await screen.findByRole("region", { name: "本次规则源码 YAML" }),
  ).toHaveTextContent('rule_id: "fixture-rule"');
  fireEvent.click(await screen.findByRole("button", { name: "激活规则" }));
  const dialog = await screen.findByRole("dialog");
  fireEvent.click(within(dialog).getByRole("button", { name: "激活规则" }));

  expect(await screen.findByText(/候选规则已激活/)).toBeVisible();
  expect(fetchMock).toHaveBeenCalledWith(
    "/api/sites/fixture.test/rule/activate",
    expect.objectContaining({ method: "POST" }),
  );
});

it("explains why incomplete candidate evidence blocks activation", async () => {
  const validation = {
    status: "INCOMPLETE" as const,
    candidate_smoke: {
      executed: true,
      valid_products: 2,
      failed_products: 0,
      excluded_products: 0,
      currencies: { GBP: 2 },
    },
    issue_checks: [],
    regression: {
      executed: false,
      required: true,
      required_checked: 3,
      checked: 0,
      regressions: [],
    },
    content_audit: { products_checked: 2, description_gaps: 0 },
    diff: { changed_fields: ["description_selector"], discovery_changed: false },
    evidence_sha256: "a".repeat(64),
  };
  const build = buildFixture({
    state: "FINISHED",
    outcome: "succeeded",
    mode: "repair",
    rule: {
      rule_id: "fixture-rule",
      rule_version: "2026.11.28-1",
      path: "rules/fixture.yaml",
    },
    source_rule: { rule_version: "2026.11.27-1", sha256: "b".repeat(64) },
    candidate_rule: { rule_version: "2026.11.28-1", sha256: "a".repeat(64) },
    change_summary: {
      rule_id: "fixture-rule",
      rule_version: "2026.11.28-1",
      parent_version: "2026.11.27-1",
      changed_fields: ["description_selector"],
      discovery_changed: false,
      scope_changed: false,
      market_changed: false,
      currency_changed: false,
    },
    validation,
  });
  const siteRule: SiteRuleResponse = {
    site_key: "fixture.test",
    rule_id: "fixture-rule",
    active: {
      rule_version: "2026.11.27-1",
      sha256: "b".repeat(64),
      path: "rules/fixture.yaml",
      activated_at: date,
    },
    candidates: [
      {
        rule_version: "2026.11.28-1",
        sha256: "a".repeat(64),
        build_id: "build-1",
        validation_status: "INCOMPLETE",
        validation,
        change_summary: {
          rule_id: "fixture-rule",
          rule_version: "2026.11.28-1",
          parent_version: "2026.11.27-1",
          changed_fields: ["description_selector"],
          discovery_changed: false,
          scope_changed: false,
          market_changed: false,
          currency_changed: false,
        },
        created_at: date,
      },
    ],
    stale_tasks: 0,
    open_feedback: 0,
    retired_at: null,
    retired_by: null,
  };
  await renderBuild(
    build,
    {
      available: true,
      reasoning_capture_enabled: false,
      max_repair_rounds: 1,
    },
    "/builds/build-1",
    siteRule,
  );

  expect(await screen.findByText("验证证据不完整，不能激活")).toBeVisible();
  expect(await screen.findByText("候选规则不能激活")).toBeVisible();
  expect(screen.getByText(/现有生效规则不受影响/)).toBeVisible();
  expect(screen.queryByRole("button", { name: "激活规则" })).not.toBeInTheDocument();
  expect(
    await screen.findByText("构建完成，候选规则已安装；验证证据不完整，不能激活。"),
  ).toBeVisible();
});

it("links merged feedback and creates one shared rerun", async () => {
  const build = buildFixture({
    state: "FINISHED",
    outcome: "succeeded",
    mode: "repair",
    feedback_id: "fb-1",
    feedback_ids: ["fb-1", "fb-2"],
    feedbacks: [
      {
        feedback_id: "fb-1",
        task_id: "web-old-1",
        status: "AWAITING_RERUN",
        category: "DESCRIPTION",
        expectation: "描述应包含规格块",
        applies_to: "CURRENT_RUN",
        rerun_task_id: null,
        resolution: null,
        rule_id: "fixture-rule",
        rule_version: "2026.11.27-1",
      },
      {
        feedback_id: "fb-2",
        task_id: "web-old-2",
        status: "AWAITING_RERUN",
        category: "BASIC_FIELDS",
        expectation: "名称字段缺失",
        applies_to: "CURRENT_RUN",
        rerun_task_id: null,
        resolution: null,
        rule_id: "fixture-rule",
        rule_version: "2026.11.27-1",
      },
    ],
  });
  await renderBuild(build, {
    available: true,
    reasoning_capture_enabled: false,
    max_repair_rounds: 1,
  });

  expect(await screen.findByRole("heading", { name: "关联反馈" })).toBeVisible();
  const feedbackLinks = await screen.findAllByRole("link", { name: "查看原反馈" });
  expect(feedbackLinks).toHaveLength(2);
  expect(feedbackLinks[0]).toHaveAttribute(
    "href",
    "/tasks/web-old-1?view=quality&feedback=fb-1",
  );

  fireEvent.click(screen.getByRole("button", { name: "创建复跑（覆盖 2 条反馈）" }));
  const dialog = await screen.findByRole("dialog");
  fireEvent.click(within(dialog).getByRole("button", { name: "创建复跑" }));

  expect(
    await screen.findByText(/复跑运行已创建：web-rerun（覆盖 2 条反馈）/),
  ).toBeVisible();
});
