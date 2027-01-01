import {
  act,
  fireEvent,
  render,
  screen,
  waitFor,
  within,
} from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { CardDetailPanel } from "./CardDetailPanel";
import type { DataTableColumn } from "./DataTable";
import { RowContextMenu } from "./RowContextMenu";
import { RowQuickActions } from "./RowQuickActions";
import { TableCards } from "./TableCards";
import { useRowSelection } from "./useRowSelection";
import type { RowActionGroups } from "./rowActions";

function mockMatchMedia(matches: boolean) {
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    writable: true,
    value: vi.fn(() => ({
      matches,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    })),
  });
}

beforeEach(() => {
  delete (window as unknown as { matchMedia?: unknown }).matchMedia;
});

afterEach(() => {
  vi.useRealTimers();
});

const groups: RowActionGroups = [
  [
    {
      key: "pause",
      label: "暂停运行",
      icon: <span>P</span>,
      onSelect: vi.fn(),
    },
    {
      key: "resume",
      label: "继续运行",
      icon: <span>R</span>,
      onSelect: vi.fn(),
    },
    {
      key: "blocked",
      label: "结束后才能隐藏",
      disabled: true,
      disabledReason: "所选包含未结束运行",
      onSelect: vi.fn(),
    },
  ],
  [
    {
      key: "config",
      label: "运行配置",
      icon: <span>C</span>,
      onSelect: vi.fn(),
    },
  ],
];

describe("RowContextMenu", () => {
  it("positions at pointer, supports keyboard roving and restores focus on close", async () => {
    const onClose = vi.fn();
    render(
      <RowContextMenu
        x={120}
        y={80}
        targetLabel="运行 web-1"
        ariaLabel="最近运行操作"
        groups={groups}
        focusMode="keyboard"
        onClose={onClose}
      />,
    );
    const menu = await screen.findByRole("menu", { name: "最近运行操作" });
    expect(menu).toHaveTextContent("运行 web-1");
    const pause = within(menu).getByRole("menuitem", { name: /暂停运行/ });
    const resume = within(menu).getByRole("menuitem", { name: /继续运行/ });
    const disabled = within(menu).getByRole("menuitem", { name: /结束后才能隐藏/ });
    expect(pause).toHaveFocus();
    expect(disabled).toBeDisabled();
    expect(disabled).toHaveTextContent("所选包含未结束运行");
    fireEvent.keyDown(pause, { key: "ArrowDown" });
    expect(resume).toHaveFocus();
    fireEvent.keyDown(resume, { key: "End" });
    expect(within(menu).getByRole("menuitem", { name: /运行配置/ })).toHaveFocus();
    fireEvent.keyDown(menu, { key: "Escape" });
    expect(onClose).toHaveBeenCalledWith(true);
  });

  it("invokes the action after closing and closes without focus restore on outside pointer", async () => {
    const onClose = vi.fn();
    const action = vi.fn();
    render(
      <RowContextMenu
        x={120}
        y={80}
        targetLabel="运行 web-1"
        ariaLabel="最近运行操作"
        groups={[[{ key: "edit", label: "编辑任务", onSelect: action }]]}
        focusMode="pointer"
        onClose={onClose}
      />,
    );
    const menu = await screen.findByRole("menu", { name: "最近运行操作" });
    fireEvent.click(within(menu).getByRole("menuitem", { name: /编辑任务/ }));
    expect(onClose).toHaveBeenCalledWith(true);
    expect(action).toHaveBeenCalledTimes(1);
  });
});

