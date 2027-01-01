import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import type { DataTableColumn } from "./DataTable";
import { ListTable } from "./ListTable";
import { useRowSelection } from "./useRowSelection";

interface Row {
  id: string;
  name: string;
  market: string;
}

const columns: DataTableColumn<Row>[] = [
  {
    key: "name",
    header: "名称",
    label: "名称",
    width: 160,
    minWidth: 120,
    sortable: true,
    sortValue: (row) => row.name,
    cell: (row) => row.name,
  },
  {
    key: "market",
    header: "市场",
    label: "市场",
    width: 120,
    minWidth: 100,
    hideable: true,
    sortable: true,
    sortValue: (row) => row.market,
    cell: (row) => row.market,
  },
];

const rows: Row[] = [
  { id: "b", name: "Beta", market: "DE" },
  { id: "a", name: "Alpha", market: "US" },
];

function SelectableListTable() {
  const selection = useRowSelection(rows, (row) => row.id);
  return (
    <ListTable
      tableKey="test-list-selection"
      caption="可选择的测试列表"
      columns={columns}
      rows={rows}
      rowKey={(row) => row.id}
      selection={{
        selection,
        selectAllLabel: "选择全部测试记录",
        rowLabel: (row) => `选择记录 ${row.name}`,
      }}
    />
  );
}

