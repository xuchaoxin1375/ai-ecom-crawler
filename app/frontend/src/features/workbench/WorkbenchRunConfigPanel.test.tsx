import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import axe from "axe-core";
import { afterEach, describe, expect, it, vi } from "vitest";
import { WorkbenchRunConfigPanel } from "./WorkbenchRunConfigPanel";
import type { WorkbenchRunConfig, WorkbenchRunConfigResult } from "../../lib/api";

function renderWithQuery(ui: React.ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  });
  return render(<QueryClientProvider client={client}>{ui}</QueryClientProvider>);
}

const config: WorkbenchRunConfig = {
  task_id: "web-1",
  task_type: "product",
  collection_mode: "formal",
  state: "FINISHED",
  outcome: "PARTIAL",
  stop_reason: "BUDGET_EXHAUSTED",
  stop_detail: "task time budget exhausted (3600s of 3600s)",
  counts: {
    processed_products: 632,
    product_candidates: 5003,
    pending_products: 4364,
    valid_products: 632,
    failed_products: 7,
  },
  limits: {
    max_urls: null,
    max_products: 10000,
    max_seconds: 3600,
    max_attempts: 2,
    max_navigation: 100,
    max_sitemaps: null,
    concurrency: 1,
    per_domain_rps: null,
    delay_ms: 0,
  },
  proxy: null,
  definition: {
    node_id: "n-1",
    name: "fixture.example",
    collection_mode: "formal",
    limits: {},
  },
  rule_limits: { max_navigation: 100, max_sitemaps: 4 },
  site_rate_policy: { concurrency: 4, per_domain_rps: 4 },
  rate_defaults: { concurrency: 3, per_domain_rps: 2.5, delay_ms: 250 },
  can_continue: true,
  continue_hint: "剩余 4364 个待采商品；续采会保留已采 632 条结果。",
  reset_discovery: false,
  pending_products: 4364,
  pending_navigation: 0,
  discovery_truncated: false,
};

const savedResult: WorkbenchRunConfigResult = {
  task: {} as WorkbenchRunConfigResult["task"],
  applied: {
    run: true,
    definition: true,
    continued: true,
    resume_required: false,
  },
  warnings: ["续采已排入队列，保留此前已采结果。"],
};

afterEach(() => vi.unstubAllGlobals());

