import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Route, useLocation } from "react-router-dom";
import { expect, it } from "vitest";
import type { WorkbenchRecentPage, WorkbenchTreePayload } from "../../lib/api";
import { renderPage } from "../../test/renderPage";
import { WorkbenchPage } from "./WorkbenchPage";
import {
  setupWorkbenchPage,
  date,
  task,
  definition,
  nodes,
  recent,
  stubFetch,
} from "./workbenchPageFixtures";

setupWorkbenchPage();

function LocationProbe() {
  const location = useLocation();
  return (
    <div data-testid="task-location">{`${location.pathname}${location.search}`}</div>
  );
}

it("selects tasks in the tree for batch actions", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  fireEvent.click(await screen.findByRole("button", { name: "选择任务" }));
  const checkbox = await screen.findByRole("checkbox", {
    name: "选择任务 fixture.example",
  });
  fireEvent.click(checkbox);
  expect(screen.getByText(/已选/)).toHaveTextContent("1");
  expect(screen.getByRole("button", { name: "清理数据…" })).toBeEnabled();
  expect(screen.getByRole("button", { name: "退出选择模式" })).toBeInTheDocument();
});

it("shows build status for a task that already has a rule", async () => {
  const treeWithBuild: WorkbenchTreePayload = {
    nodes: nodes.map((node) =>
      node.node_id === "n-1"
        ? {
            ...node,
            build: {
              build_id: "build-repair",
              state: "FINISHED",
              outcome: "failed",
            },
          }
        : node,
    ),
  };
  stubFetch(false, recent, treeWithBuild);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  expect(await screen.findByText("构建失败")).toBeVisible();
  expect(
    screen.getByRole("link", { name: "查看「fixture.example」的构建" }),
  ).toBeVisible();
});

it("does not mark an already active successful build as pending", async () => {
  const treeWithBuild: WorkbenchTreePayload = {
    nodes: nodes.map((node) =>
      node.node_id === "n-1"
        ? {
            ...node,
            active_rule_version: "2026.11.21-1",
            build: {
              build_id: "build-active",
              state: "FINISHED",
              outcome: "succeeded",
              rule_version: "2026.11.21-1",
            },
          }
        : node,
    ),
  };
  stubFetch(false, recent, treeWithBuild);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  expect(await screen.findByText("未开始")).toBeVisible();
  expect(screen.queryByText("待激活")).not.toBeInTheDocument();
});

it("shows task mode and run count in the row hint without tree run subrows", async () => {
  const treeWithRuns: WorkbenchTreePayload = {
    nodes: nodes.map((node) =>
      node.node_id === "n-1" ? { ...node, run_count: 2, running_count: 1 } : node,
    ),
  };
  stubFetch(false, recent, treeWithRuns);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  expect(await within(treePanel).findByText("fixture.example")).toBeInTheDocument();
  const rowLabel = within(treePanel).getByText("fixture.example");
  expect(rowLabel.closest("button")).toHaveAttribute(
    "title",
    expect.stringContaining("正式 · 2 次运行"),
  );
  expect(
    within(treePanel).queryByRole("button", {
      name: /展开 fixture.example 的运行/,
    }),
  ).not.toBeInTheDocument();
  expect(
    within(treePanel).queryByRole("button", {
      name: /收起 fixture.example 的运行/,
    }),
  ).not.toBeInTheDocument();
  expect(
    screen.queryByRole("group", { name: "fixture.example 的运行" }),
  ).not.toBeInTheDocument();
});

it("edits a task definition from the tree menu", async () => {
  const fetchMock = stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  fireEvent.contextMenu(await within(treePanel).findByText("fixture.example"));
  fireEvent.click(await screen.findByRole("menuitem", { name: "编辑任务" }));
  const dialog = await screen.findByRole("dialog", { name: "编辑任务" });
  fireEvent.change(within(dialog).getByLabelText(/市场/), {
    target: { value: "FR" },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: "保存任务" }));
  await waitFor(() =>
    expect(
      fetchMock.mock.calls.some(
        ([url, init]) =>
          String(url).includes("/api/workbench/tasks/n-1") && init?.method === "PATCH",
      ),
    ).toBe(true),
  );
});

