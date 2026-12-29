import { describe, expect, it } from "vitest";
import type { WorkbenchNode } from "../../lib/api";
import { workbenchTreeActions, workbenchTreeSummary } from "./workbenchTreeStatus";

const date = "2026-11-27T10:00:00Z";

function node(overrides: Partial<WorkbenchNode> = {}): WorkbenchNode {
  return {
    node_id: "n-1",
    node_type: "task",
    parent_id: null,
    name: "fixture.example",
    sort_order: 0,
    created_at: date,
    updated_at: date,
    definition: {
      input_url: "https://fixture.example/",
      domain: "fixture.example",
      site_key: "fixture.example",
      country: "FR",
      language: "fr",
      market: "FR",
      category: "textile",
      task_type: "product",
      collection_mode: "formal",
      rule_id: "fixture",
      rule_version: "2026.12.05-5",
      limits: {},
      proxy: null,
      note: null,
    },
    current_run: null,
    ...overrides,
  };
}

describe("workbenchTreeSummary", () => {
  it("labels a task without a rule as onboarding", () => {
    const summary = workbenchTreeSummary(
      node({ definition: { ...node().definition!, rule_version: "" } }),
    );
    expect(summary.status.label).toBe("待接入");
    expect(summary.detail).toBe("还没有可用规则");
    expect(summary.volume).toBeNull();
    expect(summary.needsAttention).toBe(true);
  });

  it("shows a failed build before run status when there is no rule", () => {
    const summary = workbenchTreeSummary(
      node({
        definition: { ...node().definition!, rule_version: "" },
        build: { build_id: "b-1", state: "FINISHED", outcome: "failed" },
      }),
    );
    expect(summary.status.label).toBe("构建失败");
    expect(summary.detail).toBe("构建失败，可重试");
  });

  it("shows a running build as a spinner status", () => {
    const summary = workbenchTreeSummary(
      node({
        definition: { ...node().definition!, rule_version: "" },
        build: { build_id: "b-2", state: "RUNNING", outcome: null },
      }),
    );
    expect(summary.status.label).toBe("构建中");
    expect(summary.detail).toBe("正在生成接入规则");
  });

  it("derives percentage and processed volume from the current run", () => {
    const summary = workbenchTreeSummary(
      node({
        current_run: {
          task_id: "web-1",
          state: "RUNNING",
          outcome: null,
          stop_reason: null,
          counts: {
            processed_products: 320,
            product_candidates: 800,
            valid_products: 300,
            failed_products: 3,
          },
          started_at: date,
          updated_at: date,
        },
      }),
    );
    expect(summary.status.label).toBe("运行中");
    expect(summary.percent).toBe(40);
    expect(summary.sub).toBe("40%");
    expect(summary.volume).toBe(320);
    expect(summary.detail).toBe("320 / 800");
    expect(summary.showProgress).toBe(true);
  });

  it("prefers the resumable state and keeps the stop reason as a flag", () => {
    const summary = workbenchTreeSummary(
      node({
        current_run: {
          task_id: "web-2",
          state: "FINISHED",
          outcome: "PARTIAL",
          stop_reason: "BUDGET_EXHAUSTED",
          can_continue: true,
          counts: {
            processed_products: 980,
            product_candidates: 3200,
            valid_products: 960,
            failed_products: 12,
          },
          started_at: date,
          updated_at: date,
        },
      }),
    );
    expect(summary.status.label).toBe("可续采");
    expect(summary.volume).toBe(980);
    expect(summary.flags.map((flag) => flag.label)).toContain("预算耗尽");
  });

  it("uses valid products for a completed run and flags stale data", () => {
    const summary = workbenchTreeSummary(
      node({
        data_count: 1201,
        data_validity: "STALE_RULE",
        needs_update: true,
        current_run: {
          task_id: "web-3",
          state: "FINISHED",
          outcome: "COMPLETED",
          stop_reason: null,
          counts: {
            processed_products: 1201,
            valid_products: 1201,
            failed_products: 4,
          },
          started_at: date,
          updated_at: date,
        },
      }),
    );
    expect(summary.status.label).toBe("完成");
    expect(summary.volume).toBe(1201);
    expect(summary.sub).toBe("1,201 件");
    expect(summary.detail).toBe("数据 1,201 · 失败 4");
    expect(summary.flags.map((flag) => flag.label)).toEqual(["旧规则数据", "规则更新"]);
  });

  it("shows the stop detail code for a failed run", () => {
    const summary = workbenchTreeSummary(
      node({
        current_run: {
          task_id: "web-4",
          state: "FINISHED",
          outcome: "FAILED",
          stop_reason: "ACCESS_DENIED",
          stop_detail_code: "http_403",
          counts: { failed_products: 12 },
          started_at: date,
          updated_at: date,
        },
      }),
    );
    expect(summary.status.label).toBe("失败");
    expect(summary.detail).toBe("访问被拒绝（403）");
    expect(summary.volume).toBe(12);
  });

  it("falls back to sample-only and not-started states", () => {
    const sample = workbenchTreeSummary(
      node({
        latest_sample_run: {
          task_id: "web-sample",
          state: "FINISHED",
          outcome: "COMPLETED",
          stop_reason: null,
          counts: {},
          started_at: date,
          updated_at: date,
        },
      }),
    );
    expect(sample.status.label).toBe("仅有样本");
    expect(sample.detail).toBe("只有样本记录");
    expect(sample.volume).toBeNull();

    const idle = workbenchTreeSummary(node());
    expect(idle.status.label).toBe("未开始");
    expect(idle.detail).toBe("规则 v2026.12.05-5");
    expect(idle.volume).toBeNull();
  });

  it("uses record counts and manual wording for manual rules", () => {
    const manual = node({
      rule_kind: "manual",
      data_count: 7,
      current_run: {
        task_id: "web-manual",
        state: "FINISHED",
        outcome: "COMPLETED",
        stop_reason: "NATURAL_END",
        counts: { records: 7, pages: 1 },
        started_at: date,
        updated_at: date,
      },
    });
    const summary = workbenchTreeSummary(manual);
    expect(summary.detail).toBe("记录 7");
    expect(summary.volume).toBe(7);
    expect(summary.volumeTitle).toBe("任务当前记录");
    expect(summary.sub).toBe("7 条");

    const idle = workbenchTreeSummary(
      node({
        rule_kind: "manual",
        definition: { ...node().definition!, rule_version: "2026.12.29-1" },
      }),
    );
    expect(idle.detail).toBe("通用采集 · 规则 v2026.12.29-1");
  });

  it("keeps a repair build secondary when a run is active", () => {
    const target = node({
      active_rule_version: "2026.12.05-5",
      build: {
        build_id: "b-3",
        state: "FINISHED",
        outcome: "failed",
        rule_version: "2026.12.05-5",
      },
      current_run: {
        task_id: "web-5",
        state: "PAUSED",
        outcome: null,
        stop_reason: null,
        counts: { processed_products: 40, product_candidates: 100 },
        started_at: date,
        updated_at: date,
      },
    });
    const summary = workbenchTreeSummary(target);
    expect(summary.status.label).toBe("已暂停");
    expect(summary.flags.map((flag) => flag.label)).toContain("构建失败");
    expect(workbenchTreeActions(target).buildFailed).toBe(true);
    // A paused run still owns the task slot, so a new run cannot start yet.
    expect(workbenchTreeActions(target).canStart).toBe(false);
  });
});

describe("workbenchTreeActions", () => {
  it("blocks start while a build or run is active", () => {
    const building = node({
      definition: { ...node().definition!, rule_version: "" },
      build: { build_id: "b-4", state: "QUEUED", outcome: null },
    });
    expect(workbenchTreeActions(building).canStart).toBe(false);

    const running = node({
      current_run: {
        task_id: "web-6",
        state: "RUNNING",
        outcome: null,
        stop_reason: null,
        counts: {},
        started_at: date,
        updated_at: date,
      },
    });
    expect(workbenchTreeActions(running).canStart).toBe(false);
  });

  it("offers start after a finished run", () => {
    const finished = node({
      current_run: {
        task_id: "web-7",
        state: "FINISHED",
        outcome: "COMPLETED",
        stop_reason: null,
        counts: {},
        started_at: date,
        updated_at: date,
      },
    });
    expect(workbenchTreeActions(finished).canStart).toBe(true);
  });
});