describe("ListTable", () => {
  it("renders the standard toolbar and a container-scoped sticky header", () => {
    render(
      <ListTable
        tableKey="test-list"
        caption="测试列表"
        columns={columns}
        rows={rows}
        rowKey={(row) => row.id}
        status="2 条记录"
      />,
    );

    expect(screen.getByRole("toolbar", { name: "测试列表工具栏" })).toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("2 条记录");
    expect(screen.getByRole("button", { name: "显示选项" })).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "表格视图" })).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: /名称/ })).toHaveClass("top-0");
  });

  it("applies extra classes to the toolbar action group", () => {
    render(
      <ListTable
        tableKey="test-list-actions"
        caption="测试操作区"
        columns={columns}
        rows={rows}
        rowKey={(row) => row.id}
        toolbarActionsClassName="hidden sm:flex"
      />,
    );

    const viewToggle = screen.getByRole("group", { name: "表格视图" });
    const toolbar = screen.getByRole("toolbar", { name: "测试操作区工具栏" });
    expect(viewToggle).toBeInTheDocument();
    expect(toolbar.lastElementChild).toHaveClass("hidden", "sm:flex");
  });

  it("passes the shared selection column through without adding it to display options", async () => {
    render(<SelectableListTable />);

    expect(
      screen.getByRole("checkbox", { name: "选择全部测试记录" }),
    ).toBeInTheDocument();
    fireEvent.pointerDown(screen.getByRole("button", { name: "显示选项" }), {
      button: 0,
    });
    expect(
      await screen.findByRole("menuitemcheckbox", { name: "市场" }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("menuitemcheckbox", { name: "选择" }),
    ).not.toBeInTheDocument();
  });

  it("sorts rows and hides a column through the shared toolbar", async () => {
    render(
      <ListTable
        tableKey="test-list-sort"
        caption="测试排序"
        columns={columns}
        rows={rows}
        rowKey={(row) => row.id}
      />,
    );

    fireEvent.click(screen.getByRole("button", { name: "按「名称」排序" }));
    const tableRows = screen.getAllByRole("row");
    expect(tableRows[1]).toHaveTextContent("Alpha");
    expect(tableRows[2]).toHaveTextContent("Beta");

    fireEvent.pointerDown(screen.getByRole("button", { name: "显示选项" }), {
      button: 0,
    });
    fireEvent.click(await screen.findByRole("menuitemcheckbox", { name: "市场" }));
    expect(
      screen.queryByRole("columnheader", { name: /市场/ }),
    ).not.toBeInTheDocument();
  });

  it("offers explicit sort reset and respects controlled widths in the full display panel", async () => {
    render(
      <ListTable
        tableKey="test-list-full"
        caption="完整显示选项"
        columns={columns}
        rows={rows}
        rowKey={(row) => row.id}
        displayOptionsMode="full"
      />,
    );
    fireEvent.click(screen.getByRole("button", { name: "按「名称」排序" }));
    const resetSort = screen.getByRole("button", { name: "重置排序" });
    const tableRows = () => screen.getAllByRole("row");
    expect(tableRows()[1]).toHaveTextContent("Alpha");
    fireEvent.click(resetSort);
    expect(tableRows()[1]).toHaveTextContent("Beta");
    expect(screen.queryByRole("button", { name: "重置排序" })).not.toBeInTheDocument();

    const handle = screen.getByRole("separator", { name: "调整「名称」列宽" });
    fireEvent.keyDown(handle, { key: "ArrowRight" });
    expect(handle).toHaveAttribute("aria-valuenow", "168");
    expect(
      JSON.parse(localStorage.getItem("ecom.table.test-list-full.columns.v1") ?? "{}"),
    ).toMatchObject({ name: 168 });

    fireEvent.click(screen.getByRole("button", { name: "显示选项" }));
    const dialog = await screen.findByRole("dialog", { name: "显示选项" });
    fireEvent.click(within(dialog).getByRole("tab", { name: "列宽" }));
    fireEvent.click(within(dialog).getByRole("button", { name: "恢复默认列宽" }));
    expect(handle).toHaveAttribute("aria-valuenow", "160");
    expect(localStorage.getItem("ecom.table.test-list-full.columns.v1")).toBeNull();
    fireEvent.click(within(dialog).getByRole("tab", { name: "显示列" }));
    fireEvent.click(within(dialog).getByRole("checkbox", { name: "市场" }));
    expect(
      screen.queryByRole("columnheader", { name: /市场/ }),
    ).not.toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "恢复全部默认" }));
    expect(screen.getByRole("columnheader", { name: /市场/ })).toBeInTheDocument();
  });

  it("supports tier render props, subHeader, custom more sections and thresholds", async () => {
    const descriptor = Object.getOwnPropertyDescriptor(
      HTMLElement.prototype,
      "clientWidth",
    );
    Object.defineProperty(HTMLElement.prototype, "clientWidth", {
      configurable: true,
      get: () => 500,
    });
    try {
      const action = vi.fn();
      render(
        <ListTable
          tableKey="test-list-extensions"
          caption="扩展列表"
          columns={columns}
          rows={rows}
          rowKey={(row) => row.id}
          displayOptionsMode="full"
          toolbarThresholds={{ medium: 600, wide: 800 }}
          fitUnavailableReason="当前为卡片视图，暂不可自适应"
          toolbarStart={(tier) => <span>开始-{tier}</span>}
          toolbarEnd={(tier) => <span>结束-{tier}</span>}
          subHeader={<div>生效筛选行</div>}
          moreActions={(tier) => [
            { id: "tier-action", label: `动作-${tier}`, onSelect: action },
          ]}
          moreSections={<div>自定义更多分区</div>}
        />,
      );
      expect(screen.getByText("开始-compact")).toBeInTheDocument();
      expect(screen.getByText("结束-compact")).toBeInTheDocument();
      expect(screen.getByText("生效筛选行")).toBeInTheDocument();
      fireEvent.click(screen.getByRole("button", { name: "更多操作" }));
      const dialog = await screen.findByRole("dialog", { name: "更多操作" });
      expect(within(dialog).getByText("自定义更多分区")).toBeInTheDocument();
      expect(
        within(dialog).getByRole("button", { name: "显示选项" }),
      ).toBeInTheDocument();
      fireEvent.click(within(dialog).getByRole("button", { name: /动作-compact/ }));
      await waitFor(() => expect(action).toHaveBeenCalledTimes(1));
    } finally {
      if (descriptor) {
        Object.defineProperty(HTMLElement.prototype, "clientWidth", descriptor);
      } else {
        delete (HTMLElement.prototype as { clientWidth?: unknown }).clientWidth;
      }
    }
  });

  it("collapses secondary toolbar controls into 更多操作 on compact containers", async () => {
    const descriptor = Object.getOwnPropertyDescriptor(
      HTMLElement.prototype,
      "clientWidth",
    );
    Object.defineProperty(HTMLElement.prototype, "clientWidth", {
      configurable: true,
      get: () => 600,
    });
    try {
      const moreAction = vi.fn();
      render(
        <ListTable
          tableKey="test-list-compact"
          caption="紧凑工具栏"
          columns={columns}
          rows={rows}
          rowKey={(row) => row.id}
          moreActions={[
            {
              id: "export",
              label: "导出记录",
              description: "当前筛选结果",
              onSelect: moreAction,
            },
          ]}
        />,
      );
      expect(screen.queryByRole("group", { name: "表格视图" })).not.toBeInTheDocument();
      const more = screen.getByRole("button", { name: "更多操作" });
      fireEvent.click(more);
      const dialog = await screen.findByRole("dialog", { name: "更多操作" });
      expect(within(dialog).getByText("列表视图")).toBeInTheDocument();
      fireEvent.click(within(dialog).getByRole("button", { name: "紧凑" }));
      expect(screen.getByRole("columnheader", { name: /名称/ })).toBeInTheDocument();
      fireEvent.click(within(dialog).getByRole("button", { name: /导出记录/ }));
      await waitFor(() => expect(moreAction).toHaveBeenCalledTimes(1));
    } finally {
      if (descriptor) {
        Object.defineProperty(HTMLElement.prototype, "clientWidth", descriptor);
      } else {
        delete (HTMLElement.prototype as { clientWidth?: unknown }).clientWidth;
      }
    }
  });
});