describe("WorkbenchRunConfigPanel", () => {
  it("submits changed limits and continues the run", async () => {
    let patched: Record<string, unknown> | null = null;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (String(url).includes("/api/workbench/runs/web-1/config")) {
          if (init?.method === "PATCH") {
            patched = JSON.parse(String(init.body)) as Record<string, unknown>;
            return Response.json(savedResult);
          }
          return Response.json(config);
        }
        return Response.json({});
      }),
    );
    const onSaved = vi.fn();
    renderWithQuery(
      <WorkbenchRunConfigPanel taskId="web-1" readOnly={false} onSaved={onSaved} />,
    );

    expect(await screen.findByText(/剩余 4364 个待采商品/)).toBeInTheDocument();
    const budgetToggle = screen.getByRole("checkbox", {
      name: "启用有限预算",
    });
    expect(budgetToggle).not.toBeChecked();
    fireEvent.click(budgetToggle);
    fireEvent.change(screen.getByLabelText("最大时长（秒）"), {
      target: { value: "14400" },
    });
    fireEvent.change(screen.getByLabelText("最大导航数"), {
      target: { value: "50" },
    });
    expect(screen.queryByLabelText("最大 sitemap 数")).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "保存并继续采集" }));

    await waitFor(() => expect(onSaved).toHaveBeenCalledOnce());
    expect(patched).toMatchObject({
      action: "continue",
      sync_definition: true,
      reset_discovery: false,
      limits: { max_seconds: 14400, max_navigation: 50 },
    });
    expect(
      await screen.findByText(/续采已排入队列，保留此前已采结果/),
    ).toBeInTheDocument();
  });

  it("resets speed controls to the server-resolved defaults", async () => {
    let patched: Record<string, unknown> | null = null;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (String(url).includes("/api/workbench/runs/web-1/config")) {
          if (init?.method === "PATCH") {
            patched = JSON.parse(String(init.body)) as Record<string, unknown>;
            return Response.json(savedResult);
          }
          return Response.json(config);
        }
        return Response.json({});
      }),
    );
    const onSaved = vi.fn();
    renderWithQuery(
      <WorkbenchRunConfigPanel taskId="web-1" readOnly={false} onSaved={onSaved} />,
    );

    expect(await screen.findByLabelText("并发")).toHaveValue(1);
    fireEvent.click(screen.getByRole("button", { name: "恢复默认" }));
    expect(screen.getByLabelText("并发")).toHaveValue(3);
    expect(screen.getByLabelText("每域 RPS")).toHaveValue(2.5);
    expect(screen.getByLabelText("请求间隔（毫秒）")).toHaveValue(250);
    fireEvent.click(screen.getByRole("button", { name: "保存并继续采集" }));

    await waitFor(() => expect(onSaved).toHaveBeenCalledOnce());
    expect(patched).toMatchObject({
      rate: { concurrency: 3, per_domain_rps: 2.5, delay_ms: 250 },
    });
  });

  it("defaults formal runs to unlimited and clears existing budgets", async () => {
    let patched: Record<string, unknown> | null = null;
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (String(url).includes("/api/workbench/runs/web-1/config")) {
          if (init?.method === "PATCH") {
            patched = JSON.parse(String(init.body)) as Record<string, unknown>;
            return Response.json(savedResult);
          }
          return Response.json(config);
        }
        return Response.json({});
      }),
    );
    const onSaved = vi.fn();
    renderWithQuery(
      <WorkbenchRunConfigPanel taskId="web-1" readOnly={false} onSaved={onSaved} />,
    );

    const budgetToggle = await screen.findByRole("checkbox", {
      name: "启用有限预算",
    });
    expect(budgetToggle).not.toBeChecked();
    fireEvent.click(screen.getByRole("button", { name: "保存并继续采集" }));
    await waitFor(() => expect(onSaved).toHaveBeenCalledOnce());
    expect(patched).toMatchObject({
      action: "continue",
      limits: { max_products: null, max_seconds: null },
    });
  });

  it("shows manual records, pages and match counters for a manual run", async () => {
    const manual: WorkbenchRunConfig = {
      ...config,
      task_id: "web-manual",
      task_type: "manual",
      state: "FINISHED",
      outcome: "COMPLETED",
      stop_reason: "NATURAL_END",
      stop_detail: null,
      counts: {
        records: 59,
        pages: 3,
        matched: 59,
        duplicates: 0,
        conflicts: 0,
        failed: 0,
        pending: 0,
        in_flight: 0,
      },
      can_continue: false,
      continue_hint: null,
      pending_products: 0,
      pending_navigation: 0,
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        if (String(url).includes("/api/workbench/runs/web-manual/config")) {
          return Response.json(manual);
        }
        return Response.json({});
      }),
    );
    renderWithQuery(
      <WorkbenchRunConfigPanel
        taskId="web-manual"
        readOnly={false}
        onSaved={vi.fn()}
      />,
    );

    expect(await screen.findByText(/通用记录/)).toHaveTextContent("59 条");
    expect(screen.getByText(/已扫描页/)).toHaveTextContent("3");
    expect(screen.getByText(/重复/)).toHaveTextContent("0 · 冲突 0");
    expect(screen.queryByText(/已处理/)).not.toBeInTheDocument();
    expect(screen.queryByText(/待采/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("checkbox", { name: "启用有限预算" }));
    expect(screen.getByLabelText("最大记录数")).toBeInTheDocument();
    expect(screen.queryByLabelText("最大商品数")).not.toBeInTheDocument();
  });

  it("disables saving in read-only mode", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => Response.json(config)),
    );
    renderWithQuery(
      <WorkbenchRunConfigPanel taskId="web-1" readOnly onSaved={vi.fn()} />,
    );

    expect(await screen.findByText("只读预览")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "保存并继续采集" })).toBeDisabled();
  });

  it("saves a finished non-continuable run to the definition", async () => {
    let patched: Record<string, unknown> | null = null;
    const finished: WorkbenchRunConfig = {
      ...config,
      state: "FINISHED",
      outcome: "COMPLETED",
      stop_reason: "NATURAL_END",
      stop_detail: null,
      can_continue: false,
      continue_hint: null,
      pending_products: 0,
      counts: {
        ...config.counts,
        pending_products: 0,
      },
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (String(url).includes("/api/workbench/runs/web-1/config")) {
          if (init?.method === "PATCH") {
            patched = JSON.parse(String(init.body)) as Record<string, unknown>;
            return Response.json({
              ...savedResult,
              applied: {
                run: false,
                definition: true,
                continued: false,
                resume_required: false,
              },
              warnings: ["历史运行限额不变；新参数只用于之后的运行。"],
            });
          }
          return Response.json(finished);
        }
        return Response.json({});
      }),
    );
    renderWithQuery(
      <WorkbenchRunConfigPanel taskId="web-1" readOnly={false} onSaved={vi.fn()} />,
    );

    fireEvent.click(await screen.findByRole("button", { name: "保存为下次运行" }));
    await waitFor(() => expect(patched).not.toBeNull());
    expect(patched).toMatchObject({ action: "save", sync_definition: true });
  });

  it("saves a proxy change for a running run", async () => {
    let patched: Record<string, unknown> | null = null;
    const running: WorkbenchRunConfig = {
      ...config,
      state: "RUNNING",
      outcome: null,
      stop_reason: null,
      can_continue: false,
      continue_hint: null,
      proxy: "http://127.0.0.1:17397",
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (String(url).includes("/api/workbench/runs/web-1/config")) {
          if (init?.method === "PATCH") {
            patched = JSON.parse(String(init.body)) as Record<string, unknown>;
            return Response.json({
              ...savedResult,
              applied: {
                run: true,
                definition: true,
                continued: false,
                resume_required: true,
              },
              warnings: ["代理会在暂停并继续后生效。"],
            });
          }
          return Response.json(running);
        }
        return Response.json({});
      }),
    );
    renderWithQuery(
      <WorkbenchRunConfigPanel taskId="web-1" readOnly={false} onSaved={vi.fn()} />,
    );

    const proxyInput = await screen.findByLabelText("代理（可选）");
    expect(proxyInput).toHaveValue("http://127.0.0.1:17397");
    fireEvent.change(proxyInput, {
      target: { value: "http://127.0.0.1:17406" },
    });
    fireEvent.click(screen.getByRole("button", { name: "保存并应用" }));

    await waitFor(() => expect(patched).not.toBeNull());
    expect(patched).toMatchObject({
      action: "save",
      sync_definition: true,
      proxy: "http://127.0.0.1:17406",
    });
    expect(await screen.findByText(/代理会在暂停并继续后生效/)).toBeVisible();
  });

  it("fills the proxy from a discovered entry", async () => {
    let patched: Record<string, unknown> | null = null;
    const paused: WorkbenchRunConfig = {
      ...config,
      state: "PAUSED",
      can_continue: false,
      continue_hint: null,
      proxy: null,
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (String(url).includes("/api/proxies/entries")) {
          return Response.json({
            entries: [
              {
                url: "http://127.0.0.1:17397",
                port: 17397,
                instance_id: "mh-1",
                instance_label: "mihomo/webshare",
                kind: "mixed",
                name: "默认 mixed",
                country: null,
                group: null,
                alive: null,
                total: null,
                protocol: "mixed",
              },
              {
                url: "http://127.0.0.1:17406",
                port: 17406,
                instance_id: "mh-1",
                instance_label: "mihomo/webshare",
                kind: "listener",
                name: "webshare-es",
                country: "ES",
                group: "WEBSHARE-ES",
                alive: 10,
                total: 16,
                protocol: "mixed",
              },
            ],
            errors: {},
            collected_at: "2026-12-09T00:00:00Z",
          });
        }
        if (String(url).includes("/api/workbench/runs/web-1/config")) {
          if (init?.method === "PATCH") {
            patched = JSON.parse(String(init.body)) as Record<string, unknown>;
            return Response.json(savedResult);
          }
          return Response.json(paused);
        }
        return Response.json({});
      }),
    );
    renderWithQuery(
      <WorkbenchRunConfigPanel taskId="web-1" readOnly={false} onSaved={vi.fn()} />,
    );

    const instanceSelect = await screen.findByLabelText("代理实例");
    expect(screen.getByLabelText("实例出口")).toBeDisabled();
    await waitFor(() =>
      expect(
        within(instanceSelect).getByRole("option", {
          name: /mihomo\/webshare（2）/,
        }),
      ).toBeInTheDocument(),
    );
    fireEvent.change(instanceSelect, { target: { value: "mh-1" } });
    const entrySelect = screen.getByLabelText("实例出口");
    await waitFor(() =>
      expect(
        within(entrySelect).getByRole("option", {
          name: /ES · 17406 · 10\/16 可用/,
        }),
      ).toBeInTheDocument(),
    );
    fireEvent.change(entrySelect, {
      target: { value: "http://127.0.0.1:17406" },
    });
    expect(screen.getByLabelText("代理（可选）")).toHaveValue("http://127.0.0.1:17406");
    fireEvent.click(screen.getByRole("button", { name: "保存并应用" }));

    await waitFor(() => expect(patched).not.toBeNull());
    expect(patched).toMatchObject({ proxy: "http://127.0.0.1:17406" });
  });

  it("clears the run proxy to direct", async () => {
    let patched: Record<string, unknown> | null = null;
    const paused: WorkbenchRunConfig = {
      ...config,
      state: "PAUSED",
      can_continue: false,
      continue_hint: null,
      proxy: "http://127.0.0.1:17397",
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string, init?: RequestInit) => {
        if (String(url).includes("/api/workbench/runs/web-1/config")) {
          if (init?.method === "PATCH") {
            patched = JSON.parse(String(init.body)) as Record<string, unknown>;
            return Response.json(savedResult);
          }
          return Response.json(paused);
        }
        return Response.json({});
      }),
    );
    renderWithQuery(
      <WorkbenchRunConfigPanel taskId="web-1" readOnly={false} onSaved={vi.fn()} />,
    );

    fireEvent.change(await screen.findByLabelText("代理（可选）"), {
      target: { value: " " },
    });
    fireEvent.click(screen.getByRole("button", { name: "保存并应用" }));

    await waitFor(() => expect(patched).not.toBeNull());
    expect(patched).toMatchObject({ proxy: null });
  });

  it("explains why a cross-mode run cannot continue", async () => {
    const crossMode: WorkbenchRunConfig = {
      ...config,
      collection_mode: "sample",
      state: "FINISHED",
      outcome: "PARTIAL",
      stop_reason: "BUDGET_EXHAUSTED",
      can_continue: false,
      cross_mode: true,
      continue_hint:
        "任务已切换为正式采集；当前运行仍是试采，不能跨模式续采；请新建正式运行。",
    };
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => Response.json(crossMode)),
    );
    renderWithQuery(
      <WorkbenchRunConfigPanel taskId="web-1" readOnly={false} onSaved={vi.fn()} />,
    );

    expect(await screen.findByText(/请新建正式运行/)).toBeVisible();
    expect(
      screen.queryByRole("button", { name: "保存并继续采集" }),
    ).not.toBeInTheDocument();
    expect(screen.getByText(/该运行按原采集模式执行/)).toBeVisible();
  });

  it("has no axe violations", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => Response.json(config)),
    );
    const { container } = renderWithQuery(
      <WorkbenchRunConfigPanel taskId="web-1" readOnly={false} onSaved={vi.fn()} />,
    );
    fireEvent.click(await screen.findByRole("checkbox", { name: "启用有限预算" }));
    await screen.findByLabelText("最大商品数");
    const results = await axe.run(container, {
      rules: { "color-contrast": { enabled: false } },
    });
    expect(results.violations).toEqual([]);
  });
});
