import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type {
  BuildMessages,
  BuildStatus,
  RuleValidation,
  RuleVersionListResponse,
  SiteRuleResponse,
  WorkbenchNode,
} from "../../lib/api";
import { renderPage } from "../../test/renderPage";
import { WorkbenchRuleDrawer } from "./WorkbenchRuleDrawer";

afterEach(() => vi.unstubAllGlobals());

const SITE_KEY = "example.com--abc123";
const RULE_ID = "example-com--abc123-build";
const TASK_NODE = "n-task";

function node(ruleVersion = "2026.11.28-1"): WorkbenchNode {
  return {
    node_id: TASK_NODE,
    node_type: "task",
    parent_id: "g-1",
    name: "example.com",
    sort_order: 0,
    created_at: "2026-11-27T00:00:00Z",
    updated_at: "2026-11-27T00:00:00Z",
    definition: {
      input_url: "https://example.com/",
      domain: "example.com",
      site_key: SITE_KEY,
      batch_id: null,
      country: "GB",
      language: "en-GB",
      market: "GB",
      category: "家具",
      task_type: "product",
      collection_mode: "formal",
      rule_id: RULE_ID,
      rule_version: ruleVersion,
      limits: {},
      proxy: null,
      note: null,
    },
    current_run: null,
    build: { build_id: "build-1", state: "FINISHED", outcome: "succeeded" },
    site_readiness: "ready",
  };
}

function validation(): RuleValidation {
  return {
    status: "PASSED",
    status_reasons: [],
    candidate_smoke: {
      executed: true,
      valid_products: 2,
      failed_products: 0,
      excluded_products: 0,
      currencies: { GBP: 2 },
      product_samples: [
        {
          source_url: "https://example.com/p1.html",
          name: "Example product",
        },
      ],
    },
    issue_checks: [],
    regression: { checked: 2, regressions: [] },
    content_audit: { products_checked: 2, description_gaps: 0 },
    diff: { changed_fields: ["extract.fields.options"], discovery_changed: false },
    evidence_sha256: "e".repeat(64),
  };
}

function siteRule(overrides: Partial<SiteRuleResponse> = {}): SiteRuleResponse {
  return {
    site_key: SITE_KEY,
    rule_id: RULE_ID,
    active: {
      rule_version: "2026.11.28-1",
      sha256: "a".repeat(64),
      path: "example-2026.11.28-1.yaml",
      activated_at: "2026-11-28T07:57:56Z",
    },
    candidates: [
      {
        rule_version: "2026.11.29-1",
        sha256: "b".repeat(64),
        build_id: "build-1",
        validation_status: "PASSED",
        created_at: "2026-11-29T01:00:00Z",
        change_summary: {
          rule_id: RULE_ID,
          rule_version: "2026.11.29-1",
          parent_version: "2026.11.28-1",
          changed_fields: ["extract.fields.options", "schema_version"],
          changed_selectors: [],
          currency_changed: false,
          discovery_changed: false,
          scope_changed: false,
          market_changed: false,
        },
        validation: validation(),
      },
    ],
    stale_tasks: 1,
    open_feedback: 0,
    retired_at: null,
    retired_by: null,
    ...overrides,
  };
}

function ruleVersions(): RuleVersionListResponse {
  const base = {
    rule_id: RULE_ID,
    sha256: "a".repeat(64),
    parent_version: null,
    source_feedback_id: null,
    path: "example.yaml",
    activated_by: null,
    reviewed_by: null,
    reviewed_at: null,
    notes: null,
  };
  return {
    total: 3,
    items: [
      {
        ...base,
        rule_version: "2026.11.29-1",
        status: "candidate",
        source_build_id: "build-1",
        created_at: "2026-11-29T01:00:00Z",
        activated_at: null,
      },
      {
        ...base,
        rule_version: "2026.11.28-1",
        status: "active",
        source_build_id: "build-0",
        created_at: "2026-11-28T01:00:00Z",
        activated_at: "2026-11-28T02:00:00Z",
      },
      {
        ...base,
        rule_version: "2026.11.27-1",
        status: "superseded",
        source_build_id: null,
        created_at: "2026-11-27T01:00:00Z",
        activated_at: "2026-11-27T02:00:00Z",
      },
    ],
  };
}

