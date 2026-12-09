import { fireEvent, screen, within } from "@testing-library/react";
import { expect, it, vi } from "vitest";
import { renderPage } from "../../test/renderPage";
import { WorkbenchLogView } from "./WorkbenchLogView";

vi.mock("./useTaskEventLog", () => {
  const items = [
    {
      seq: 1,
      ts: "2026-12-02T08:00:00Z",
      event: "task_started",
      url: "https://fixture.example/",
    },
    {
      seq: 2,
      ts: "2026-12-02T08:00:01Z",
      event: "item_finished",
      item_type: "product",
      url: "https://fixture.example/p/1",
      state: "DONE",
      http_status: 200,
      engine: "stealth",
      proxy: "http://127.0.0.1:17404",
      duration_ms: 123.44,
    },
  ];
  return {
    useTaskEventLog: () => ({
      taskId: "web-1",
      items,
      total: items.length,
      hasMore: false,
      loading: false,
      loadingOlder: false,
      error: "",
      stream: "ended",
      loadOlder: vi.fn(async () => undefined),
      retry: vi.fn(),
      windowFull: false,
    }),
  };
});

it("shows request fields and reverses the log order", () => {
  window.localStorage.clear();
  renderPage(
    "*",
    "/",
    <WorkbenchLogView taskId="web-1" active={false} showToast={vi.fn()} />,
  );

  const panel = screen.getByRole("tabpanel", { name: "运行日志" });
  const table = within(panel).getByRole("table", { name: "运行日志" });
  expect(within(table).getAllByRole("row")).toHaveLength(3);
  expect(within(table).getByRole("columnheader", { name: /时间/ })).toBeVisible();
  expect(within(table).getByRole("columnheader", { name: /代理出口/ })).toBeVisible();
  const rows = within(table).getAllByRole("row").slice(1);
  expect(rows[0]?.textContent).toContain("item_finished");
  expect(rows[0]?.textContent).toContain("200");
  expect(rows[0]?.textContent).toContain("http://127.0.0.1:17404");
  expect(rows[0]?.textContent).toContain("DONE · stealth · 123.4 ms");
  expect(rows[1]?.textContent).toContain("task_started");

  const resize = within(panel).getByRole("separator", { name: "调整「时间」列宽" });
  fireEvent.keyDown(resize, { key: "ArrowRight" });
  expect(window.localStorage.getItem("ecom.table.workbench-log.columns.v1")).toContain(
    '"time":84',
  );
  fireEvent.keyDown(resize, { key: "Enter" });
  expect(window.localStorage.getItem("ecom.table.workbench-log.columns.v1")).toContain(
    '"time":76',
  );

  const order = within(panel).getByLabelText("日志排序");
  expect(order).toHaveValue("newest");
  fireEvent.change(order, { target: { value: "oldest" } });

  expect(window.localStorage.getItem("ecom.workbench.log-order.v1")).toBe("oldest");
  const oldestFirst = within(table).getAllByRole("row").slice(1);
  expect(oldestFirst[0]?.textContent).toContain("task_started");
  expect(oldestFirst[1]?.textContent).toContain("item_finished");
});

it("keeps the follow switch separate from its status text", () => {
  window.localStorage.clear();
  renderPage(
    "*",
    "/",
    <WorkbenchLogView taskId="web-1" active={false} showToast={vi.fn()} />,
  );

  const panel = screen.getByRole("tabpanel", { name: "运行日志" });
  const toggle = within(panel).getByRole("switch", { name: "自动跟随" });
  expect(toggle).not.toBeChecked();
  expect(within(panel).getByText("自动跟随")).toBeVisible();
  expect(within(panel).getAllByText("已暂停").length).toBeGreaterThan(0);
  fireEvent.click(toggle);
  expect(toggle).toBeChecked();
  expect(within(panel).getAllByText("正在跟随").length).toBeGreaterThan(0);
});
