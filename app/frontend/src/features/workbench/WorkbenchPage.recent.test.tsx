import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Route, useLocation } from "react-router-dom";
import { expect, it } from "vitest";
import type { WorkbenchRecentItem, WorkbenchRecentPage } from "../../lib/api";
import { renderPage } from "../../test/renderPage";
import { WorkbenchPage } from "./WorkbenchPage";
import {
  setupWorkbenchPage,
  date,
  definition,
  recent,
  stubFetch,
} from "./workbenchPageFixtures";

setupWorkbenchPage();

function LocationProbe() {
  const location = useLocation();
  return (
    <div data-testid="location-probe">{`${location.pathname}${location.search}`}</div>
  );
}

it("offers batch cleanup from the recent runs selection bar", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  fireEvent.click(await screen.findByRole("checkbox", { name: "选择运行 web-1" }));
  expect(screen.getByRole("button", { name: "清理所选…" })).toBeEnabled();
});

it("shows request totals and live speed in the recent run list", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const row = await screen.findByRole("row", { name: "运行 web-1，运行中" });
  expect(row).toHaveTextContent("345");
  expect(row).toHaveTextContent("22.5/分");
});

it("colours the recent run progress bar by status", async () => {
  const paused = {
    ...recent.items[0],
    task_id: "web-2",
    node_id: null,
    state: "PAUSED",
    outcome: null,
    stop_reason: null,
  };
  const page: WorkbenchRecentPage = {
    ...recent,
    total: 2,
    counts: { ...recent.counts, recent: 2 },
    items: [recent.items[0], paused],
  };
  stubFetch(false, page);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const barTone = (row: HTMLElement) =>
    within(row).getByText("12 / 30").parentElement?.querySelector("span > span")
      ?.className;

  const runningRow = await screen.findByRole("row", { name: "运行 web-1，运行中" });
  const pausedRow = await screen.findByRole("row", { name: "运行 web-2，已暂停" });
  expect(barTone(runningRow)).toContain("bg-info");
  expect(barTone(pausedRow)).toContain("bg-warning");
});

it("shows the task proxy in the recent run list without credentials", async () => {
  const proxied: WorkbenchRecentPage = {
    ...recent,
    items: [
      {
        ...recent.items[0],
        definition: {
          ...definition,
          proxy: "http://user:secret@127.0.0.1:17397",
        },
      },
    ],
  };
  stubFetch(false, proxied);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const row = await screen.findByRole("row", { name: "运行 web-1，运行中" });
  expect(row).toHaveTextContent("http://***@127.0.0.1:17397");
  expect(row).not.toHaveTextContent("secret");
});

it("shows grouped request count, speed and egress in the run summary", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const row = await screen.findByRole("row", { name: "运行 web-1，运行中" });
  fireEvent.click(within(row).getByText(/web-1/));
  fireEvent.click(screen.getByRole("tab", { name: "运行摘要" }));

  const summary = await screen.findByRole("tabpanel", { name: "运行摘要" });
  expect(within(summary).getByRole("heading", { name: "运行" })).toBeInTheDocument();
  expect(
    within(summary).getByRole("heading", { name: "采集结果" }),
  ).toBeInTheDocument();
  expect(
    within(summary).getByRole("heading", { name: "请求与出口" }),
  ).toBeInTheDocument();
  expect(within(summary).getByText("345")).toBeInTheDocument();
  expect(within(summary).getByText("次")).toBeInTheDocument();
  expect(within(summary).getByText("22.5")).toBeInTheDocument();
  expect(within(summary).getByText("请求/分钟")).toBeInTheDocument();
  expect(within(summary).getByText("直连")).toBeInTheDocument();
});

it("opens the task detail data tab when a recent run belonging to a task is double-clicked", async () => {
  stubFetch();
  renderPage(
    "/workbench",
    { pathname: "/workbench" },
    <WorkbenchPage />,
    <Route
      path="/workbench/tasks/:nodeId"
      element={
        <>
          <div>任务详情页</div>
          <LocationProbe />
        </>
      }
    />,
  );

  const row = await screen.findByRole("row", { name: "运行 web-1，运行中" });
  fireEvent.doubleClick(within(row).getByText(/web-1/));

  expect(await screen.findByText("任务详情页")).toBeInTheDocument();
  expect(screen.getByTestId("location-probe")).toHaveTextContent(
    "/workbench/tasks/n-1?view=data",
  );
});

it("opens run detail when an unassigned recent run is double-clicked", async () => {
  const unassigned = {
    ...recent,
    items: [{ ...recent.items[0], node_id: null }],
  };
  stubFetch(false, unassigned);
  renderPage(
    "/workbench",
    { pathname: "/workbench" },
    <WorkbenchPage />,
    <Route path="/tasks/:taskId" element={<div>运行详情页</div>} />,
  );

  const row = await screen.findByRole("row", { name: "运行 web-1，运行中" });
  fireEvent.doubleClick(within(row).getByText(/web-1/));

  expect(await screen.findByText("运行详情页")).toBeInTheDocument();
});