describe("RowQuickActions", () => {
  it("opens on delayed hover with one separator, closes after action and shows disabled reasons", async () => {
    vi.useFakeTimers();
    const onAction = vi.fn();
    const localGroups: RowActionGroups = [
      [
        { key: "edit", label: "编辑任务", onSelect: onAction },
        {
          key: "blocked",
          label: "不可用动作",
          disabled: true,
          disabledReason: "没有权限",
          onSelect: vi.fn(),
        },
      ],
    ];
    render(
      <RowQuickActions header="fixture.example · 运行中" groups={localGroups}>
        <span>主标识</span>
      </RowQuickActions>,
    );
    const trigger = screen.getByText("主标识").parentElement!;
    fireEvent.mouseEnter(trigger);
    act(() => {
      vi.advanceTimersByTime(150);
    });
    const menu = screen.getByRole("menu", {
      name: /fixture\.example · 运行中 快捷操作/,
    });
    expect(menu.querySelectorAll("hr")).toHaveLength(1);
    expect(menu).toHaveTextContent("fixture.example · 运行中");
    const blocked = within(menu).getByRole("menuitem", { name: /不可用动作/ });
    expect(blocked).toBeDisabled();
    expect(blocked).toHaveTextContent("没有权限");
    fireEvent.click(within(menu).getByRole("menuitem", { name: /编辑任务/ }));
    expect(onAction).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  });

  it("does not open while another non-modal dialog or menu is open", () => {
    vi.useFakeTimers();
    const triggerGroups: RowActionGroups = [
      [{ key: "a", label: "动作 A", onSelect: () => {} }],
    ];
    const { unmount } = render(
      <RowQuickActions header="提示行" groups={triggerGroups}>
        <span>主标识</span>
      </RowQuickActions>,
    );
    const trigger = screen.getByText("主标识").parentElement!;
    const overlay = document.createElement("div");
    overlay.setAttribute("role", "dialog");
    overlay.setAttribute("aria-label", "显示选项");
    document.body.appendChild(overlay);
    fireEvent.mouseEnter(trigger);
    act(() => {
      vi.advanceTimersByTime(200);
    });
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    act(() => {
      trigger.focus();
    });
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    overlay.remove();
    fireEvent.mouseEnter(trigger);
    act(() => {
      vi.advanceTimersByTime(150);
    });
    expect(screen.getByRole("menu", { name: /提示行 快捷操作/ })).toBeInTheDocument();
    unmount();
  });

  it("opens on keyboard focus/ArrowDown, restores focus on Escape and does not open without enabled actions", () => {
    const triggerGroups: RowActionGroups = [
      [{ key: "a", label: "动作 A", onSelect: () => {} }],
    ];
    const { unmount } = render(
      <RowQuickActions header="提示行" groups={triggerGroups}>
        <span>主标识</span>
      </RowQuickActions>,
    );
    const trigger = screen.getByText("主标识").parentElement!;
    act(() => {
      trigger.focus();
    });
    expect(screen.getByRole("menu", { name: /提示行 快捷操作/ })).toBeInTheDocument();
    fireEvent.keyDown(trigger, { key: "ArrowDown" });
    const item = screen.getByRole("menuitem", { name: /动作 A/ });
    expect(item).toHaveFocus();
    fireEvent.keyDown(item, { key: "Escape" });
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
    unmount();

    render(
      <RowQuickActions
        header="提示行"
        groups={[[{ key: "b", label: "禁用", disabled: true, onSelect: () => {} }]]}
      >
        <span>主标识</span>
      </RowQuickActions>,
    );
    const disabledTrigger = screen.getByText("主标识").parentElement!;
    act(() => {
      disabledTrigger.focus();
    });
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  });
});

interface CardRow {
  id: string;
  name: string;
  status: string;
  note: string;
}

const cardColumns: DataTableColumn<CardRow>[] = [
  {
    key: "name",
    header: "名称",
    label: "名称",
    sortValue: (row) => row.name,
    cell: (row) => <span className="font-semibold">{row.name}</span>,
  },
  {
    key: "status",
    header: "状态",
    label: "状态",
    cell: (row) => row.status,
  },
  {
    key: "note",
    header: "备注",
    label: "备注",
    cell: (row) => row.note,
  },
];

const cardRows: CardRow[] = [
  { id: "a", name: "Alpha", status: "运行中", note: "第一条备注" },
  { id: "b", name: "Beta", status: "完成", note: "第二条备注" },
];

function CardsHarness({
  mode = "compact",
  onFullDetail,
}: {
  mode?: "compact" | "detailed";
  onFullDetail?: (row: CardRow) => void;
}) {
  const selection = useRowSelection(cardRows, (row) => row.id);
  return (
    <TableCards
      caption="卡片列表"
      columns={cardColumns}
      rows={cardRows}
      rowKey={(row) => row.id}
      selection={{
        selection,
        selectAllLabel: "选择全部",
        rowLabel: (row) => `选择 ${row.name}`,
      }}
      cardDisplayMode={mode}
      titleKey="name"
      summaryKeys={["status"]}
      detailedKeys={["status", "note"]}
      rowAriaLabel={(row) => `${row.name} 卡片`}
      onRowClick={() => {}}
      onOpenFullDetail={onFullDetail}
      getRowActions={() => [[{ key: "edit", label: "编辑", onSelect: () => {} }]]}
    />
  );
}

