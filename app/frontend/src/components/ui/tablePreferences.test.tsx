import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import type { DataTableColumn } from "./DataTable";
import { useTablePreferences } from "./tablePreferences";

interface Row {
  id: string;
  name: string;
  market: string;
}

const rows: Row[] = [
  { id: "a", name: "Beta", market: "FR" },
  { id: "b", name: "Alpha", market: "DE" },
  { id: "c", name: "Gamma", market: "FR" },
];

const columns: DataTableColumn<Row>[] = [
  {
    key: "name",
    header: "名称",
    sortable: true,
    sortValue: (row) => row.name,
    cell: (row) => row.name,
  },
  {
    key: "market",
    header: "市场",
    hideable: true,
    cell: (row) => row.market,
  },
];

function Harness() {
  const table = useTablePreferences({
    tableKey: "prefs-test",
    columns,
    defaultDensity: "default",
  });
  return (
    <div>
      <p data-testid="visible">
        {table.visibleColumns.map((column) => column.key).join(",")}
      </p>
      <p data-testid="density">{table.density}</p>
      <p data-testid="sort">
        {table.sort ? `${table.sort.key}:${table.sort.direction}` : "none"}
      </p>
      <button type="button" onClick={() => table.toggleColumn("market")}>
        切换市场
      </button>
      <button type="button" onClick={() => table.toggleSort("name")}>
        按名称排序
      </button>
      <button type="button" onClick={() => table.setDensity("compact")}>
        紧凑
      </button>
      <ul>
        {table.sortRows(rows).map((row) => (
          <li key={row.id}>{row.name}</li>
        ))}
      </ul>
    </div>
  );
}

beforeEach(() => {
  localStorage.clear();
});

