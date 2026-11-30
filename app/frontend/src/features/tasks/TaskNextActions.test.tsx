import { fireEvent, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { TaskSummary } from "../../lib/api";
import { renderPage } from "../../test/renderPage";
import { TaskNextActions, taskNextStep } from "./TaskNextActions";

const task: TaskSummary = {
  task_id: "web-1",
  task_type: "product",
  plan_id: "fixture-rule",
  plan_version: "1",
  site_key: "fixture.test",
  domain_key: "fixture.test",
  batch_id: null,
  market: "GB",
  state: "FINISHED",
  outcome: "COMPLETED",
  stop_reason: "NATURAL_END",
  counts: { valid_products: 3, failed_products: 0 },
  quality_exceptions: [],
  created_at: "2026-11-24T10:00:00Z",
  updated_at: "2026-11-24T10:20:00Z",
  started_at: "2026-11-24T10:00:00Z",
  finished_at: "2026-11-24T10:20:00Z",
};

afterEach(() => vi.unstubAllGlobals());

it("turns a language mismatch into executable next steps", () => {
  const mismatched: TaskSummary = {
    ...task,
    outcome: "FAILED",
    stop_reason: "LANGUAGE_MISMATCH",
    stop_detail_code: "language_mismatch",
    language_check: {
      status: "mismatch",
      expected: "en-GB",
      actual: "fr",
      suggested_url: "https://fixture.test/en/",
    },
  };

  renderPage(
    "*",
    "/tasks/web-1",
    <TaskNextActions task={mismatched} onRecordIssue={() => {}} />,
  );

  expect(
    screen.getByRole("heading", { name: "页面语言与目标不一致，采集已停止" }),
  ).toBeVisible();
  expect(screen.getByRole("link", { name: "打开建议入口" })).toHaveAttribute(
    "href",
    "https://fixture.test/en/",
  );
  expect(screen.getByRole("button", { name: "复制建议入口" })).toBeVisible();
  expect(screen.getByRole("button", { name: /记录语言或分组问题/ })).toBeVisible();
  expect(screen.getByRole("link", { name: "查看运行日志" })).toHaveAttribute(
    "href",
    "/workbench?task=web-1",
  );
});

it("records the issue from the next-step card", () => {
  const failed: TaskSummary = {
    ...task,
    outcome: "FAILED",
    stop_reason: "ACCESS_DENIED",
  };
  const onRecordIssue = vi.fn();

  renderPage(
    "*",
    "/tasks/web-1",
    <TaskNextActions task={failed} onRecordIssue={onRecordIssue} />,
  );

  fireEvent.click(screen.getByRole("button", { name: /记录结果问题/ }));
  expect(onRecordIssue).toHaveBeenCalledTimes(1);
});

it("offers failed items before recording a partial result", () => {
  const partial: TaskSummary = {
    ...task,
    outcome: "PARTIAL",
    counts: { valid_products: 2, failed_products: 4 },
  };

  renderPage(
    "*",
    "/tasks/web-1",
    <TaskNextActions task={partial} onRecordIssue={() => {}} />,
  );

  expect(screen.getByRole("link", { name: "查看失败项" })).toHaveAttribute(
    "href",
    "/tasks/web-1?items=failed",
  );
  expect(screen.getByRole("button", { name: /记录结果问题/ })).toBeVisible();
});

it("stays out of the way when the result data was cleared", () => {
  const cleared: TaskSummary = {
    ...task,
    outcome: "PARTIAL",
    counts: { valid_products: 2, failed_products: 4 },
    cleanup: {
      details_cleared_at: "2026-11-30T10:00:00Z",
      results_cleared_at: "2026-11-30T10:00:00Z",
      cleared_components: {
        "process.products": "2026-11-30T10:00:00Z",
        "results.csv": "2026-11-30T10:00:00Z",
      },
    },
  };

  expect(taskNextStep(cleared)).toBeNull();
});

it("stays out of the way for a healthy completed run", () => {
  expect(taskNextStep(task)).toBeNull();

  renderPage(
    "*",
    "/tasks/web-1",
    <TaskNextActions task={task} onRecordIssue={() => {}} />,
  );

  expect(screen.queryByRole("region", { name: "下一步" })).not.toBeInTheDocument();
});