function build(overrides: Partial<BuildStatus> = {}): BuildStatus {
  return {
    build_id: "build-1",
    batch_id: "b-1",
    site_key: SITE_KEY,
    state: "FINISHED",
    outcome: "succeeded",
    mode: "repair",
    workspace: null,
    session_id: null,
    model: null,
    proxy: null,
    proxy_configured: false,
    error: null,
    rule: { rule_id: RULE_ID, rule_version: "2026.11.29-1", path: "x.yaml" },
    change_summary: {
      rule_id: RULE_ID,
      rule_version: "2026.11.29-1",
      parent_version: "2026.11.28-1",
      changed_fields: ["extract.fields.options", "schema_version"],
      changed_selectors: [],
      currency_changed: false,
      discovery_changed: false,
      scope_changed: false,
      market_changed: false,
    },
    validation: validation(),
    created_at: "2026-11-29T01:00:00Z",
    updated_at: "2026-11-29T01:04:00Z",
    started_at: "2026-11-29T01:00:00Z",
    finished_at: "2026-11-29T01:04:00Z",
    elapsed_seconds: 252,
    events: [],
    pending_permissions: [],
    pending_dependencies: [],
    trace_available: true,
    reasoning_capture_enabled: true,
    reasoning_live: false,
    reasoning_retained: true,
    repair_limit: 1,
    repair_round: 0,
    repairs: [],
    continuations: [],
    archive: null,
    archive_stats: null,
    catalog: null,
    token_usage: { input: 92813, output: 10923, reasoning: 6476 },
    ...overrides,
  };
}

function messages(overrides: Partial<BuildMessages> = {}): BuildMessages {
  return {
    build_id: "build-1",
    state: "FINISHED",
    live: false,
    messages: [],
    reasoning: [],
    reasoning_retained: true,
    timeline: [
      {
        kind: "reasoning",
        created_at: "2026-11-29T01:01:00Z",
        text: "检查依赖属性组后，确认需要从 ProductGroup 变体补齐 Frame。",
      },
      {
        kind: "text",
        created_at: "2026-11-29T01:02:00Z",
        role: "assistant",
        text: "已把 options 提取改为 JSON-LD 聚合，并保留静态选项兜底。",
      },
    ],
    timeline_truncated: false,
    truncated: false,
    ...overrides,
  };
}

function json(body: unknown, status = 200): Promise<Response> {
  return Promise.resolve(
    new Response(JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    }),
  );
}

function renderDrawer(
  site: SiteRuleResponse,
  buildStatus: BuildStatus,
  buildMessages: BuildMessages = messages(),
  onChanged = vi.fn(),
  drawerNode: WorkbenchNode = node(),
) {
  const fetchMock = vi.fn(async (url: string | URL, init?: RequestInit) => {
    const value = String(url);
    if (value.includes(`/api/sites/${SITE_KEY}/rule/activate`)) {
      return json({ activated: true, site: {}, previous: {} });
    }
    if (value.includes(`/api/rules/${RULE_ID}/versions`)) {
      return json(ruleVersions());
    }
    if (value.includes(`/api/sites/${SITE_KEY}/rule`)) {
      return json(site);
    }
    if (value.includes("/builds/build-1/messages")) {
      return json(buildMessages);
    }
    if (value.includes("/builds/build-1")) {
      return json({ build: buildStatus });
    }
    if (
      value.includes(`/api/workbench/tasks/${TASK_NODE}/start`) &&
      init?.method === "POST"
    ) {
      return json({
        created: true,
        task: {
          task_id: "web-sample",
          task_type: "product",
          plan_id: RULE_ID,
          plan_version: "2026.11.29-1",
          site_key: SITE_KEY,
          state: "QUEUED",
          outcome: null,
          stop_reason: null,
          counts: {},
          created_at: "2026-11-29T03:00:00Z",
          updated_at: "2026-11-29T03:00:00Z",
        },
        node_id: TASK_NODE,
      });
    }
    if (value.includes("/api/tasks/web-sample/items")) {
      return json({
        total: 1,
        items: [
          {
            item_id: "new-item",
            item_type: "product",
            url: "https://example.com/p1.html",
            state: "DONE",
            occurred_at: "2026-11-29T03:01:00Z",
            attempts: 1,
            failure_class: null,
            result: {
              product_preview: {
                name: "Example product",
                price_amount: 12.5,
                price_currency: "GBP",
                attributes: "Top#New",
                primary_image_url: "https://example.com/new.jpg",
              },
            },
          },
        ],
      });
    }
    if (value.includes("/api/tasks/web-old/items")) {
      return json({
        total: 1,
        items: [
          {
            item_id: "old-item",
            item_type: "product",
            url: "https://example.com/p1.html",
            state: "DONE",
            occurred_at: "2026-11-28T03:01:00Z",
            attempts: 1,
            failure_class: null,
            result: {
              product_preview: {
                name: "Example product",
                price_amount: 12.5,
                price_currency: "GBP",
                attributes: "Top#Select First:",
                primary_image_url: "https://example.com/old.jpg",
              },
            },
          },
        ],
      });
    }
    if (value.includes("/api/tasks/web-sample")) {
      return json({
        task_id: "web-sample",
        task_type: "product",
        plan_id: RULE_ID,
        plan_version: "2026.11.29-1",
        site_key: SITE_KEY,
        state: "FINISHED",
        outcome: "PARTIAL",
        stop_reason: "BUDGET_EXHAUSTED",
        counts: { valid_products: 1, failed_products: 0 },
        created_at: "2026-11-29T03:00:00Z",
        updated_at: "2026-11-29T03:01:00Z",
      });
    }
    if (
      value.includes(`/api/workbench/tasks/${TASK_NODE}`) &&
      init?.method === "PATCH"
    ) {
      return json({ definition: node() });
    }
    return json({ error: "unexpected request" }, 500);
  });
  vi.stubGlobal("fetch", fetchMock);
  renderPage(
    "/workbench",
    "/workbench",
    <WorkbenchRuleDrawer
      open
      node={drawerNode}
      readOnly={false}
      onClose={() => undefined}
      onChanged={onChanged}
    />,
  );
  return { fetchMock, onChanged };
}