it("edits name, URL and parent from the task menu", async () => {
  const editableTree: WorkbenchTreePayload = {
    nodes: [
      nodes[0],
      {
        ...nodes[1],
        definition: { ...definition, rule_version: "" },
      },
      {
        node_id: "g-2",
        node_type: "group",
        parent_id: null,
        name: "新目录",
        sort_order: 1,
        created_at: date,
        updated_at: date,
        task_count: 0,
        running_count: 0,
      },
    ],
  };
  const fetchMock = stubFetch(false, recent, editableTree);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  fireEvent.contextMenu(await within(treePanel).findByText("fixture.example"));
  fireEvent.click(await screen.findByRole("menuitem", { name: "编辑任务" }));
  const dialog = await screen.findByRole("dialog", { name: "编辑任务" });
  const urlInput = within(dialog).getByLabelText(/站点 URL/);
  expect(urlInput).toBeEnabled();
  fireEvent.change(within(dialog).getByLabelText(/显示名称/), {
    target: { value: "新名称" },
  });
  fireEvent.change(urlInput, {
    target: { value: "https://new.example/shop/" },
  });
  fireEvent.change(within(dialog).getByLabelText("目标目录"), {
    target: { value: "" },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: "保存任务" }));
  await waitFor(() => {
    const call = fetchMock.mock.calls.find(
      ([url, init]) =>
        String(url).includes("/api/workbench/tasks/n-1") && init?.method === "PATCH",
    );
    expect(call).toBeTruthy();
    const body = JSON.parse(String(call?.[1]?.body));
    expect(body.name).toBe("新名称");
    expect(body.input_url).toBe("https://new.example/shop/");
    expect(body.parent_id).toBeNull();
  });
});

it("locks URL editing once a task has a rule", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  fireEvent.contextMenu(await within(treePanel).findByText("fixture.example"));
  fireEvent.click(await screen.findByRole("menuitem", { name: "编辑任务" }));
  const dialog = await screen.findByRole("dialog", { name: "编辑任务" });
  expect(within(dialog).getByLabelText(/站点 URL/)).toBeDisabled();
  expect(within(dialog).getByText(/URL 已锁定/)).toBeInTheDocument();
});

it("offers data cleanup from the tree task menu", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  fireEvent.contextMenu(await within(treePanel).findByText("fixture.example"));
  const menu = await screen.findByRole("menu");
  expect(within(menu).getByRole("menuitem", { name: /清理数据/ })).toBeVisible();
});

it("opens task details by double-clicking a started tree task", async () => {
  const treeWithRun: WorkbenchTreePayload = {
    nodes: nodes.map((node) =>
      node.node_id === "n-1" ? { ...node, current_run: task } : node,
    ),
  };
  stubFetch(false, recent, treeWithRun);
  renderPage(
    "/workbench",
    { pathname: "/workbench" },
    <WorkbenchPage />,
    <Route path="/workbench/tasks/:nodeId" element={<LocationProbe />} />,
  );

  const treePanel = await screen.findByLabelText("任务目录");
  fireEvent.doubleClick(await within(treePanel).findByText("fixture.example"));
  expect(await screen.findByTestId("task-location")).toHaveTextContent(
    "/workbench/tasks/n-1",
  );
});

it("opens task details for an unstarted tree task", async () => {
  stubFetch();
  renderPage(
    "/workbench",
    { pathname: "/workbench" },
    <WorkbenchPage />,
    <Route path="/workbench/tasks/:nodeId" element={<LocationProbe />} />,
  );

  const treePanel = await screen.findByLabelText("任务目录");
  fireEvent.doubleClick(await within(treePanel).findByText("fixture.example"));
  expect(await screen.findByTestId("task-location")).toHaveTextContent(
    "/workbench/tasks/n-1",
  );
  expect(screen.getByTestId("task-location")).not.toHaveTextContent("view=agent");
});