it("shows manual record counts and generic records preview instead of product metrics", async () => {
  const manualItem: WorkbenchRecentItem = {
    ...recent.items[0],
    task_id: "web-manual",
    task_type: "manual",
    state: "FINISHED",
    outcome: "COMPLETED",
    stop_reason: "NATURAL_END",
    stop_detail: "没有找到下一页链接",
    can_dismiss: true,
    definition_name: "manual.example",
    definition: { ...definition, task_type: "manual" },
    counts: {
      records: 59,
      pages: 3,
      matched: 59,
      duplicates: 0,
      conflicts: 0,
      failed: 0,
      excluded: 0,
      pending: 0,
      in_flight: 0,
    },
    requests: {
      available: true,
      total: 3,
      recent_per_minute: 0,
      last_request_at: date,
      window_seconds: 60,
    },
  };
  const page: WorkbenchRecentPage = {
    ...recent,
    total: 1,
    counts: { ...recent.counts, running: 0 },
    items: [manualItem],
  };
  const fetchMock = stubFetch(false, page);
  const fallback = fetchMock.getMockImplementation()!;
  fetchMock.mockImplementation(async (input, init) => {
    const url = String(input);
    if (url.split("?")[0] === "/api/tasks/web-manual/csv") {
      return Response.json({
        task_id: "web-manual",
        state: "FINISHED",
        live: false,
        columns: ["名称", "链接", "现价"],
        rows: [
          {
            名称: "Sofa A",
            链接: "https://manual.example/sofa-a",
            现价: 1232,
          },
        ],
        total: 59,
        matched_total: 59,
        facets: { columns: {}, missing: {} },
        source: "manual_records",
      });
    }
    return fallback(input, init);
  });
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const row = await screen.findByRole("row", { name: "运行 web-manual，完成" });
  expect(row).toHaveTextContent("通用采集 · 正式");
  expect(row).toHaveTextContent("59 条记录");
  expect(row).toHaveTextContent("已扫描 3 页");
  expect(row).not.toHaveTextContent("产品 · 正式");
  expect(row).not.toHaveTextContent("0%");
  expect(
    screen.getByTitle("当前列表通用采集记录合计；人工运行按 records 计"),
  ).toHaveTextContent("通用记录 59");

  fireEvent.click(await screen.findByRole("tab", { name: "通用记录" }));
  const panel = await screen.findByRole("tabpanel", { name: "通用记录" });
  expect(panel).toHaveTextContent(/通用记录\s*59\s*条/);
  expect(panel).toHaveTextContent(/已扫描页\s*3/);
  expect(
    await within(panel).findByRole("heading", { name: "通用记录预览" }),
  ).toBeInTheDocument();
  expect(await within(panel).findByText("Sofa A")).toBeInTheDocument();

  fireEvent.click(screen.getByRole("tab", { name: "运行摘要" }));
  const summary = await screen.findByRole("tabpanel", { name: "运行摘要" });
  expect(summary).toHaveTextContent(/通用记录\s*59\s*条/);
  expect(summary).toHaveTextContent(/已扫描页\s*3\s*页/);
  expect(within(summary).queryByText("0 / —")).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("tab", { name: "文件与导出" }));
  const files = await screen.findByRole("tabpanel", { name: "文件与导出" });
  expect(files).toHaveTextContent("records.csv、records.json");
});

it("sorts recent runs from the table header and updates the sort badge", async () => {
  const second = {
    ...recent.items[0],
    task_id: "web-2",
    node_id: null,
    definition_name: "Alpha atelier",
    site_key: "alpha.example",
    path: "法国",
    started_at: "2026-01-01T00:00:00Z",
  };
  const page: WorkbenchRecentPage = {
    ...recent,
    total: 2,
    counts: { ...recent.counts, recent: 2 },
    items: [recent.items[0], second],
  };
  stubFetch(false, page);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const table = await screen.findByRole("table", { name: "最近运行列表" });
  const dataRows = () => within(table).getAllByRole("row").slice(1);
  await waitFor(() => expect(dataRows()[0]).toHaveTextContent("fixture.example"));

  fireEvent.click(within(table).getByRole("button", { name: "按「任务」排序" }));

  expect(dataRows()[0]).toHaveTextContent("Alpha atelier");
  expect(dataRows()[1]).toHaveTextContent("fixture.example");
  expect(screen.getByText("任务 ↑")).toBeInTheDocument();
});

