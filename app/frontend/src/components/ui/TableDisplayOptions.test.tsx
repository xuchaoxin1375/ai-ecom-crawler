import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import type { DataTableColumn } from "./DataTable";
import { TableDisplayOptions } from "./TableDisplayOptions";
import { useTablePreferences } from "./tablePreferences";

interface Row {
  id: string;
  name: string;
  market: string;
}

const columns: DataTableColumn<Row>[] = [
  { key: "name", header: "名称", label: "名称", cell: (row) => row.name },
  {
    key: "market",
    header: "市场",
    label: "市场",
    hideable: true,
    cell: (row) => row.market,
  },
];

describe("TableDisplayOptions", () => {
  it("toggles columns and width reset", async () => {
    const onToggleColumn = vi.fn();
    const onResetWidths = vi.fn();
    render(
      <TableDisplayOptions
        columns={columns}
        visible={{ name: true, market: true }}
        onToggleColumn={onToggleColumn}
        onResetWidths={onResetWidths}
        widthsDefault={false}
      />,
    );

    fireEvent.pointerDown(screen.getByRole("button", { name: "显示选项" }), {
      button: 0,
    });
    const market = await screen.findByRole("menuitemcheckbox", { name: "市场" });
    expect(market).toHaveAttribute("aria-checked", "true");
    fireEvent.click(market);
    expect(onToggleColumn).toHaveBeenCalledWith("market");
    expect(screen.getByRole("menu")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("menuitem", { name: "重置列宽" }));
    expect(onResetWidths).toHaveBeenCalled();
  });

  it("disables width reset when widths are default", async () => {
    render(
      <TableDisplayOptions
        columns={columns}
        visible={{ name: true, market: true }}
        onToggleColumn={() => {}}
        onResetWidths={() => {}}
        widthsDefault
      />,
    );
    fireEvent.pointerDown(screen.getByRole("button", { name: "显示选项" }), {
      button: 0,
    });
    const reset = await screen.findByRole("menuitem", { name: "重置列宽" });
    expect(reset).toHaveAttribute("data-disabled");
  });
});

describe("TableDisplayOptions full mode", () => {
  const fullColumns: DataTableColumn<Row>[] = [
    {
      key: "name",
      header: "名称",
      label: "名称",
      width: 200,
      minWidth: 100,
      maxWidth: 320,
      sortable: true,
      cell: (row) => row.name,
    },
    {
      key: "market",
      header: "市场",
      label: "市场",
      width: 120,
      minWidth: 80,
      maxWidth: 200,
      hideable: true,
      cell: (row) => row.market,
    },
  ];

  function FullHarness({
    fit,
  }: {
    fit?: { fitColumn: (key: string) => number | null; fitVisible: () => number };
  }) {
    const prefs = useTablePreferences({
      tableKey: "display-full",
      columns: fullColumns,
    });
    return (
      <TableDisplayOptions
        mode="full"
        prefs={prefs}
        columns={fullColumns}
        fit={fit}
        fitUnavailableReason={null}
      />
    );
  }

  beforeEach(() => {
    localStorage.clear();
  });

  it("offers three tabs, toggles visibility, reorders columns and fits widths", async () => {
    const fit = {
      fitColumn: vi.fn(() => 240),
      fitVisible: vi.fn(() => 2),
    };
    render(<FullHarness fit={fit} />);
    const trigger = screen.getByRole("button", { name: "显示选项" });
    expect(trigger).toHaveAttribute("aria-haspopup", "dialog");
    fireEvent.click(trigger);
    const dialog = await screen.findByRole("dialog", { name: "显示选项" });
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    expect(within(dialog).getByRole("tab", { name: "显示列" })).toHaveAttribute(
      "aria-selected",
      "true",
    );

    const guideToggle = within(dialog).getByRole("button", { name: "展开操作说明" });
    expect(guideToggle).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(guideToggle);
    expect(within(dialog).getByRole("note", { name: "操作说明" })).toBeVisible();

    fireEvent.click(within(dialog).getByRole("checkbox", { name: "市场" }));
    expect(
      JSON.parse(localStorage.getItem("ecom.table.display-full.visible.v1") ?? "{}"),
    ).toMatchObject({ market: false });
    expect(
      within(dialog).getByRole("button", { name: "恢复默认显示列" }),
    ).toBeEnabled();

    const orderTab = within(dialog).getByRole("tab", { name: "列顺序" });
    fireEvent.click(orderTab);
    expect(orderTab).toHaveAttribute("aria-selected", "true");
    fireEvent.click(within(dialog).getByRole("button", { name: "上移市场" }));
    expect(
      JSON.parse(localStorage.getItem("ecom.table.display-full.order.v1") ?? "[]"),
    ).toEqual(["market", "name"]);
    expect(within(dialog).getByText(/市场（隐藏）/)).toBeInTheDocument();
    const resetOrder = within(dialog).getByRole("button", { name: "恢复默认列顺序" });
    fireEvent.click(resetOrder);
    expect(localStorage.getItem("ecom.table.display-full.order.v1")).toBeNull();

    fireEvent.click(within(dialog).getByRole("tab", { name: "列宽" }));
    expect(within(dialog).getByText("200px")).toBeInTheDocument();
    expect(within(dialog).getByText("100–320px")).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "全部自适应" }));
    expect(fit.fitVisible).toHaveBeenCalledTimes(1);
    expect(
      within(dialog).getByRole("button", { name: "最适合名称列宽" }),
    ).toBeEnabled();
    fireEvent.click(within(dialog).getByRole("button", { name: "最适合名称列宽" }));
    expect(fit.fitColumn).toHaveBeenCalledWith("name");
    expect(
      within(dialog).getByRole("button", {
        name: "最适合市场列宽（隐藏列不可用）",
      }),
    ).toBeDisabled();

    fireEvent.click(within(dialog).getByRole("button", { name: "恢复全部默认" }));
    expect(localStorage.getItem("ecom.table.display-full.visible.v1")).toBeNull();
    fireEvent.click(within(dialog).getByRole("button", { name: "完成" }));
    await waitFor(() =>
      expect(
        screen.queryByRole("dialog", { name: "显示选项" }),
      ).not.toBeInTheDocument(),
    );
    await waitFor(() => expect(trigger).toHaveFocus());
  });

  it("supports roving tabs, Escape focus restore and outside dismissal", async () => {
    render(<FullHarness />);
    const trigger = screen.getByRole("button", { name: "显示选项" });
    fireEvent.click(trigger);
    const dialog = await screen.findByRole("dialog", { name: "显示选项" });
    const columnsTab = within(dialog).getByRole("tab", { name: "显示列" });
    columnsTab.focus();
    fireEvent.keyDown(columnsTab, { key: "ArrowRight" });
    await waitFor(() =>
      expect(within(dialog).getByRole("tab", { name: "列顺序" })).toHaveAttribute(
        "aria-selected",
        "true",
      ),
    );
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() =>
      expect(
        screen.queryByRole("dialog", { name: "显示选项" }),
      ).not.toBeInTheDocument(),
    );
    await waitFor(() => expect(trigger).toHaveFocus());

    fireEvent.click(trigger);
    await screen.findByRole("dialog", { name: "显示选项" });
    fireEvent.pointerDown(document.body);
    await waitFor(() =>
      expect(
        screen.queryByRole("dialog", { name: "显示选项" }),
      ).not.toBeInTheDocument(),
    );
  });
});
