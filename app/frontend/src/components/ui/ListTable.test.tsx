import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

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
});