it("switches recent runs to the field view with separate single-line columns", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  fireEvent.click(await screen.findByRole("button", { name: "字段" }));

  const table = await screen.findByRole("table", { name: "最近运行列表" });
  expect(
    within(table).getByRole("button", { name: "按「模式」排序" }),
  ).toBeInTheDocument();
  expect(
    within(table).getByRole("button", { name: "按「目录」排序" }),
  ).toBeInTheDocument();
  expect(
    within(table).getByRole("button", { name: "按「运行」排序" }),
  ).toBeInTheDocument();
  expect(
    within(table).getByRole("button", { name: "按「已处理」排序" }),
  ).toBeInTheDocument();
  expect(
    within(table).getByRole("button", { name: "按「候选」排序" }),
  ).toBeInTheDocument();
  expect(
    screen.getByTitle("字段视图：单行、按字段拆列；左右滚动查看更多字段"),
  ).toBeInTheDocument();

  const row = within(table).getAllByRole("row")[1];
  expect(row).toHaveTextContent("产品 · 正式");
  expect(row).toHaveTextContent("英国");
  expect(row).toHaveTextContent("web-1");
  expect(row).toHaveTextContent("12");
  expect(row).toHaveTextContent("30");
  expect(row).toHaveTextContent("10");
  expect(row).toHaveTextContent("2");
  expect(window.localStorage.getItem("ecom.table.workbench-recent.view.v1")).toBe(
    "fields",
  );

  fireEvent.click(screen.getByRole("button", { name: "标准" }));
  expect(
    screen.queryByRole("button", { name: "按「模式」排序" }),
  ).not.toBeInTheDocument();
});

it("selects recent runs and switches the bottom pane tabs", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const checkbox = await screen.findByRole("checkbox", {
    name: "选择运行 web-1",
  });
  fireEvent.click(checkbox);
  expect(screen.getByText(/已选/)).toHaveTextContent("已选 1 个运行");
  expect(screen.getByRole("button", { name: "从最近隐藏" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "暂停所选" })).toBeEnabled();
  fireEvent.click(screen.getByRole("button", { name: "清除选择" }));
  expect(screen.queryByText(/已选/)).not.toBeInTheDocument();
  fireEvent.click(within(screen.getByLabelText("最近运行")).getByText(/web-1/));

  fireEvent.click(screen.getByRole("tab", { name: "运行摘要" }));
  expect(screen.getByText("规则")).toBeInTheDocument();
  fireEvent.click(screen.getByRole("tab", { name: "文件与导出" }));
  expect(screen.getByRole("link", { name: /下载当前运行导出包/ })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("tab", { name: "运行配置" }));
  const budgetToggle = await screen.findByRole("checkbox", {
    name: "启用有限预算",
  });
  expect(budgetToggle).not.toBeChecked();
  fireEvent.click(budgetToggle);
  expect(await screen.findByLabelText("最大商品数")).toHaveValue(10000);
  expect(screen.getByText(/待采/)).toHaveTextContent("待采 18");
});

it("opens run config from the recent run menu", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const more = await screen.findByRole("button", { name: /更多 web-1 操作/ });
  fireEvent.pointerDown(more, { button: 0, ctrlKey: false });
  fireEvent.click(await screen.findByRole("menuitem", { name: "运行配置" }));
  expect(screen.getByRole("tab", { name: "运行配置" })).toHaveAttribute(
    "aria-selected",
    "true",
  );
  const budgetToggle = await screen.findByRole("checkbox", {
    name: "启用有限预算",
  });
  expect(budgetToggle).not.toBeChecked();
  fireEvent.click(budgetToggle);
  expect(await screen.findByLabelText("最大商品数")).toHaveValue(10000);
});

it("runs header bulk actions and exports the selected run", async () => {
  const fetchMock = stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const start = await screen.findByRole("button", { name: "开始采集可采任务" });
  await waitFor(() => expect(start).toBeEnabled());
  fireEvent.click(start);
  await waitFor(() =>
    expect(
      fetchMock.mock.calls.some(([url]) =>
        String(url).includes("/api/workbench/tasks/n-1/start"),
      ),
    ).toBe(true),
  );

  const exportButton = screen.getByRole("button", { name: "导出本次运行" });
  // 首次加载已自动选中最近的未结束运行，导出无需先手动点选。
  await waitFor(() => expect(exportButton).toBeEnabled());
  fireEvent.click(within(await screen.findByLabelText("最近运行")).getByText(/web-1/));
  await waitFor(() => expect(exportButton).toBeEnabled());

  const pause = screen.getByRole("button", { name: "暂停运行中" });
  expect(pause).toBeEnabled();
  fireEvent.click(pause);
  await waitFor(() =>
    expect(
      fetchMock.mock.calls.some(([url]) =>
        String(url).includes("/api/tasks/web-1/pause"),
      ),
    ).toBe(true),
  );
});

