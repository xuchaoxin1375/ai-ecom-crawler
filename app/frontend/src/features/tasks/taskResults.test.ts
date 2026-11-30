import { describe, expect, it } from "vitest";
import type { TaskSummary } from "../../lib/api";
import { taskResultsUnavailable } from "./taskResults";

function makeTask(
  taskType: "product" | "discovery",
  cleanup: TaskSummary["cleanup"],
): TaskSummary {
  return {
    task_id: "web-1",
    task_type: taskType,
    plan_id: "fixture-rule",
    plan_version: "1",
    site_key: "fixture.test",
    domain_key: "fixture.test",
    batch_id: null,
    market: "GB",
    state: "FINISHED",
    outcome: "COMPLETED",
    stop_reason: "NATURAL_END",
    counts: { valid_products: 10 },
    coverage: { status: "COMPLETE" },
    quality_exceptions: [],
    created_at: "2026-11-30T09:00:00Z",
    updated_at: "2026-11-30T10:00:00Z",
    started_at: "2026-11-30T09:00:00Z",
    finished_at: "2026-11-30T10:00:00Z",
    cleanup,
  };
}

describe("taskResultsUnavailable", () => {
  it("keeps available runs available", () => {
    expect(taskResultsUnavailable(makeTask("product", null))).toBe(false);
  });

  it("requires both the result CSV and the product stream for product runs", () => {
    expect(
      taskResultsUnavailable(
        makeTask("product", {
          details_cleared_at: null,
          results_cleared_at: "2026-11-30T10:00:00Z",
          cleared_components: { "results.csv": "2026-11-30T10:00:00Z" },
        }),
      ),
    ).toBe(false);
    expect(
      taskResultsUnavailable(
        makeTask("product", {
          details_cleared_at: "2026-11-30T10:00:00Z",
          results_cleared_at: null,
          cleared_components: {
            "process.products": "2026-11-30T10:00:00Z",
          },
        }),
      ),
    ).toBe(false);
    expect(
      taskResultsUnavailable(
        makeTask("product", {
          details_cleared_at: "2026-11-30T10:00:00Z",
          results_cleared_at: "2026-11-30T10:00:00Z",
          cleared_components: {
            "process.products": "2026-11-30T10:00:00Z",
            "results.csv": "2026-11-30T10:00:00Z",
          },
        }),
      ),
    ).toBe(true);
  });

  it("treats discovery items as unavailable when the product stream is cleared", () => {
    expect(
      taskResultsUnavailable(
        makeTask("discovery", {
          details_cleared_at: "2026-11-30T10:00:00Z",
          results_cleared_at: null,
          cleared_components: {
            "process.products": "2026-11-30T10:00:00Z",
          },
        }),
      ),
    ).toBe(true);
  });

  it("falls back to the legacy cleanup timestamps when component details are absent", () => {
    expect(
      taskResultsUnavailable(
        makeTask("product", {
          details_cleared_at: "2026-11-30T10:00:00Z",
          results_cleared_at: "2026-11-30T10:00:00Z",
        }),
      ),
    ).toBe(true);
  });
});
