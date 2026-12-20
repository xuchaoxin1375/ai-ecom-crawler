import { describe, expect, it } from "vitest";
import type {
  WorkbenchRecentPage,
  WorkbenchStatePayload,
  WorkbenchTaskDetail,
  WorkbenchTreePayload,
} from "../../lib/api";
import {
  applyWorkbenchControlToRecent,
  applyWorkbenchControlToTree,
  controlAcknowledgementMessage,
  controlHintForEntry,
  mergeWorkbenchProgress,
  mergeWorkbenchRecent,
  mergeWorkbenchTaskDetail,
  mergeWorkbenchTree,
  type WorkbenchControlEntry,
} from "./workbenchLive";

const date = "2026-12-05T10:00:00Z";

function tree(): WorkbenchTreePayload {
  return {
    nodes: [
      {
        node_id: "g-1",
        node_type: "group",
        parent_id: null,
        name: "Group",
        sort_order: 0,
        created_at: date,
        updated_at: date,
        task_count: 1,
        running_count: 1,
      },
      {
        node_id: "n-1",
        node_type: "task",
        parent_id: "g-1",
        name: "fixture.example",
        sort_order: 0,
        created_at: date,
        updated_at: date,
        current_run: {
          task_id: "web-1",
          state: "RUNNING",
          outcome: null,
          stop_reason: null,
          counts: { valid_products: 1 },
          started_at: date,
          updated_at: date,
        },
        build: null,
      },
    ],
  };
}

function state(nodeId = "n-1"): WorkbenchStatePayload {
  return {
    revision: `${date}:1`,
    nodes: [
      {
        node_id: nodeId,
        parent_id: "g-1",
        current_run: {
          task_id: "web-1",
          state: "FINISHED",
          outcome: "COMPLETED",
          updated_at: date,
        },
        latest_sample_run: null,
        build: {
          build_id: "build-1",
          state: "VALIDATING",
          outcome: null,
          updated_at: date,
        },
      },
    ],
  };
}

function recent(): WorkbenchRecentPage {
  return {
    total: 1,
    items: [
      {
        task_id: "web-1",
        node_id: "n-1",
        path: "Group / fixture.example",
        definition_name: "fixture.example",
        definition: null,
        dismissed: false,
        can_dismiss: true,
        task_type: "product",
        plan_id: "fixture-local",
        plan_version: "2026.12.05-1",
        site_key: "fixture.example",
        domain_key: "fixture.example",
        market: "GB",
        state: "RUNNING",
        outcome: null,
        stop_reason: null,
        counts: {},
        coverage: { status: "UNKNOWN" },
        quality_exceptions: [],
        content_audit: {},
        rule: null,
        feedback: null,
        archived_at: null,
        created_at: date,
        updated_at: date,
        started_at: date,
        finished_at: null,
      },
    ],
    counts: { recent: 1, running: 1, queued: 0, removed: 0 },
  };
}