describe("useTablePreferences", () => {
  it("hides a column, persists it and keeps essential columns visible", () => {
    render(<Harness />);
    expect(screen.getByTestId("visible")).toHaveTextContent("name,market");

    fireEvent.click(screen.getByRole("button", { name: "切换市场" }));

    expect(screen.getByTestId("visible")).toHaveTextContent("name");
    expect(
      JSON.parse(localStorage.getItem("ecom.table.prefs-test.visible.v1") ?? "{}"),
    ).toMatchObject({ name: true, market: false });
  });

  it("cycles ascending, descending and unsorted", () => {
    render(<Harness />);
    const rowsBefore = screen.getAllByRole("listitem").map((item) => item.textContent);
    expect(rowsBefore).toEqual(["Beta", "Alpha", "Gamma"]);

    fireEvent.click(screen.getByRole("button", { name: "按名称排序" }));
    expect(screen.getByTestId("sort")).toHaveTextContent("name:asc");
    expect(screen.getAllByRole("listitem").map((item) => item.textContent)).toEqual([
      "Alpha",
      "Beta",
      "Gamma",
    ]);

    fireEvent.click(screen.getByRole("button", { name: "按名称排序" }));
    expect(screen.getByTestId("sort")).toHaveTextContent("name:desc");
    expect(screen.getAllByRole("listitem").map((item) => item.textContent)).toEqual([
      "Gamma",
      "Beta",
      "Alpha",
    ]);

    fireEvent.click(screen.getByRole("button", { name: "按名称排序" }));
    expect(screen.getByTestId("sort")).toHaveTextContent("none");
    expect(screen.getAllByRole("listitem").map((item) => item.textContent)).toEqual(
      rowsBefore,
    );
  });

  it("clears the sort when its column is hidden", () => {
    function SortAndHideHarness() {
      const table = useTablePreferences({
        tableKey: "prefs-test-hide-sort",
        columns: columns.map((column) => ({ ...column, hideable: true })),
      });
      return (
        <div>
          <p data-testid="sort">
            {table.sort ? `${table.sort.key}:${table.sort.direction}` : "none"}
          </p>
          <button type="button" onClick={() => table.toggleSort("name")}>
            按名称排序
          </button>
          <button type="button" onClick={() => table.toggleColumn("name")}>
            隐藏名称
          </button>
        </div>
      );
    }
    render(<SortAndHideHarness />);
    fireEvent.click(screen.getByRole("button", { name: "按名称排序" }));
    expect(screen.getByTestId("sort")).toHaveTextContent("name:asc");

    fireEvent.click(screen.getByRole("button", { name: "隐藏名称" }));
    expect(screen.getByTestId("sort")).toHaveTextContent("none");
  });

  it("reconciles newly arriving columns and reloads preferences when tableKey changes", () => {
    interface DynamicRow {
      id: string;
    }
    const makeColumn = (key: string, width: number): DataTableColumn<DynamicRow> => ({
      key,
      header: key,
      width,
      minWidth: 80,
      maxWidth: 320,
      hideable: true,
      cell: () => key,
    });
    function DynamicHarness({ tableKey, keys }: { tableKey: string; keys: string[] }) {
      const table = useTablePreferences({
        tableKey,
        columns: keys.map((key, index) => makeColumn(key, 120 + index * 20)),
      });
      return (
        <div>
          <p data-testid="visible-keys">
            {table.visibleColumns.map((column) => column.key).join(",")}
          </p>
          <p data-testid="order-keys">{table.columnOrder.join(",")}</p>
          <p data-testid="widths">
            {keys.map((key) => `${key}:${table.widths[key] ?? "missing"}`).join("|")}
          </p>
          <p data-testid="defaults">
            {String(table.columnsAreDefault)}/{String(table.orderIsDefault)}/
            {String(table.widthsAreDefault)}/{String(table.allAreDefault)}
          </p>
          <button type="button" onClick={() => table.toggleColumn("b")}>
            切换B
          </button>
          <button type="button" onClick={() => table.setWidth("a", 200)}>
            改宽A
          </button>
        </div>
      );
    }

    localStorage.setItem(
      "ecom.table.dynamic-1.visible.v1",
      JSON.stringify({ c: false }),
    );
    const { rerender } = render(
      <DynamicHarness tableKey="dynamic-1" keys={["a", "b"]} />,
    );
    expect(screen.getByTestId("visible-keys")).toHaveTextContent("a,b");
    expect(screen.getByTestId("widths")).toHaveTextContent("a:120|b:140");
    expect(screen.getByTestId("defaults")).toHaveTextContent("true/true/true/true");

    rerender(<DynamicHarness tableKey="dynamic-1" keys={["a", "b", "c"]} />);
    expect(screen.getByTestId("visible-keys")).toHaveTextContent("a,b");
    expect(screen.getByTestId("order-keys")).toHaveTextContent("a,b,c");
    expect(screen.getByTestId("widths")).toHaveTextContent("a:120|b:140|c:160");
    expect(screen.getByTestId("defaults")).toHaveTextContent("false/true/true/false");

    fireEvent.click(screen.getByRole("button", { name: "改宽A" }));
    expect(screen.getByTestId("widths")).toHaveTextContent("a:200|b:140|c:160");
    expect(screen.getByTestId("defaults")).toHaveTextContent("false/true/false/false");

    localStorage.setItem(
      "ecom.table.dynamic-2.visible.v1",
      JSON.stringify({ y: false }),
    );
    localStorage.setItem("ecom.table.dynamic-2.columns.v1", JSON.stringify({ x: 240 }));
    rerender(<DynamicHarness tableKey="dynamic-2" keys={["x", "y"]} />);
    expect(screen.getByTestId("visible-keys")).toHaveTextContent("x");
    expect(screen.getByTestId("widths")).toHaveTextContent("x:240|y:140");
    expect(screen.getByTestId("order-keys")).toHaveTextContent("x,y");
  });

  it("restores density and visibility preferences", () => {
    localStorage.setItem("ecom.table.prefs-test.density.v1", "compact");
    localStorage.setItem(
      "ecom.table.prefs-test.visible.v1",
      JSON.stringify({ market: false }),
    );
    render(<Harness />);
    expect(screen.getByTestId("density")).toHaveTextContent("compact");
    expect(screen.getByTestId("visible")).toHaveTextContent("name");
  });
});

