import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type {
  BuildStatus,
  RuleValidation,
  WorkbenchNode,
  WorkbenchTaskRulesResponse,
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

function taskRules(
  overrides: Partial<WorkbenchTaskRulesResponse> = {},
): WorkbenchTaskRulesResponse {
  const versions = ruleVersions().items.map((item) => ({
    ...item,
    is_current: item.rule_version === "2026.11.28-1",
    validation_status: item.rule_version === "2026.11.29-1" ? "PASSED" : null,
    origin_task_id: TASK_NODE,
  }));
  return {
    node_id: TASK_NODE,
    rule_id: RULE_ID,
    current: {
      rule_id: RULE_ID,
      rule_version: "2026.11.28-1",
      sha256: "a".repeat(64),
      path: "example-2026.11.28-1.yaml",
      activated_at: "2026-11-28T07:57:56Z",
    },
    versions,
    version_total: versions.length,
    candidates: versions.filter((item) => item.rule_version === "2026.11.29-1"),
    activations: [],
    needs_update: true,
    result_stale: false,
    ...overrides,
  };
}

function ruleVersions(): {
  total: number;
  items: WorkbenchTaskRulesResponse["versions"];
} {
  const base = {
    rule_id: RULE_ID,
    sha256: "a".repeat(64),
    parent_version: null as string | null,
    source_feedback_id: null,
    path: "example.yaml",
    activated_by: null,
    reviewed_by: null,
    reviewed_at: null,
    notes: null,
    is_current: false,
    validation_status: null as string | null,
    origin_task_id: TASK_NODE,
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
        validation_status: "PASSED",
      },
      {
        ...base,
        rule_version: "2026.11.28-1",
        status: "active",
        source_build_id: "build-0",
        created_at: "2026-11-28T01:00:00Z",
        activated_at: "2026-11-28T02:00:00Z",
        is_current: true,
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

function json(body: unknown, status = 200): Promise<Response> {
  return Promise.resolve(
    new Response(JSON.stringify(body), {
      status,
      headers: { "Content-Type": "application/json" },
    }),
  );
}

function renderDrawer(
  rulesData: WorkbenchTaskRulesResponse,
  buildStatus: BuildStatus,
  onChanged = vi.fn(),
  drawerNode: WorkbenchNode = node(),
) {
  const fetchMock = vi.fn(async (url: string | URL, init?: RequestInit) => {
    const value = String(url);
    if (
      value.includes(`/api/workbench/tasks/${TASK_NODE}/rule/activate`) &&
      init?.method === "POST"
    ) {
      return json({
        activated: true,
        task: rulesData,
        activation: {
          activation_id: "tra-1",
          request_id: "req-1",
          node_id: TASK_NODE,
          rule_id: RULE_ID,
          action: "activate",
          from_version: rulesData.current?.rule_version ?? null,
          from_sha256: null,
          to_version: "2026.11.29-1",
          to_sha256: "b".repeat(64),
          reason: null,
          actor: "local-user",
          created_at: "2026-11-29T02:00:00Z",
        },
      });
    }
    if (
      value.includes(`/api/workbench/tasks/${TASK_NODE}/rule/restore-previous`) &&
      init?.method === "POST"
    ) {
      return json({
        restored: true,
        task: rulesData,
        activation: {
          activation_id: "tra-restore-1",
          request_id: "req-restore-1",
          node_id: TASK_NODE,
          rule_id: RULE_ID,
          action: "restore",
          from_version: rulesData.current?.rule_version ?? null,
          from_sha256: null,
          to_version: "2026.11.27-1",
          to_sha256: "c".repeat(64),
          reason: null,
          actor: "local-user",
          created_at: "2026-11-29T02:10:00Z",
        },
      });
    }
    if (value.includes(`/api/workbench/tasks/${TASK_NODE}/rules`)) {
      return json(rulesData);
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
  it("updates the task rule from a pending update", async () => {
    const { fetchMock, onChanged } = renderDrawer(taskRules(), build());

    expect(await screen.findByText("规则更新待确认")).toBeInTheDocument();
    expect((await screen.findAllByText("2026.11.29-1")).length).toBeGreaterThan(0);
    expect(screen.queryByText("Agent 活动摘要")).not.toBeInTheDocument();
    expect(screen.queryByText(/检查依赖属性组/)).not.toBeInTheDocument();

    fireEvent.click(screen.getAllByRole("button", { name: "更新任务规则" })[0]);
    fireEvent.click(screen.getByRole("button", { name: "确认更新" }));

    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        expect.stringContaining(`/api/workbench/tasks/${TASK_NODE}/rule/activate`),
        expect.objectContaining({ method: "POST" }),
      );
    });
    expect(await screen.findByText(/任务规则已更新；/)).toBeInTheDocument();
    expect(onChanged).toHaveBeenCalled();
  });

  it("restores the previous task rule", async () => {
    const rulesData = taskRules({
      previous: {
        rule_version: "2026.11.27-1",
        sha256: "c".repeat(64),
        source_build_id: null,
        activated_at: "2026-11-27T02:00:00Z",
      },
      can_restore: true,
    });
    const { fetchMock } = renderDrawer(rulesData, build());

    expect(await screen.findByText(/上一版规则/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "恢复上一版" }));
    expect(screen.getByText("恢复上一版任务规则？")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "确认恢复" }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(
        ([url, init]) =>
          String(url).includes(
            `/api/workbench/tasks/${TASK_NODE}/rule/restore-previous`,
          ) && init?.method === "POST",
      );
      expect(call).toBeTruthy();
      expect(JSON.parse(String(call?.[1]?.body))).toMatchObject({
        expected_current_version: "2026.11.28-1",
      });
    });
    expect(
      await screen.findByText(/已恢复上一版任务规则 2026.11.27-1/),
    ).toBeInTheDocument();
  });

  it("shows one current rule without a version list", async () => {
    renderDrawer(taskRules(), build());

    expect(
      await screen.findByRole("heading", { name: "规则更新" }),
    ).toBeInTheDocument();
    expect(await screen.findByText("规则更新待确认")).toBeInTheDocument();
    expect(screen.queryByRole("heading", { name: "规则版本" })).not.toBeInTheDocument();
    expect(
      screen.queryByRole("button", { name: "使用此版本" }),
    ).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /删除版本/ })).not.toBeInTheDocument();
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
      taskRules({
        current: {
          rule_id: RULE_ID,
          rule_version: "2026.11.29-1",
          sha256: "b".repeat(64),
          path: "example-2026.11.29-1.yaml",
          activated_at: "2026-11-29T02:00:00Z",
        },
        candidates: [],
        needs_update: false,
      }),
      build(),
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
      taskRules({
        current: {
          rule_id: RULE_ID,
          rule_version: "2026.11.29-1",
          sha256: "b".repeat(64),
          path: "example-2026.11.29-1.yaml",
          activated_at: "2026-11-29T02:00:00Z",
        },
        candidates: [],
        needs_update: false,
      }),
      build(),
      vi.fn(),
      restoredNode,
    );

    expect(await screen.findByText("Top#Select First:")).toBeInTheDocument();
    expect(await screen.findByText("Top#New")).toBeInTheDocument();
    expect(screen.getByLabelText("样本商品 URL")).toHaveValue(
      "https://example.com/p1.html",
    );
  });
});