it("shows the manual collector identity and record count in the tree", async () => {
  const manualTree: WorkbenchTreePayload = {
    nodes: nodes.map((node) =>
      node.node_id === "n-1"
        ? {
            ...node,
            rule_kind: "manual",
            data_count: 13,
            current_run: {
              ...task,
              state: "FINISHED",
              outcome: "COMPLETED",
              counts: { records: 13, pages: 1 },
            },
          }
        : node,
    ),
  };
  stubFetch(false, recent, manualTree);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  const label = await within(treePanel).findByText("fixture.example");
  expect(within(treePanel).getByText("通用采集")).toBeVisible();
  expect(within(treePanel).getByText("记录 13")).toBeVisible();
  expect(label.closest("button")).toHaveAttribute(
    "title",
    expect.stringContaining("通用采集规则 v2026.11.21-1"),
  );
});

it("attaches an unlinked run to the task tree", async () => {
  const unlinked: WorkbenchRecentPage = {
    ...recent,
    items: [
      {
        ...recent.items[0],
        node_id: null,
        path: null,
        definition_name: null,
        definition: null,
      },
    ],
  };
  const fetchMock = stubFetch(false, unlinked);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const more = await screen.findByRole("button", { name: /更多 web-1 操作/ });
  fireEvent.pointerDown(more, { button: 0, ctrlKey: false });
  fireEvent.click(await screen.findByRole("menuitem", { name: "加入任务树" }));
  const dialog = await screen.findByRole("dialog", { name: "加入任务树" });
  fireEvent.click(within(dialog).getByRole("button", { name: "加入任务树" }));
  await waitFor(() =>
    expect(
      fetchMock.mock.calls.some(([url]) =>
        String(url).includes("/api/workbench/runs/web-1/attach"),
      ),
    ).toBe(true),
  );
});

it("offers a confirmed one-time move of unassigned runs into Default", async () => {
  const unlinked: WorkbenchRecentPage = {
    ...recent,
    unassigned_total: 1,
    items: [{ ...recent.items[0], node_id: null, path: null }],
  };
  const fetchMock = stubFetch(false, unlinked);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  expect(await screen.findByText(/个运行未加入任务树/)).toBeInTheDocument();
  fireEvent.click(screen.getByRole("button", { name: "归入 Default" }));
  const dialog = await screen.findByRole("dialog", { name: "归入 Default 目录" });
  expect(within(dialog).getByText(/当前有/)).toHaveTextContent(
    "当前有 1 条未加入任务树的运行",
  );
  fireEvent.click(within(dialog).getByRole("button", { name: "归入 Default" }));
  await waitFor(() =>
    expect(
      fetchMock.mock.calls.some(([url]) =>
        String(url).includes("/api/workbench/defaults/attach-unassigned"),
      ),
    ).toBe(true),
  );
  await waitFor(() =>
    expect(within(dialog).getByText(/已处理/)).toHaveTextContent(
      /已处理 1 条：\s*归入 1 条，跳过 0 条/,
    ),
  );
  expect(within(dialog).getByText("关闭")).toBeInTheDocument();
});

it("shows task rule version, stale markers and sample-only state", async () => {
  const sampleRun = {
    ...task,
    task_id: "web-sample",
    sample_url: "https://fixture.example/p1.html",
    sample_baseline_task_id: null,
  };
  const customTree: WorkbenchTreePayload = {
    nodes: [
      nodes[0],
      {
        ...nodes[1],
        active_rule_version: "2026.11.29-1",
        needs_update: true,
        result_stale: true,
        latest_sample_run: sampleRun,
      },
    ],
  };
  stubFetch(false, recent, customTree);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  expect(await screen.findByText("仅有样本")).toBeInTheDocument();
  expect(screen.getByText("规则更新")).toBeInTheDocument();
  expect(screen.getByText("旧数据")).toBeInTheDocument();
  const treePanel = screen.getByRole("complementary", { name: "任务目录" });
  expect(
    within(treePanel).getByText("fixture.example").closest("button"),
  ).toHaveAttribute("title", expect.stringContaining("规则 v2026.11.21-1"));
});

it("opens create actions from a tree node context menu", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  fireEvent.contextMenu(await within(treePanel).findByText("英国"));
  expect(await screen.findByRole("menu", { name: "任务目录操作" })).toBeInTheDocument();
  fireEvent.click(screen.getByRole("menuitem", { name: "新建任务" }));
  expect(
    await screen.findByRole("dialog", { name: "新建单个任务" }),
  ).toBeInTheDocument();
});

