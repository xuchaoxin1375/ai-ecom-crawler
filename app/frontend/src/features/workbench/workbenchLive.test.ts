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
  applyWorkbenchProgressToRecent,
  applyWorkbenchProgressToTree,
  controlAcknowledgementMessage,
  controlHintForEntry,
  mergeWorkbenchProgress,
  mergeWorkbenchProgressBatches,
  mergeWorkbenchRecent,
  mergeWorkbenchTaskDetail,
  mergeWorkbenchTree,
  observeRecentProgress,
  observeTreeProgress,
  workbenchProgressTaskIds,
  type WorkbenchControlEntry,
  type WorkbenchProgressEntries,
} from "./workbenchLive";
import { progressForCounts } from "./workbenchPageModel";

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

function progressTree(
  counts: Record<string, number>,
  sampledAt = 100,
): WorkbenchTreePayload {
  const base = tree();
  base.progress_sampled_at_ms = sampledAt;
  const taskNode = base.nodes.find((node) => node.node_id === "n-1");
  if (taskNode?.current_run) taskNode.current_run.counts = { ...counts };
  return base;
}

function progressRecent(
  counts: Record<string, number>,
  overrides: Partial<WorkbenchRecentPage["items"][number]> = {},
): WorkbenchRecentPage {
  const base = recent();
  const item = base.items[0];
  item.counts = { ...counts };
  Object.assign(item, overrides);
  return base;
}

function progressPayload(
  sampledAt: number,
  items: Array<{
    taskId: string;
    state: string;
    updatedAt?: string;
    counts: Record<string, number>;
  }>,
) {
  return {
    sampled_at_ms: sampledAt,
    items: items.map((item) => ({
      task_id: item.taskId,
      state: item.state,
      updated_at: item.updatedAt ?? date,
      counts: { ...item.counts },
    })),
  };
}