it("offers data cleanup from the recent run menu", async () => {
  const finished: WorkbenchRecentPage = {
    ...recent,
    counts: { ...recent.counts, running: 0 },
    items: [
      {
        ...recent.items[0],
        state: "FINISHED",
        outcome: "COMPLETED",
        can_dismiss: true,
      },
    ],
  };
  stubFetch(false, finished);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const recentPanel = await screen.findByLabelText("最近运行");
  const row = (await within(recentPanel).findByText(/web-1/)).closest("tr");
  expect(row).not.toBeNull();
  fireEvent.contextMenu(row!);
  const menu = await screen.findByRole("menu", { name: "最近运行操作" });
  expect(within(menu).getByRole("menuitem", { name: /清理数据/ })).toBeVisible();
});

it("continues a paused run from the recent task context menu", async () => {
  const paused: WorkbenchRecentPage = {
    ...recent,
    counts: { ...recent.counts, running: 0 },
    items: [{ ...recent.items[0], state: "PAUSED" }],
  };
  const fetchMock = stubFetch(false, paused);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const recentPanel = await screen.findByLabelText("最近运行");
  const row = (await within(recentPanel).findByText(/web-1/)).closest("tr");
  expect(row).not.toBeNull();
  fireEvent.contextMenu(row!);

  const menu = await screen.findByRole("menu", { name: "最近运行操作" });
  fireEvent.click(within(menu).getByRole("menuitem", { name: "继续运行" }));
  await waitFor(() =>
    expect(
      fetchMock.mock.calls.some(
        ([url, init]) =>
          String(url).includes("/api/tasks/web-1/resume") && init?.method === "POST",
      ),
    ).toBe(true),
  );
});

it("starts a finished task from the recent task context menu", async () => {
  const finished: WorkbenchRecentPage = {
    ...recent,
    counts: { ...recent.counts, running: 0 },
    items: [
      {
        ...recent.items[0],
        state: "FINISHED",
        outcome: "COMPLETED",
        can_dismiss: true,
      },
    ],
  };
  const fetchMock = stubFetch(false, finished);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const recentPanel = await screen.findByLabelText("最近运行");
  const row = (await within(recentPanel).findByText(/web-1/)).closest("tr");
  expect(row).not.toBeNull();
  fireEvent.contextMenu(row!);

  const menu = await screen.findByRole("menu", { name: "最近运行操作" });
  fireEvent.click(within(menu).getByRole("menuitem", { name: /新建运行/ }));
  const dialog = await screen.findByRole("dialog");
  const confirm = within(dialog).getByRole("button", { name: "开始采集" });
  await waitFor(() => expect(confirm).toBeEnabled());
  fireEvent.click(confirm);
  await waitFor(() =>
    expect(
      fetchMock.mock.calls.some(
        ([url, init]) =>
          String(url).includes("/api/workbench/tasks/n-1/start") &&
          init?.method === "POST",
      ),
    ).toBe(true),
  );
});

it("opens the existing run configuration from the budget stop action", async () => {
  const stopped: WorkbenchRecentPage = {
    ...recent,
    counts: { ...recent.counts, running: 0 },
    items: [
      {
        ...recent.items[0],
        state: "FINISHED",
        outcome: "PARTIAL",
        stop_reason: "BUDGET_EXHAUSTED",
        stop_detail: "任务时长达到入队时的上限 3600 秒（1 小时）",
        can_continue: true,
      },
    ],
  };
  const fetchMock = stubFetch(false, stopped);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);
  expect(await screen.findByText("可续采")).toBeInTheDocument();
  expect(screen.queryByText(/任务时长达到/)).not.toBeInTheDocument();

  const info = screen.getByRole("button", {
    name: "查看运行 web-1 的可续采说明",
  });
  fireEvent.mouseEnter(info);
  expect(await screen.findByRole("tooltip")).toHaveTextContent(
    "任务时长达到入队时的上限",
  );
  fireEvent.mouseLeave(info);
  expect(screen.queryByRole("tooltip")).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "续采此运行 web-1" }));
  await screen.findByRole("tabpanel", { name: "运行配置" });
  expect(
    fetchMock.mock.calls.some(
      ([url, init]) =>
        String(url).includes("/api/workbench/tasks/n-1/start") &&
        init?.method === "POST",
    ),
  ).toBe(false);
});

it("shows a task export error without leaving the workbench", async () => {
  const fetchMock = stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  fireEvent.click(
    await within(treePanel).findByRole("button", {
      name: "fixture.example 操作",
    }),
  );
  fireEvent.click(await screen.findByRole("menuitem", { name: "导出任务结果" }));
  expect(await screen.findByText(/导出任务结果失败/)).toBeInTheDocument();
  expect(
    fetchMock.mock.calls.some(
      ([url]) => String(url) === "/api/workbench/tasks/n-1/export",
    ),
  ).toBe(true);
});