it("opens the directory cleanup dialog from a group menu", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  fireEvent.contextMenu(await within(treePanel).findByText("英国"));
  fireEvent.click(await screen.findByRole("menuitem", { name: /清理数据/ }));
  expect(
    await screen.findByRole("dialog", { name: /清理数据 · 英国（目录）/ }),
  ).toBeInTheDocument();
  expect(await screen.findByText(/目录下 1 个任务/)).toBeVisible();
  expect(screen.getByText(/嵌套目录中的全部任务/)).toBeVisible();
});

it("opens rename and dissolve dialogs from tree menus", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  fireEvent.contextMenu(await within(treePanel).findByText("英国"));
  fireEvent.click(await screen.findByRole("menuitem", { name: "重命名" }));
  const input = await screen.findByLabelText(/显示名称/);
  expect(input).toHaveValue("英国");
  fireEvent.click(screen.getByRole("button", { name: "取消" }));
  await waitFor(() =>
    expect(screen.queryByRole("dialog", { name: "重命名" })).not.toBeInTheDocument(),
  );

  fireEvent.contextMenu(await within(treePanel).findByText("英国"));
  fireEvent.click(await screen.findByRole("menuitem", { name: "解散目录" }));
  expect(
    await screen.findByRole("dialog", { name: /解散「英国」/ }),
  ).toBeInTheDocument();
});

it("shows a rule-less task as a direct draft node with an onboard action", async () => {
  const draftTree: WorkbenchTreePayload = {
    nodes: [
      { ...nodes[0], task_count: 1, running_count: 0 },
      {
        ...nodes[1],
        definition: { ...definition, rule_id: "", rule_version: "" },
        current_run: null,
      },
    ],
  };
  stubFetch(false, recent, draftTree);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  expect(await within(treePanel).findByText("待接入")).toBeInTheDocument();
  expect(
    within(treePanel).getByRole("button", {
      name: "接入并生成规则 fixture.example",
    }),
  ).toBeInTheDocument();
});

it("switches the task tree between standard and compact views", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  const standard = await within(treePanel).findByRole("button", {
    name: "标准视图",
  });
  const compact = within(treePanel).getByRole("button", { name: "紧凑视图" });
  expect(standard).toHaveAttribute("aria-pressed", "true");
  expect(compact).toHaveAttribute("aria-pressed", "false");

  fireEvent.click(compact);
  expect(compact).toHaveAttribute("aria-pressed", "true");
  expect(window.localStorage.getItem("ecom.workbench.tree-density.v1")).toBe("compact");

  fireEvent.click(standard);
  expect(standard).toHaveAttribute("aria-pressed", "true");
  expect(window.localStorage.getItem("ecom.workbench.tree-density.v1")).toBe(
    "standard",
  );
});

it("restores the compact tree view from the stored preference", async () => {
  window.localStorage.setItem("ecom.workbench.tree-density.v1", "compact");
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  expect(
    await within(treePanel).findByRole("button", { name: "紧凑视图" }),
  ).toHaveAttribute("aria-pressed", "true");
});

it("shows directory task, running and attention counts", async () => {
  const withCounts: WorkbenchTreePayload = {
    nodes: [
      { ...nodes[0], task_count: 3, running_count: 1 },
      {
        ...nodes[1],
        current_run: {
          task_id: "web-1",
          state: "RUNNING",
          outcome: null,
          stop_reason: null,
          counts: { processed_products: 5, product_candidates: 20 },
          started_at: date,
          updated_at: date,
        },
      },
      {
        node_id: "n-2",
        node_type: "task",
        parent_id: "g-1",
        name: "draft.example",
        sort_order: 1,
        created_at: date,
        updated_at: date,
        definition: { ...definition, rule_id: "", rule_version: "" },
        current_run: null,
        path: "英国",
      },
    ],
  };
  stubFetch(false, recent, withCounts);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  const group = await within(treePanel).findByText("英国");
  const groupButton = group.closest("button");
  expect(within(groupButton!).getByTitle("3 个任务")).toBeInTheDocument();
  expect(within(groupButton!).getByTitle("1 个任务运行中")).toBeInTheDocument();
  expect(within(groupButton!).getByTitle("1 个任务需关注")).toBeInTheDocument();
});