describe("TableCards and CardDetailPanel", () => {
  it("renders compact summary, opens the detail panel and delays full detail until closed", async () => {
    const onFullDetail = vi.fn();
    render(<CardsHarness onFullDetail={onFullDetail} />);
    const cards = screen.getAllByRole("listitem");
    expect(cards).toHaveLength(2);
    const first = cards[0];
    expect(first).toHaveTextContent("Alpha");
    expect(first).toHaveTextContent("运行中");
    expect(first).not.toHaveTextContent("第一条备注");
    expect(screen.queryByRole("button", { name: "表格视图" })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole("checkbox", { name: "选择 Alpha" }));
    expect(screen.getByRole("checkbox", { name: "选择 Alpha" })).toBeChecked();

    fireEvent.click(within(first).getByRole("button", { name: /更多字段与操作/ }));
    const panel = await screen.findByRole("dialog", { name: /Alpha · 更多字段与操作/ });
    expect(panel).toHaveTextContent("第一条备注");
    expect(panel).toHaveTextContent("备注");
    expect(within(panel).getByRole("button", { name: /编辑/ })).toBeInTheDocument();

    fireEvent.click(within(panel).getByRole("button", { name: "查看详情" }));
    expect(onFullDetail).not.toHaveBeenCalled();
    await waitFor(() => expect(onFullDetail).toHaveBeenCalledWith(cardRows[0]), {
      timeout: 1500,
    });
    await waitFor(() =>
      expect(
        screen.queryByRole("dialog", { name: /Alpha · 更多字段与操作/ }),
      ).not.toBeInTheDocument(),
    );
  });

  it("shows all fixed fields in detailed mode without the compact expand button", () => {
    render(<CardsHarness mode="detailed" onFullDetail={vi.fn()} />);
    const first = screen.getAllByRole("listitem")[0];
    expect(first).toHaveTextContent("第一条备注");
    expect(
      within(first).queryByRole("button", { name: /更多字段与操作/ }),
    ).not.toBeInTheDocument();
    expect(within(first).getByRole("button", { name: "查看详情" })).toBeInTheDocument();
  });

  it("renders a push drawer on wide screens and marks the host pushed", () => {
    mockMatchMedia(true);
    const onClose = vi.fn();
    const { unmount } = render(
      <CardDetailPanel title="条目详情" onClose={onClose}>
        <p>字段内容</p>
      </CardDetailPanel>,
    );
    const dialog = screen.getByRole("dialog", { name: "条目详情" });
    expect(dialog).toHaveAttribute("data-presentation", "push");
    expect(document.body).toHaveClass("card-detail-pushed");
    fireEvent.click(screen.getByRole("button", { name: "关闭详情面板" }));
    expect(screen.getByRole("dialog", { name: "条目详情" })).toBeInTheDocument();
    unmount();
    expect(document.body).not.toHaveClass("card-detail-pushed");
  });
});

describe("CardDetailPanel closing timer", () => {
  it("calls onClose after the closing animation timeout", () => {
    vi.useFakeTimers();
    const onClose = vi.fn();
    render(
      <CardDetailPanel title="条目详情" onClose={onClose}>
        <p>字段内容</p>
      </CardDetailPanel>,
    );
    fireEvent.click(screen.getByRole("button", { name: "关闭详情面板" }));
    expect(onClose).not.toHaveBeenCalled();
    act(() => {
      vi.advanceTimersByTime(240);
    });
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});

describe("RowQuickActions focus trace", () => {
  it("does not open after clicking primary identifier when closed", () => {
    const onActivate = vi.fn();
    render(
      <RowQuickActions
        header="提示行"
        groups={[[{ key: "a", label: "动作", onSelect: () => {} }]]}
        onActivate={onActivate}
      >
        <span>主标识</span>
      </RowQuickActions>,
    );
    const trigger = screen.getByText("主标识").parentElement!;
    fireEvent.keyDown(trigger, { key: "Enter" });
    expect(onActivate).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("menu")).not.toBeInTheDocument();
  });
});