function detail(): WorkbenchTaskDetail {
  const run = {
    task_id: "web-1",
    run_kind: "production" as const,
    state: "RUNNING",
    outcome: null,
    stop_reason: null,
    stop_detail: null,
    counts: {},
    rule_id: "fixture-local",
    rule_version: "2026.12.05-1",
    collection_mode: "formal",
    result_validity: null,
    result_validity_reason: null,
    started_at: date,
    finished_at: null,
    created_at: date,
    updated_at: date,
    can_continue: false,
    is_delivery: false,
    sample_url: null,
    sample_baseline_task_id: null,
    feedback_id: null,
  };
  return {
    node: {
      node_id: "n-1",
      name: "fixture.example",
      parent_id: "g-1",
      path: "Group / fixture.example",
      created_at: date,
      updated_at: date,
    },
    definition: {
      input_url: "https://fixture.example/",
      domain: "fixture.example",
      site_key: "fixture.example",
      country: "GB",
      language: "en-GB",
      market: "GB",
      category: "toy",
      task_type: "product",
      collection_mode: "formal",
      rule_id: "fixture-local",
      rule_version: "2026.12.05-1",
      limits: {},
      proxy: null,
      note: null,
    },
    build: {
      build_id: "build-1",
      state: "RUNNING",
      outcome: null,
      rule_id: "fixture-local",
      rule_version: "2026.12.05-1",
    },
    rule: {
      rule_id: "fixture-local",
      active_version: "2026.12.05-1",
      task_version: "2026.12.05-1",
      task_status: "active",
      candidate_count: 0,
      needs_update: false,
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
    runs: [run],
    run_total: 1,
    production_run_total: 1,
    sample_run_total: 0,
    current_run: run,
    latest_production_run: run,
    latest_sample_run: null,
  };
}

describe("workbenchLive", () => {
  it("uses newer progress only for the same run and phase", () => {
    const base = { ...tree(), progress_sampled_at_ms: 12 };
    const progress = {
      task_id: "web-1",
      state: "RUNNING",
      updated_at: date,
      counts: { valid_products: 4 },
    };
    expect(
      mergeWorkbenchProgress(base, [{ sampled_at_ms: 11, items: [progress] }]),
    ).toBe(base);
    expect(
      mergeWorkbenchProgress(base, [
        { sampled_at_ms: 13, items: [{ ...progress, state: "PAUSING" }] },
      ]),
    ).toBe(base);
    expect(
      mergeWorkbenchProgress(base, [
        { sampled_at_ms: 13, items: [{ ...progress, task_id: "web-old" }] },
      ]),
    ).toBe(base);
    const next = mergeWorkbenchProgress(base, [
      { sampled_at_ms: 13, items: [progress] },
    ]);
    expect(next.nodes[1].current_run?.counts.valid_products).toBe(4);
    expect(next.nodes[0]).toBe(base.nodes[0]);
  });
  it("merges tree status and refreshes metadata for both a changed run and a new build", () => {
    const merged = mergeWorkbenchTree(tree(), state());

    const task = merged.tree.nodes.find((node) => node.node_id === "n-1");
    const group = merged.tree.nodes.find((node) => node.node_id === "g-1");
    expect(task?.current_run?.state).toBe("FINISHED");
    expect(task?.build?.state).toBe("VALIDATING");
    expect(group?.running_count).toBe(0);
    expect(merged.buildKey).toContain("build-1");
    expect(merged.runKey).toContain("web-1");
  });

  it("reports a new run id without replacing the old run", () => {
    const next = state();
    next.nodes[0].current_run = {
      task_id: "web-2",
      state: "QUEUED",
      outcome: null,
      updated_at: date,
    };
    const merged = mergeWorkbenchTree(tree(), next);

    const task = merged.tree.nodes.find((node) => node.node_id === "n-1");
    expect(task?.current_run?.task_id).toBe("web-1");
    expect(merged.runKey).toContain("web-2");
  });

  it("updates recent run status by task id", () => {
    const merged = mergeWorkbenchRecent(recent(), state());
    expect(merged.page.items[0].state).toBe("FINISHED");
    expect(merged.page.items[0].outcome).toBe("COMPLETED");
  });

  it("updates task detail runs and build without losing list fields", () => {
    const merged = mergeWorkbenchTaskDetail(detail(), state().nodes[0]);

    expect(merged.detail.current_run?.state).toBe("FINISHED");
    expect(merged.detail.latest_production_run?.state).toBe("FINISHED");
    expect(merged.detail.build?.state).toBe("VALIDATING");
    expect(merged.detail.build?.rule_version).toBe("2026.12.05-1");
    expect(merged.runKey).toContain("web-1");
    expect(merged.buildKey).toContain("build-1");
  });

  it("reports a new detail run or build id", () => {
    const next = state().nodes[0];
    next.current_run = {
      task_id: "web-2",
      state: "QUEUED",
      outcome: null,
      updated_at: date,
    };
    next.build = {
      build_id: "build-2",
      state: "QUEUED",
      outcome: null,
      updated_at: date,
    };
    const merged = mergeWorkbenchTaskDetail(detail(), next);

    expect(merged.runKey).toContain("web-2");
    expect(merged.buildKey).toContain("build-2");
  });

  it("leaves a newer full response intact while a previous snapshot is cached", () => {
    const current = detail();
    const later = "2026-12-05T10:00:02Z";
    current.current_run!.updated_at = later;
    current.build!.updated_at = later;

    const merged = mergeWorkbenchTaskDetail(current, state().nodes[0]);

    expect(merged.detail).toBe(current);
    expect(merged.runKey).toBe("");
    expect(merged.buildKey).toBe("");
  });

  it("stops requesting associated data after the full response catches up", () => {
    const live = state().nodes[0];
    const current = detail();
    const next = mergeWorkbenchTaskDetail(current, live).detail;

    expect(mergeWorkbenchTaskDetail(next, live)).toEqual({
      detail: next,
      runKey: "",
      buildKey: "",
    });
  });
});

function controlEntry(
  taskId: string,
  overrides: Partial<WorkbenchControlEntry> = {},
): WorkbenchControlEntry {
  return {
    taskId,
    action: "pause",
    opSeq: 1,
    phase: "accepted",
    receiptState: "PAUSING",
    notice: null,
    stateSeq: 1,
    noticeSeq: 0,
    stateBaselineUpdatedAt: 0,
    ...overrides,
  };
}

describe("workbench control overlay", () => {
  it("applies receipt states to tree and recent rows without mutating input", () => {
    const baseTree = tree();
    const baseRecent = recent();
    const entries = { "web-1": controlEntry("web-1") };

    const nextTree = applyWorkbenchControlToTree(baseTree, entries);
    const nextRecent = applyWorkbenchControlToRecent(baseRecent, entries);

    expect(nextTree).not.toBe(baseTree);
    expect(nextTree.nodes[1].current_run?.state).toBe("PAUSING");
    expect(nextTree.nodes[0].running_count).toBe(0);
    expect(baseTree.nodes[1].current_run?.state).toBe("RUNNING");
    expect(nextRecent.items[0].state).toBe("PAUSING");
    expect(baseRecent.items[0].state).toBe("RUNNING");
  });

  it("reapplies overlaid state on top of fresh server data", () => {
    const baseRecent = recent();
    const entries = { "web-1": controlEntry("web-1") };
    const refreshed = {
      ...baseRecent,
      items: [{ ...baseRecent.items[0], state: "RUNNING" }],
    };
    expect(applyWorkbenchControlToRecent(refreshed, entries).items[0].state).toBe(
      "PAUSING",
    );
  });

  it("leaves unrelated runs and rejects no-op entries unchanged", () => {
    const other = controlEntry("web-old", { receiptState: "PAUSED" });
    const base = recent();
    const baseTree = tree();
    expect(applyWorkbenchControlToRecent(base, { "web-old": other })).toBe(base);
    expect(applyWorkbenchControlToTree(baseTree, {})).toBe(baseTree);
  });

  it("uses truthful acknowledgement and hint copy", () => {
    expect(controlAcknowledgementMessage("pause", "PAUSING")).toContain("暂停中");
    expect(controlAcknowledgementMessage("pause", "PAUSING")).not.toContain("已暂停");
    expect(controlAcknowledgementMessage("pause", "PAUSED")).toContain("已暂停");
    expect(controlAcknowledgementMessage("resume", "QUEUED")).toContain(
      "已排队，等待执行",
    );
    expect(controlAcknowledgementMessage("resume", "QUEUED")).not.toContain("运行中");
    expect(controlAcknowledgementMessage("resume", "RUNNING")).toContain("运行中");
    expect(controlAcknowledgementMessage("cancel", "CANCELLING")).toContain("取消中");
    expect(controlAcknowledgementMessage("cancel", "CANCELLED")).toContain("已取消");
    expect(
      controlHintForEntry(
        controlEntry("web-1", {
          action: "resume",
          receiptState: "QUEUED",
        }),
      ),
    ).toBe("已排队，等待执行");
    expect(
      controlHintForEntry(
        controlEntry("web-1", { phase: "submitting", receiptState: null }),
      ),
    ).toContain("正在提交暂停");
  });
});