describe("WorkbenchRuleDrawer", () => {
  it("activates a candidate and updates the task definition", async () => {
    const { fetchMock, onChanged } = renderDrawer(siteRule(), build());

    expect(await screen.findByText("任务版本落后")).toBeInTheDocument();
    expect((await screen.findAllByText("2026.11.29-1")).length).toBeGreaterThan(0);
    expect(await screen.findByText(/检查依赖属性组/)).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "激活并更新任务" }));
    fireEvent.click(screen.getByRole("button", { name: "确认" }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining(`/api/sites/${SITE_KEY}/rule/activate`),
        expect.objectContaining({ method: "POST" }),
      );
    });
    await waitFor(() => {
      const patch = fetchMock.mock.calls.find(
        ([url, init]) =>
          String(url).includes(`/api/workbench/tasks/${TASK_NODE}`) &&
          init?.method === "PATCH",
      );
      expect(patch).toBeTruthy();
      expect(JSON.parse(String(patch?.[1]?.body))).toMatchObject({
        rule_version: "2026.11.29-1",
      });
    });
    expect(await screen.findByText(/规则 2026.11.29-1 已激活/)).toBeInTheDocument();
    expect(onChanged).toHaveBeenCalled();
  });

  it("only updates the task definition when the active rule is newer", async () => {
    const { fetchMock } = renderDrawer(
      siteRule({
        active: {
          rule_version: "2026.11.29-1",
          sha256: "b".repeat(64),
          path: "example-2026.11.29-1.yaml",
          activated_at: "2026-11-29T02:00:00Z",
        },
        candidates: [],
      }),
      build(),
      messages(),
    );

    expect(await screen.findByText("任务版本落后")).toBeInTheDocument();
    expect((await screen.findAllByText("2026.11.29-1")).length).toBeGreaterThan(0);

    fireEvent.click(screen.getByRole("button", { name: "更新任务到 2026.11.29-1" }));
    fireEvent.click(screen.getByRole("button", { name: "确认" }));

    await waitFor(() => {
      const patch = fetchMock.mock.calls.find(
        ([url, init]) =>
          String(url).includes(`/api/workbench/tasks/${TASK_NODE}`) &&
          init?.method === "PATCH",
      );
      expect(patch).toBeTruthy();
    });
    expect(
      fetchMock.mock.calls.some(([url]) => String(url).includes("/rule/activate")),
    ).toBe(false);
  });

  it("lists all rule versions and updates the task to a historical version", async () => {
    const { fetchMock } = renderDrawer(siteRule(), build());

    expect(
      await screen.findByRole("heading", { name: "规则版本" }),
    ).toBeInTheDocument();
    expect(await screen.findByText("2026.11.27-1")).toBeInTheDocument();
    expect(screen.getByText("已被替换")).toBeInTheDocument();
    expect(screen.getByText("当前任务")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: "使用此版本" }));
    expect(screen.getByText("更新任务版本？")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "确认" }));

    await waitFor(() => {
      const patch = fetchMock.mock.calls.find(
        ([url, init]) =>
          String(url).includes(`/api/workbench/tasks/${TASK_NODE}`) &&
          init?.method === "PATCH",
      );
      expect(patch).toBeTruthy();
      expect(JSON.parse(String(patch?.[1]?.body))).toMatchObject({
        rule_version: "2026.11.27-1",
      });
    });
    expect(await screen.findByText(/任务已更新到 2026.11.27-1/)).toBeInTheDocument();
  });

  it("starts a single-product sample and compares the same URL", async () => {
    const oldRunNode = {
      ...node("2026.11.29-1"),
      current_run: {
        task_id: "web-old",
        state: "FINISHED",
        outcome: "COMPLETED",
        stop_reason: "NATURAL_END",
        counts: {},
        started_at: "2026-11-28T03:00:00Z",
        updated_at: "2026-11-28T03:01:00Z",
      },
    };
    const { fetchMock } = renderDrawer(
      siteRule({
        active: {
          rule_version: "2026.11.29-1",
          sha256: "b".repeat(64),
          path: "example-2026.11.29-1.yaml",
          activated_at: "2026-11-29T02:00:00Z",
        },
        candidates: [],
      }),
      build(),
      messages(),
      vi.fn(),
      oldRunNode,
    );

    await screen.findByLabelText("样本商品 URL");
    await waitFor(() =>
      expect((screen.getByLabelText("样本商品 URL") as HTMLInputElement).value).toBe(
        "https://example.com/p1.html",
      ),
    );
    fireEvent.click(screen.getByRole("button", { name: "跑 1 件样本" }));

    await waitFor(() => {
      const start = fetchMock.mock.calls.find(
        ([url, init]) =>
          String(url).includes(`/api/workbench/tasks/${TASK_NODE}/start`) &&
          init?.method === "POST",
      );
      expect(start).toBeTruthy();
      expect(JSON.parse(String(start?.[1]?.body))).toMatchObject({
        sample_url: "https://example.com/p1.html",
      });
    });

    expect(await screen.findByText("Top#Select First:")).toBeInTheDocument();
    expect(await screen.findByText("Top#New")).toBeInTheDocument();
  });

  it("restores a completed sample run after reopening the drawer", async () => {
    const restoredNode = {
      ...node("2026.11.29-1"),
      current_run: {
        task_id: "web-sample",
        state: "FINISHED",
        outcome: "PARTIAL",
        stop_reason: "BUDGET_EXHAUSTED",
        counts: { valid_products: 1, failed_products: 0 },
        started_at: "2026-11-29T03:00:00Z",
        updated_at: "2026-11-29T03:01:00Z",
        sample_url: "https://example.com/p1.html",
        sample_baseline_task_id: "web-old",
      },
    };
    renderDrawer(
      siteRule({
        active: {
          rule_version: "2026.11.29-1",
          sha256: "b".repeat(64),
          path: "example-2026.11.29-1.yaml",
          activated_at: "2026-11-29T02:00:00Z",
        },
        candidates: [],
      }),
      build(),
      messages(),
      vi.fn(),
      restoredNode,
    );

    expect(await screen.findByText("Top#Select First:")).toBeInTheDocument();
    expect(await screen.findByText("Top#New")).toBeInTheDocument();
    expect(screen.getByLabelText("样本商品 URL")).toHaveValue(
      "https://example.com/p1.html",
    );
  });

  it("explains when reasoning was not captured", async () => {
    renderDrawer(
      siteRule({ candidates: [] }),
      build({ reasoning_capture_enabled: false, reasoning_retained: false }),
      messages({ timeline: [], messages: [] }),
    );

    expect(await screen.findByText(/未开启模型思考记录/)).toBeInTheDocument();
  });
});