describe("SPEC-159B shared progress", () => {
  it("B-1 applies one sampling to tree, recent and summary from manual 0/2 to 1/3", () => {
    const initial = {
      processed_products: 0,
      product_candidates: 2,
      discovered_urls: 2,
      valid_products: 0,
      failed_products: 0,
      excluded_products: 0,
    };
    const baseTree = progressTree(initial);
    const baseRecent = progressRecent(initial);
    const merged = mergeWorkbenchProgressBatches(
      {},
      [
        progressPayload(200, [
          {
            taskId: "web-1",
            state: "RUNNING",
            counts: {
              processed_products: 1,
              product_candidates: 3,
              discovered_urls: 3,
              valid_products: 1,
              failed_products: 0,
              excluded_products: 0,
            },
          },
        ]),
      ],
      2,
    );
    const treeResult = applyWorkbenchProgressToTree(baseTree, merged.entries, 1);
    const recentResult = applyWorkbenchProgressToRecent(baseRecent, merged.entries, 1);
    const treeRun = treeResult.value.nodes.find(
      (node) => node.node_id === "n-1",
    )?.current_run;
    const recentItem = recentResult.value.items[0];

    expect(treeRun?.counts).toMatchObject({
      processed_products: 1,
      product_candidates: 3,
      discovered_urls: 3,
      valid_products: 1,
      failed_products: 0,
      excluded_products: 0,
    });
    expect(recentItem.counts).toMatchObject({
      processed_products: 1,
      product_candidates: 3,
      valid_products: 1,
      failed_products: 0,
      excluded_products: 0,
    });
    expect(progressForCounts(treeRun?.counts)).toMatchObject({
      processed: 1,
      total: 3,
      percent: 33,
    });
    expect(progressForCounts(recentItem.counts)).toMatchObject({
      processed: 1,
      total: 3,
      percent: 33,
    });

    const appended = mergeWorkbenchProgressBatches(
      merged.entries,
      [
        progressPayload(300, [
          {
            taskId: "web-1",
            state: "RUNNING",
            counts: {
              processed_products: 1,
              product_candidates: 4,
              discovered_urls: 4,
              valid_products: 1,
              failed_products: 0,
              excluded_products: 0,
            },
          },
        ]),
      ],
      3,
    );
    const updatedRecent = applyWorkbenchProgressToRecent(
      recentResult.value,
      appended.entries,
      1,
    ).value.items[0];
    expect(progressForCounts(updatedRecent.counts)).toMatchObject({
      processed: 1,
      total: 4,
      percent: 25,
    });
    expect(progressForCounts(updatedRecent.counts).percent).toBeLessThan(33);
  });

  it("B-1 covers zero candidates, no denominator, failures and exclusions", () => {
    expect(progressForCounts({})).toEqual({
      processed: 0,
      total: 0,
      percent: 0,
      valid: 0,
      failed: 0,
      excluded: 0,
    });
    expect(
      progressForCounts({
        processed_products: 0,
        product_candidates: 0,
        discovered_urls: 0,
        valid_products: 0,
        failed_products: 0,
        excluded_products: 0,
      }),
    ).toEqual({
      processed: 0,
      total: 0,
      percent: 0,
      valid: 0,
      failed: 0,
      excluded: 0,
    });
    expect(
      progressForCounts({
        processed_products: 3,
        product_candidates: 4,
        valid_products: 1,
        failed_products: 1,
        excluded_products: 1,
      }),
    ).toEqual({
      processed: 3,
      total: 4,
      percent: 75,
      valid: 1,
      failed: 1,
      excluded: 1,
    });
    expect(
      progressForCounts({
        processed_products: 2,
        product_candidates: 0,
        discovered_urls: 8,
        valid_products: 1,
        failed_products: 1,
        excluded_products: 0,
      }),
    ).toMatchObject({ processed: 2, total: 8, percent: 25 });

    const baseTree = progressTree({
      processed_products: 0,
      product_candidates: 2,
      valid_products: 0,
      failed_products: 1,
      excluded_products: 1,
    });
    const merged = mergeWorkbenchProgressBatches(
      {},
      [
        progressPayload(200, [
          {
            taskId: "web-1",
            state: "RUNNING",
            counts: {
              processed_products: 1,
              product_candidates: 3,
              valid_products: 1,
              failed_products: 0,
            },
          },
        ]),
      ],
      2,
    );
    const updated = applyWorkbenchProgressToTree(
      baseTree,
      merged.entries,
      1,
    ).value.nodes.find((node) => node.node_id === "n-1")?.current_run;
    expect(updated?.counts).toMatchObject({
      processed_products: 1,
      product_candidates: 3,
      valid_products: 1,
      failed_products: 0,
      excluded_products: 1,
    });
  });

  it("B-2 selects deduped task IDs from visible tree, current recent list and selection", () => {
    const g1 = { ...tree().nodes[0], node_id: "g-1" };
    const g2 = { ...tree().nodes[0], node_id: "g-2", parent_id: "g-1", name: "Sub" };
    const t1 = {
      ...tree().nodes[1],
      node_id: "t-1",
      parent_id: "g-1",
      current_run: { ...tree().nodes[1].current_run!, task_id: "web-1" },
    };
    const t2 = {
      ...tree().nodes[1],
      node_id: "t-2",
      parent_id: "g-2",
      current_run: { ...tree().nodes[1].current_run!, task_id: "web-2" },
    };
    const t3 = {
      ...tree().nodes[1],
      node_id: "t-3",
      parent_id: "g-1",
      current_run: {
        ...tree().nodes[1].current_run!,
        task_id: "web-3",
        state: "PAUSED",
      },
    };
    const nodes = [g1, g2, t1, t2, t3];
    const baseInput = {
      nodes,
      treePanelHidden: false,
      collapsed: new Set(["g-2"]),
      visibleNodeIds: null,
      recentItems: [
        { task_id: "web-1", state: "RUNNING" },
        { task_id: "web-1", state: "RUNNING" },
        { task_id: "web-4", state: "RUNNING" },
      ],
      selectedTaskId: "web-5",
      selectedState: "RUNNING",
    };
    expect(workbenchProgressTaskIds(baseInput)).toEqual(["web-1", "web-4", "web-5"]);
    expect(
      workbenchProgressTaskIds({
        ...baseInput,
        visibleNodeIds: new Set(["g-1", "g-2", "t-2"]),
      }),
    ).toEqual(["web-1", "web-2", "web-4", "web-5"]);
    expect(
      workbenchProgressTaskIds({
        ...baseInput,
        treePanelHidden: true,
        recentItems: [{ task_id: "web-4", state: "RUNNING" }],
        selectedTaskId: "web-5",
      }),
    ).toEqual(["web-4", "web-5"]);
    expect(
      workbenchProgressTaskIds({
        ...baseInput,
        selectedTaskId: null,
        selectedState: null,
        recentItems: [],
      }),
    ).toEqual(["web-1"]);
    expect(
      workbenchProgressTaskIds({
        ...baseInput,
        treePanelHidden: true,
        recentItems: [],
        selectedTaskId: null,
        selectedState: null,
      }),
    ).toEqual([]);

    const many = Array.from({ length: 101 }, (_, index) => ({
      task_id: `bulk-${String(index).padStart(3, "0")}`,
      state: "RUNNING",
    }));
    const manyIds = workbenchProgressTaskIds({
      ...baseInput,
      treePanelHidden: true,
      recentItems: [...many, ...many],
      selectedTaskId: null,
      selectedState: null,
    });
    expect(manyIds).toHaveLength(101);
    expect(new Set(manyIds).size).toBe(101);
  });

  it("B-3 rejects older progress batches and older tree snapshots", () => {
    const newer = mergeWorkbenchProgressBatches(
      {},
      [
        progressPayload(200, [
          {
            taskId: "web-1",
            state: "RUNNING",
            counts: { processed_products: 1, product_candidates: 3 },
          },
        ]),
      ],
      5,
    );
    const olderBatch = mergeWorkbenchProgressBatches(
      newer.entries,
      [
        progressPayload(150, [
          {
            taskId: "web-1",
            state: "RUNNING",
            counts: { processed_products: 0, product_candidates: 2 },
          },
        ]),
      ],
      4,
    );
    expect(olderBatch.entries["web-1"].counts).toEqual({
      processed_products: 1,
      product_candidates: 3,
    });

    const staleTree = progressTree(
      { processed_products: 0, product_candidates: 2 },
      100,
    );
    const applied = applyWorkbenchProgressToTree(
      staleTree,
      newer.entries,
      1,
    ).value.nodes.find((node) => node.node_id === "n-1")?.current_run;
    expect(applied?.counts).toMatchObject({
      processed_products: 1,
      product_candidates: 3,
    });
    const delayedTree = applyWorkbenchProgressToTree(
      progressTree({ processed_products: 0, product_candidates: 2 }, 100),
      newer.entries,
      1,
    ).value.nodes.find((node) => node.node_id === "n-1")?.current_run;
    expect(delayedTree?.counts).toMatchObject({
      processed_products: 1,
      product_candidates: 3,
    });
    const newerTree = applyWorkbenchProgressToTree(
      progressTree({ processed_products: 2, product_candidates: 4 }, 300),
      newer.entries,
      6,
    ).value.nodes.find((node) => node.node_id === "n-1")?.current_run;
    expect(newerTree?.counts).toMatchObject({
      processed_products: 2,
      product_candidates: 4,
    });
  });

  it("B-3 converges for opposite response orders and delayed recent responses", () => {
    const entries: WorkbenchProgressEntries = {
      "web-1": {
        task_id: "web-1",
        state: "RUNNING",
        updated_at: date,
        counts: { processed_products: 1, product_candidates: 3 },
        source: "progress",
        sampled_at_ms: 200,
        request_seq: 5,
      },
    };
    const oldTree = applyWorkbenchProgressToTree(
      progressTree({ processed_products: 0, product_candidates: 2 }, 100),
      entries,
      1,
    ).value;
    const progressFirstTree = applyWorkbenchProgressToTree(oldTree, entries, 1).value;
    expect(progressFirstTree.nodes[1].current_run?.counts).toMatchObject({
      processed_products: 1,
      product_candidates: 3,
    });

    const oldRecent = progressRecent({
      processed_products: 0,
      product_candidates: 2,
    });
    const delayedOldRecent = applyWorkbenchProgressToRecent(
      oldRecent,
      entries,
      2,
    ).value;
    expect(delayedOldRecent.items[0].counts).toMatchObject({
      processed_products: 1,
      product_candidates: 3,
    });
    const newerRecent = progressRecent(
      { processed_products: 1, product_candidates: 4 },
      { updated_at: date },
    );
    const freshRecent = applyWorkbenchProgressToRecent(newerRecent, entries, 6).value;
    expect(freshRecent.items[0].counts).toMatchObject({
      processed_products: 1,
      product_candidates: 4,
    });

    const oldRecentEntry = observeRecentProgress({}, newerRecent, 6).entries;
    const staleProgressIgnored = mergeWorkbenchProgressBatches(
      oldRecentEntry,
      [
        progressPayload(200, [
          {
            taskId: "web-1",
            state: "RUNNING",
            counts: { processed_products: 1, product_candidates: 3 },
          },
        ]),
      ],
      5,
    );
    expect(staleProgressIgnored.entries["web-1"]).toMatchObject({
      source: "recent",
      request_seq: 6,
      counts: { processed_products: 1, product_candidates: 4 },
    });
  });

  it("B-3 handles same-second pause/resume, new runs and formal/sample interleaving", () => {
    const paused = mergeWorkbenchProgressBatches(
      {},
      [
        progressPayload(150, [
          {
            taskId: "web-1",
            state: "PAUSING",
            counts: { processed_products: 0, product_candidates: 2 },
          },
        ]),
      ],
      4,
    ).entries;
    const resumed = mergeWorkbenchProgressBatches(
      paused,
      [
        progressPayload(200, [
          {
            taskId: "web-1",
            state: "RUNNING",
            counts: { processed_products: 1, product_candidates: 3 },
          },
        ]),
      ],
      5,
    );
    expect(resumed.entries["web-1"].state).toBe("RUNNING");
    const oldPausedLater = mergeWorkbenchProgressBatches(
      resumed.entries,
      [
        progressPayload(150, [
          {
            taskId: "web-1",
            state: "PAUSING",
            counts: { processed_products: 0, product_candidates: 2 },
          },
        ]),
      ],
      4,
    );
    expect(oldPausedLater.entries["web-1"]).toMatchObject({
      state: "RUNNING",
      request_seq: 5,
      counts: { processed_products: 1, product_candidates: 3 },
    });
    const applied = applyWorkbenchProgressToTree(
      progressTree({ processed_products: 0, product_candidates: 2 }, 100),
      oldPausedLater.entries,
      1,
    ).value.nodes[1].current_run;
    expect(applied?.state).toBe("RUNNING");
    expect(applied?.counts).toMatchObject({
      processed_products: 1,
      product_candidates: 3,
    });

    const equalSample = mergeWorkbenchProgressBatches(
      resumed.entries,
      [
        progressPayload(200, [
          {
            taskId: "web-1",
            state: "RUNNING",
            counts: { processed_products: 2, product_candidates: 9 },
          },
        ]),
      ],
      6,
    );
    expect(equalSample.conflicts).toEqual(["web-1"]);
    expect(equalSample.entries["web-1"].counts).toMatchObject({
      processed_products: 1,
      product_candidates: 3,
    });

    const nextRunTree = progressTree(
      { processed_products: 0, product_candidates: 2 },
      100,
    );
    nextRunTree.nodes[1].current_run!.task_id = "web-new";
    const oldRunEntries: WorkbenchProgressEntries = {
      "web-old": {
        task_id: "web-old",
        state: "RUNNING",
        updated_at: date,
        counts: { processed_products: 9, product_candidates: 9 },
        source: "progress",
        sampled_at_ms: 300,
        request_seq: 7,
      },
    };
    const noCross = applyWorkbenchProgressToTree(nextRunTree, oldRunEntries, 1).value
      .nodes[1].current_run;
    expect(noCross?.task_id).toBe("web-new");
    expect(noCross?.counts).toMatchObject({
      processed_products: 0,
      product_candidates: 2,
    });

    const mixedTree = progressTree(
      { processed_products: 0, product_candidates: 2 },
      100,
    );
    mixedTree.nodes[1].latest_sample_run = {
      task_id: "web-sample",
      state: "RUNNING",
      outcome: null,
      stop_reason: null,
      counts: { processed_products: 0, product_candidates: 1 },
      started_at: date,
      updated_at: date,
    };
    const mixedEntries: WorkbenchProgressEntries = {
      "web-sample": {
        task_id: "web-sample",
        state: "RUNNING",
        updated_at: date,
        counts: { processed_products: 1, product_candidates: 1 },
        source: "progress",
        sampled_at_ms: 200,
        request_seq: 5,
      },
    };
    const mixed = applyWorkbenchProgressToTree(mixedTree, mixedEntries, 1).value
      .nodes[1];
    expect(mixed.current_run?.counts).toMatchObject({
      processed_products: 0,
      product_candidates: 2,
    });
    expect(mixed.latest_sample_run?.counts).toMatchObject({
      processed_products: 1,
      product_candidates: 1,
    });
  });

  it("B-3 propagates a newer tree snapshot across views and ignores an older tree snapshot", () => {
    const progress = mergeWorkbenchProgressBatches(
      {},
      [
        progressPayload(200, [
          {
            taskId: "web-1",
            state: "RUNNING",
            counts: { processed_products: 1, product_candidates: 3 },
          },
        ]),
      ],
      5,
    ).entries;
    const observed = observeTreeProgress(
      progress,
      progressTree({ processed_products: 2, product_candidates: 4 }, 300),
      7,
    );
    expect(observed.entries["web-1"]).toMatchObject({
      source: "tree",
      sampled_at_ms: 300,
      request_seq: 7,
      counts: { processed_products: 2, product_candidates: 4 },
    });
    const applied = applyWorkbenchProgressToRecent(
      progressRecent({ processed_products: 1, product_candidates: 3 }),
      observed.entries,
      6,
    ).value.items[0];
    expect(applied.counts).toMatchObject({
      processed_products: 2,
      product_candidates: 4,
    });
    const ignored = observeTreeProgress(
      observed.entries,
      progressTree({ processed_products: 0, product_candidates: 2 }, 150),
      4,
    );
    expect(ignored.entries["web-1"]).toMatchObject({
      source: "tree",
      sampled_at_ms: 300,
      counts: { processed_products: 2, product_candidates: 4 },
    });
  });

  it("B-3 preserves recent-only fields, tree metadata and directory summaries", () => {
    const baseTree = progressTree(
      { processed_products: 0, product_candidates: 2 },
      100,
    );
    baseTree.nodes[1].build = {
      build_id: "build-1",
      state: "FINISHED",
      outcome: "succeeded",
    };
    baseTree.nodes[1].data_count = 7;
    baseTree.nodes[1].data_validity = "CURRENT";
    const baseRecent = progressRecent(
      { processed_products: 0, product_candidates: 2 },
      {
        requests: {
          available: true,
          total: 345,
          recent_per_minute: 22.5,
          last_request_at: date,
          window_seconds: 60,
        },
        can_dismiss: false,
        definition: { ...recent().items[0].definition! },
      },
    );
    baseRecent.items[0].definition!.proxy = "http://user:secret@127.0.0.1:17397";
    const entries = mergeWorkbenchProgressBatches(
      {},
      [
        progressPayload(200, [
          {
            taskId: "web-1",
            state: "RUNNING",
            counts: { processed_products: 1, product_candidates: 3 },
          },
        ]),
      ],
      5,
    ).entries;
    const treeResult = applyWorkbenchProgressToTree(baseTree, entries, 1).value;
    const treeNode = treeResult.nodes[1];
    expect(treeNode.build?.build_id).toBe("build-1");
    expect(treeNode.data_count).toBe(7);
    expect(treeNode.data_validity).toBe("CURRENT");
    expect(treeNode.name).toBe("fixture.example");
    expect(treeResult.nodes[0].running_count).toBe(1);

    const recentResult = applyWorkbenchProgressToRecent(baseRecent, entries, 1).value;
    const item = recentResult.items[0];
    expect(item.counts).toMatchObject({
      processed_products: 1,
      product_candidates: 3,
    });
    expect(item.requests?.total).toBe(345);
    expect(item.requests?.recent_per_minute).toBe(22.5);
    expect(item.definition?.proxy).toBe("http://user:secret@127.0.0.1:17397");
    expect(item.can_dismiss).toBe(false);
    expect(recentResult.total).toBe(baseRecent.total);
    expect(recentResult.counts).toEqual(baseRecent.counts);
  });

  it("B-4 refreshes unlinked recent runs and stops overlay on terminal states", () => {
    const unlinkedPage = progressRecent(
      { processed_products: 0, product_candidates: 2 },
      {
        node_id: null,
        path: null,
        definition_name: null,
        definition: null,
      },
    );
    const observed = observeRecentProgress({}, unlinkedPage, 7).entries;
    expect(observed["web-1"]).toMatchObject({
      source: "recent",
      request_seq: 7,
      counts: { processed_products: 0, product_candidates: 2 },
    });
    const refreshedPage = progressRecent(
      { processed_products: 1, product_candidates: 3 },
      {
        node_id: null,
        path: null,
        definition_name: null,
        definition: null,
      },
    );
    const refreshed = observeRecentProgress(observed, refreshedPage, 8).entries;
    expect(refreshed["web-1"].counts).toMatchObject({
      processed_products: 1,
      product_candidates: 3,
    });

    const terminalPage = progressRecent(
      { processed_products: 1, product_candidates: 4, valid_products: 1 },
      {
        state: "FINISHED",
        outcome: "COMPLETED",
        can_dismiss: true,
        updated_at: "2026-12-05T10:00:05Z",
      },
    );
    const terminalResult = applyWorkbenchProgressToRecent(terminalPage, observed, 8)
      .value.items[0];
    expect(terminalResult.state).toBe("FINISHED");
    expect(terminalResult.outcome).toBe("COMPLETED");
    expect(terminalResult.can_dismiss).toBe(true);
    expect(terminalResult.counts).toMatchObject({
      processed_products: 1,
      product_candidates: 4,
    });
    expect(
      workbenchProgressTaskIds({
        nodes: [],
        treePanelHidden: false,
        collapsed: new Set(),
        visibleNodeIds: null,
        recentItems: [terminalResult],
        selectedTaskId: terminalResult.task_id,
        selectedState: terminalResult.state,
      }),
    ).toEqual([]);
  });
});