describe("useTablePreferences display preferences", () => {
  const displayColumns: DataTableColumn<Row>[] = [
    {
      key: "name",
      header: "名称",
      width: 200,
      minWidth: 100,
      maxWidth: 300,
      sortable: true,
      sortValue: (row) => row.name,
      cell: (row) => row.name,
    },
    {
      key: "market",
      header: "市场",
      width: 120,
      minWidth: 80,
      maxWidth: 200,
      hideable: true,
      sortable: true,
      sortValue: (row) => row.market,
      cell: (row) => row.market,
    },
    {
      key: "actions",
      header: "操作",
      label: "操作",
      width: 76,
      resizable: false,
      sticky: "right",
      hideable: false,
      cell: () => null,
    },
  ];

  function DisplayHarness() {
    const table = useTablePreferences({
      tableKey: "prefs-display",
      columns: displayColumns,
    });
    return (
      <div>
        <p data-testid="visible">
          {table.visibleColumns.map((column) => column.key).join(",")}
        </p>
        <p data-testid="order">{table.columnOrder.join(",")}</p>
        <p data-testid="widths">
          {table.widths.name}/{table.widths.market}
        </p>
        <p data-testid="defaults">
          {String(table.columnsAreDefault)}/{String(table.orderIsDefault)}/
          {String(table.widthsAreDefault)}/{String(table.allAreDefault)}
        </p>
        <button type="button" onClick={() => table.setWidth("name", 9999)}>
          加宽名称
        </button>
        <button type="button" onClick={() => table.setWidth("actions", 400)}>
          改操作列宽
        </button>
        <button type="button" onClick={() => table.moveColumn("market", -1)}>
          市场前移
        </button>
        <button
          type="button"
          onClick={() => table.moveColumnTo("name", "market", "after")}
        >
          名称拖到市场后
        </button>
        <button type="button" onClick={() => table.toggleColumn("market")}>
          切换市场
        </button>
        <button type="button" onClick={() => table.resetWidths()}>
          恢复列宽
        </button>
        <button type="button" onClick={() => table.resetOrder()}>
          恢复列序
        </button>
        <button type="button" onClick={() => table.resetAll()}>
          恢复全部
        </button>
      </div>
    );
  }

  it("persists clamped widths and column order with fixed columns excluded", () => {
    render(<DisplayHarness />);
    expect(screen.getByTestId("visible")).toHaveTextContent("name,market,actions");
    expect(screen.getByTestId("order")).toHaveTextContent("name,market");

    fireEvent.click(screen.getByRole("button", { name: "加宽名称" }));
    expect(screen.getByTestId("widths")).toHaveTextContent("300/120");
    expect(
      JSON.parse(localStorage.getItem("ecom.table.prefs-display.columns.v1") ?? "{}"),
    ).toMatchObject({ name: 300, market: 120 });

    fireEvent.click(screen.getByRole("button", { name: "改操作列宽" }));
    expect(screen.getByTestId("widths")).toHaveTextContent("300/120");

    fireEvent.click(screen.getByRole("button", { name: "市场前移" }));
    expect(screen.getByTestId("order")).toHaveTextContent("market,name");
    expect(screen.getByTestId("visible")).toHaveTextContent("market,name,actions");
    expect(
      JSON.parse(localStorage.getItem("ecom.table.prefs-display.order.v1") ?? "[]"),
    ).toEqual(["market", "name"]);

    fireEvent.click(screen.getByRole("button", { name: "名称拖到市场后" }));
    expect(screen.getByTestId("order")).toHaveTextContent("market,name");

    fireEvent.click(screen.getByRole("button", { name: "恢复列宽" }));
    expect(screen.getByTestId("widths")).toHaveTextContent("200/120");
    expect(localStorage.getItem("ecom.table.prefs-display.columns.v1")).toBeNull();
    expect(localStorage.getItem("ecom.table.prefs-display.order.v1")).not.toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "恢复列序" }));
    expect(screen.getByTestId("order")).toHaveTextContent("name,market");
    expect(localStorage.getItem("ecom.table.prefs-display.order.v1")).toBeNull();
    expect(localStorage.getItem("ecom.table.prefs-display.visible.v1")).toBeNull();
  });

  it("keeps hidden columns in their relative order and resets all display settings", () => {
    render(<DisplayHarness />);
    fireEvent.click(screen.getByRole("button", { name: "市场前移" }));
    fireEvent.click(screen.getByRole("button", { name: "切换市场" }));
    expect(screen.getByTestId("visible")).toHaveTextContent("name,actions");

    fireEvent.click(screen.getByRole("button", { name: "恢复列序" }));
    fireEvent.click(screen.getByRole("button", { name: "切换市场" }));
    expect(screen.getByTestId("order")).toHaveTextContent("name,market");

    fireEvent.click(screen.getByRole("button", { name: "加宽名称" }));
    fireEvent.click(screen.getByRole("button", { name: "市场前移" }));
    fireEvent.click(screen.getByRole("button", { name: "恢复全部" }));
    expect(screen.getByTestId("defaults")).toHaveTextContent("true/true/true/true");
    expect(localStorage.getItem("ecom.table.prefs-display.columns.v1")).toBeNull();
    expect(localStorage.getItem("ecom.table.prefs-display.order.v1")).toBeNull();
    expect(localStorage.getItem("ecom.table.prefs-display.visible.v1")).toBeNull();
  });

  it("falls back from corrupt stored order and widths", () => {
    localStorage.setItem("ecom.table.prefs-display.order.v1", "{broken");
    localStorage.setItem(
      "ecom.table.prefs-display.columns.v1",
      JSON.stringify({ name: 5, market: "wide", unknown: 90 }),
    );
    render(<DisplayHarness />);
    expect(screen.getByTestId("order")).toHaveTextContent("name,market");
    expect(screen.getByTestId("widths")).toHaveTextContent("100/120");
  });
});