it("groups the task row menu into run, edit and data sections", async () => {
  stubFetch();
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  fireEvent.contextMenu(await within(treePanel).findByText("fixture.example"));
  const menu = await screen.findByRole("menu", { name: "任务目录操作" });
  const titles = within(menu)
    .getAllByText(/^(运行|编辑|数据)$/)
    .map((element) => element.textContent);
  expect(titles).toEqual(["运行", "编辑", "数据"]);
  expect(within(menu).getByRole("menuitem", { name: "打开任务详情" })).toBeVisible();
  expect(within(menu).getByRole("menuitem", { name: "编辑任务" })).toBeVisible();
  expect(within(menu).getByRole("menuitem", { name: "导出任务结果" })).toBeVisible();
});

it("disables tree default export for stale rule data without requesting", async () => {
  const staleTree: WorkbenchTreePayload = {
    nodes: nodes.map((node) =>
      node.node_id === "n-1"
        ? { ...node, data_validity: "STALE_RULE", data_exportable: false }
        : node,
    ),
  };
  const fetchMock = stubFetch(false, recent, staleTree);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  fireEvent.contextMenu(await within(treePanel).findByText("fixture.example"));
  const item = await screen.findByRole("menuitem", { name: /导出任务结果/ });
  expect(item).toBeDisabled();
  expect(item).toHaveAttribute(
    "title",
    "当前数据来自旧规则；请在任务详情「数据」页签导出旧规则数据。",
  );
  fireEvent.click(item);
  expect(fetchMock.mock.calls.some(([url]) => String(url).includes("/export"))).toBe(
    false,
  );
});

it("disables tree default export for empty task data without requesting", async () => {
  const emptyTree: WorkbenchTreePayload = {
    nodes: nodes.map((node) =>
      node.node_id === "n-1"
        ? { ...node, data_validity: "EMPTY", data_exportable: false }
        : node,
    ),
  };
  const fetchMock = stubFetch(false, recent, emptyTree);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  fireEvent.contextMenu(await within(treePanel).findByText("fixture.example"));
  const item = await screen.findByRole("menuitem", { name: /导出任务结果/ });
  expect(item).toBeDisabled();
  expect(item).toHaveTextContent("无当前数据");
  fireEvent.click(item);
  expect(fetchMock.mock.calls.some(([url]) => String(url).includes("/export"))).toBe(
    false,
  );
});

it("keeps tree default export enabled for current partial data", async () => {
  const partialTree: WorkbenchTreePayload = {
    nodes: nodes.map((node) =>
      node.node_id === "n-1"
        ? { ...node, data_validity: "PARTIAL", data_exportable: true }
        : node,
    ),
  };
  const fetchMock = stubFetch(false, recent, partialTree);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  const treePanel = await screen.findByLabelText("任务目录");
  fireEvent.contextMenu(await within(treePanel).findByText("fixture.example"));
  const item = await screen.findByRole("menuitem", { name: /导出任务结果/ });
  expect(item).toBeEnabled();
  fireEvent.click(item);
  await waitFor(() =>
    expect(
      fetchMock.mock.calls.some(
        ([url]) => String(url) === "/api/workbench/tasks/n-1/export",
      ),
    ).toBe(true),
  );
});

it("disables write actions in a read-only preview", async () => {
  stubFetch(true);
  renderPage("/workbench", { pathname: "/workbench" }, <WorkbenchPage />);

  expect(await screen.findByText(/只读预览/)).toBeInTheDocument();
  expect(screen.getByRole("button", { name: "新建" })).toBeDisabled();
  expect(screen.getByRole("button", { name: "启动 fixture.example" })).toBeDisabled();
  const more = screen.getByRole("button", { name: /更多 web-1 操作/ });
  fireEvent.pointerDown(more, { button: 0 });
  expect(await screen.findByRole("menuitem", { name: "暂停运行" })).toHaveAttribute(
    "data-disabled",
    "",
  );
});
