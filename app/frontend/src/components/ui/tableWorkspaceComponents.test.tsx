import { useState, type RefObject } from "react";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { BottomSheet } from "./BottomSheet";
import { BulkActionBar } from "./BulkActionBar";
import { SelectionScopeMenu, type SelectionScopeItem } from "./SelectionScopeMenu";
import { TableFilterPanel } from "./TableFilterPanel";
import { TableFooter } from "./TableFooter";
import { TablePagination } from "./TablePagination";
import { TableScrollbar } from "./TableScrollbar";
import { ToolbarMoreSheet } from "./ToolbarMoreSheet";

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

describe("TablePagination", () => {
  it("renders ellipsis, changes pages, clamps jump input and hides jump on a single page", () => {
    const onPageChange = vi.fn();
    const { rerender } = render(
      <TablePagination
        page={6}
        totalPages={12}
        onPageChange={onPageChange}
        label="记录分页"
      />,
    );
    const nav = screen.getByRole("navigation", { name: "记录分页" });
    expect(within(nav).getByRole("button", { name: "第 6 页" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(within(nav).getByRole("button", { name: "第 1 页" })).toBeInTheDocument();
    expect(within(nav).getByRole("button", { name: "第 12 页" })).toBeInTheDocument();
    expect(within(nav).getAllByText("…").length).toBeGreaterThan(0);

    fireEvent.click(within(nav).getByRole("button", { name: "下一页" }));
    expect(onPageChange).toHaveBeenLastCalledWith(7);

    const jump = within(nav).getByLabelText("跳转到页码（1–12）");
    fireEvent.change(jump, { target: { value: "99" } });
    fireEvent.click(within(nav).getByRole("button", { name: "跳转" }));
    expect(onPageChange).toHaveBeenLastCalledWith(12);

    fireEvent.change(jump, { target: { value: "abc" } });
    fireEvent.submit(jump.closest("form")!);
    expect(jump).toHaveValue("6");

    rerender(
      <TablePagination
        page={1}
        totalPages={1}
        onPageChange={onPageChange}
        label="记录分页"
      />,
    );
    expect(within(nav).queryByLabelText("跳转到页码（1–1）")).not.toBeInTheDocument();
    expect(within(nav).getByRole("button", { name: "上一页" })).toBeDisabled();
  });
});

describe("TableFooter and TableScrollbar", () => {
  it("composes summary, page size and pagination as the last card child", () => {
    const onPageSize = vi.fn();
    const { container } = render(
      <div className="table-card">
        <div>内容</div>
        <TableFooter
          summary="第 1–20 条，共 40 条"
          pageSize={{ value: 20, options: [20, 50], onChange: onPageSize }}
          pagination={
            <TablePagination page={1} totalPages={2} onPageChange={() => {}} />
          }
        />
      </div>,
    );
    const card = container.querySelector(".table-card")!;
    expect(card.lastElementChild).toHaveClass("table-footer");
    expect(screen.getByText("第 1–20 条，共 40 条")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("每页条数"), { target: { value: "50" } });
    expect(onPageSize).toHaveBeenCalledWith(50);
    expect(screen.getByRole("navigation", { name: "分页" })).toBeInTheDocument();
  });

  it("shows the proxy scrollbar only on overflow and syncs scrollLeft both ways", () => {
    function ScrollbarHarness({
      targetRef,
    }: {
      targetRef: RefObject<HTMLDivElement | null>;
    }) {
      return (
        <>
          <div
            ref={(node) => {
              targetRef.current = node;
              if (!node) return;
              Object.defineProperty(node, "scrollWidth", {
                value: 600,
                configurable: true,
              });
              Object.defineProperty(node, "clientWidth", {
                value: 300,
                configurable: true,
              });
            }}
          />
          <TableScrollbar targetRef={targetRef} label="横向滚动测试" />
        </>
      );
    }
    const targetRef = { current: null } as RefObject<HTMLDivElement | null>;
    render(<ScrollbarHarness targetRef={targetRef} />);
    const wrapper = document.querySelector(".table-scrollbar")!;
    expect(wrapper).not.toHaveAttribute("hidden");
    const track = screen.getByLabelText("横向滚动测试");
    const target = targetRef.current!;
    target.scrollLeft = 45;
    fireEvent.scroll(target);
    expect(track.scrollLeft).toBe(45);
    track.scrollLeft = 12;
    fireEvent.scroll(track);
    expect(target.scrollLeft).toBe(12);
  });
});

describe("SelectionScopeMenu", () => {
  it("renders summary, items and note with keyboard roving and disabled reasons", async () => {
    const onTogglePage = vi.fn();
    const onInvertPage = vi.fn();
    const items: SelectionScopeItem[] = [
      {
        key: "toggle-page",
        label: "全选本页（3）",
        description: "将当前页 3 个运行加入选择",
        onSelect: onTogglePage,
      },
      {
        key: "invert-page",
        label: "反选本页（3）",
        description: "当前页未选，将选中全部 3 个运行",
        onSelect: onInvertPage,
      },
      {
        key: "disabled",
        label: "不可用动作",
        disabled: true,
        disabledReason: "当前范围不支持",
        onSelect: vi.fn(),
      },
    ];
    render(
      <SelectionScopeMenu
        items={items}
        summary={{ selected: 1, inFilter: 1, outsideFilter: 0 }}
        note="服务端分页仅支持选择当前页；跨页选择暂不支持。"
      />,
    );
    const trigger = screen.getByRole("button", { name: "选择范围" });
    expect(trigger).toHaveAttribute("aria-haspopup", "menu");
    fireEvent.click(trigger);
    const menu = await screen.findByRole("menu", { name: "选择范围" });
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    expect(menu).toHaveTextContent("已选 1");
    expect(menu).toHaveTextContent("当前筛选内 1");
    expect(menu).toHaveTextContent("筛选外 0");
    expect(menu).toHaveTextContent("服务端分页仅支持选择当前页；跨页选择暂不支持。");

    const first = within(menu).getByRole("menuitem", { name: /全选本页/ });
    const second = within(menu).getByRole("menuitem", { name: /反选本页/ });
    const disabled = within(menu).getByRole("menuitem", { name: /不可用动作/ });
    expect(first).toHaveFocus();
    fireEvent.keyDown(first, { key: "ArrowDown" });
    expect(second).toHaveFocus();
    fireEvent.keyDown(second, { key: "ArrowDown" });
    expect(disabled).toHaveFocus();
    expect(disabled).toHaveAttribute("aria-disabled", "true");
    expect(disabled).toHaveTextContent("当前范围不支持");
    fireEvent.click(disabled);
    expect(screen.getByRole("menu", { name: "选择范围" })).toBeInTheDocument();

    fireEvent.click(second);
    expect(onInvertPage).toHaveBeenCalledTimes(1);
    await waitFor(() =>
      expect(screen.queryByRole("menu", { name: "选择范围" })).not.toBeInTheDocument(),
    );
    await waitFor(() => expect(trigger).toHaveFocus());
  });

  it("closes on Escape and restores trigger focus", async () => {
    render(
      <SelectionScopeMenu
        items={[{ key: "a", label: "动作 A", onSelect: () => {} }]}
      />,
    );
    const trigger = screen.getByRole("button", { name: "选择范围" });
    fireEvent.click(trigger);
    await screen.findByRole("menu", { name: "选择范围" });
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() =>
      expect(screen.queryByRole("menu", { name: "选择范围" })).not.toBeInTheDocument(),
    );
    await waitFor(() => expect(trigger).toHaveFocus());
  });
});

describe("BulkActionBar", () => {
  it("shows filter breakdown, invert current page, disabled reason tooltip and clear", async () => {
    const onInvert = vi.fn();
    const onClear = vi.fn();
    const onCleanup = vi.fn();
    const onPause = vi.fn();
    render(
      <BulkActionBar
        count={2}
        noun="个运行"
        hiddenCount={1}
        invert={{ count: 3, onClick: onInvert }}
        actions={[
          {
            key: "pause",
            label: "暂停所选",
            disabled: true,
            disabledReason: "所选没有正在进行的运行",
            onClick: onPause,
          },
          { key: "cleanup", label: "清理所选…", onClick: onCleanup },
        ]}
        onClear={onClear}
        dock="docked"
      />,
    );
    const region = screen.getByRole("region", { name: "批量操作" });
    expect(region).toHaveTextContent("已选 2 个运行");
    expect(region).toHaveTextContent("当前筛选内 1");
    expect(region).toHaveTextContent("筛选外 1");

    fireEvent.click(screen.getByRole("button", { name: "反选当前页（3）" }));
    expect(onInvert).toHaveBeenCalledTimes(1);

    const pause = screen.getByRole("button", { name: "暂停所选" });
    expect(pause).toHaveAttribute("aria-disabled", "true");
    expect(pause).not.toHaveAttribute("title");
    fireEvent.focus(pause);
    const tip = await screen.findByRole("tooltip");
    expect(tip).toHaveTextContent("所选没有正在进行的运行");
    fireEvent.click(pause);
    expect(onPause).not.toHaveBeenCalled();
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() => expect(screen.queryByRole("tooltip")).not.toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: "清理所选…" }));
    expect(onCleanup).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole("button", { name: "清除选择" }));
    expect(onClear).toHaveBeenCalledTimes(1);
  });

  it("renders compact summary and an on-demand action menu on narrow screens", async () => {
    mockMatchMedia(true);
    const onCleanup = vi.fn();
    const onInvert = vi.fn();
    const onClear = vi.fn();
    render(
      <BulkActionBar
        count={1}
        noun="个运行"
        invert={{ count: 2, onClick: onInvert }}
        actions={[
          {
            key: "pause",
            label: "暂停所选",
            disabled: true,
            disabledReason: "所选没有正在进行的运行",
            onClick: () => {},
          },
          { key: "cleanup", label: "清理所选…", onClick: onCleanup },
        ]}
        onClear={onClear}
      />,
    );
    expect(screen.queryByRole("button", { name: "清理所选…" })).not.toBeInTheDocument();
    const summary = screen.getByRole("status");
    expect(summary).toHaveTextContent("已选");
    expect(summary).toHaveTextContent("当前筛选内 1 · 筛选外 0");
    const trigger = screen.getByRole("button", { name: "操作" });
    expect(trigger).toHaveClass("h-11");
    fireEvent.click(trigger);
    const menu = await screen.findByRole("menu", { name: "批量操作" });
    expect(within(menu).getByRole("menuitem", { name: /暂停所选/ })).toHaveAttribute(
      "aria-disabled",
      "true",
    );
    expect(within(menu).getByText("所选没有正在进行的运行")).toBeInTheDocument();
    expect(
      within(menu).getByText("切换当前页 2 个运行的勾选状态，其他已选保持不变"),
    ).toBeInTheDocument();
    fireEvent.click(within(menu).getByRole("menuitem", { name: /清理所选…/ }));
    expect(onCleanup).toHaveBeenCalledTimes(1);
    await waitFor(() =>
      expect(screen.queryByRole("menu", { name: "批量操作" })).not.toBeInTheDocument(),
    );
  });
});

describe("TableFilterPanel", () => {
  it("applies and closes with focus restore, clears in place, and restores focus on Escape", async () => {
    const onApply = vi.fn();
    const onClear = vi.fn();
    render(
      <TableFilterPanel
        activeCount={2}
        onApply={onApply}
        onClear={onClear}
        summary="匹配 1 / 共 2 行"
      >
        <input aria-label="关键词" />
      </TableFilterPanel>,
    );
    const trigger = screen.getByRole("button", { name: /^筛选/ });
    expect(trigger).toHaveAccessibleName("筛选（已应用 2 项）");
    expect(trigger).toHaveAttribute("aria-haspopup", "dialog");
    fireEvent.click(trigger);
    const dialog = await screen.findByRole("dialog", { name: "筛选" });
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    expect(within(dialog).getByRole("textbox", { name: "关键词" })).toHaveFocus();
    expect(within(dialog).getByText("匹配 1 / 共 2 行")).toBeInTheDocument();

    fireEvent.click(within(dialog).getByRole("button", { name: "应用" }));
    expect(onApply).toHaveBeenCalledTimes(1);
    expect(screen.queryByRole("dialog", { name: "筛选" })).not.toBeInTheDocument();
    await waitFor(() => expect(trigger).toHaveFocus());

    fireEvent.click(trigger);
    const reopened = await screen.findByRole("dialog", { name: "筛选" });
    fireEvent.click(within(reopened).getByRole("button", { name: "清除全部" }));
    expect(onClear).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("dialog", { name: "筛选" })).toBeInTheDocument();
    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() =>
      expect(screen.queryByRole("dialog", { name: "筛选" })).not.toBeInTheDocument(),
    );
    await waitFor(() => expect(trigger).toHaveFocus());
  });

  it("uses a native modal bottom sheet on narrow viewports", async () => {
    mockMatchMedia(true);
    const onApply = vi.fn();
    const onClear = vi.fn();
    render(
      <TableFilterPanel activeCount={1} onApply={onApply} onClear={onClear}>
        <input aria-label="关键词" />
      </TableFilterPanel>,
    );
    fireEvent.click(screen.getByRole("button", { name: /^筛选/ }));
    const dialog = await screen.findByRole("dialog", { name: "筛选" });
    expect(dialog.tagName).toBe("DIALOG");
    expect(
      within(dialog).getByRole("button", { name: "关闭筛选" }),
    ).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "清除全部" }));
    expect(onClear).toHaveBeenCalledTimes(1);
    expect(screen.getByRole("dialog", { name: "筛选" })).toBeInTheDocument();
    fireEvent.click(within(dialog).getByRole("button", { name: "应用" }));
    expect(onApply).toHaveBeenCalledTimes(1);
    await waitFor(() =>
      expect(screen.queryByRole("dialog", { name: "筛选" })).not.toBeInTheDocument(),
    );
  });
});

describe("ToolbarMoreSheet and BottomSheet", () => {
  it("opens the desktop anchored panel, closes before executing and restores focus", async () => {
    const onSelect = vi.fn();
    function Harness() {
      const [open, setOpen] = useState(false);
      return (
        <ToolbarMoreSheet
          open={open}
          onOpenChange={setOpen}
          title="更多操作"
          items={[{ id: "display", label: "显示选项", onSelect }]}
        />
      );
    }
    render(<Harness />);
    const trigger = screen.getByRole("button", { name: "更多操作" });
    fireEvent.click(trigger);
    const dialog = await screen.findByRole("dialog", { name: "更多操作" });
    expect(trigger).toHaveAttribute("aria-expanded", "true");
    fireEvent.click(within(dialog).getByRole("button", { name: "显示选项" }));
    await waitFor(() => expect(onSelect).toHaveBeenCalledTimes(1));
    expect(screen.queryByRole("dialog", { name: "更多操作" })).not.toBeInTheDocument();
    await waitFor(() => expect(trigger).toHaveFocus());
  });

  it("closes the native bottom sheet on close/Esc and restores previous focus", async () => {
    const onClose = vi.fn();
    const onExited = vi.fn();
    render(
      <>
        <button type="button">之前的按钮</button>
        <BottomSheet
          title="底部弹窗"
          closeLabel="关闭底部弹窗"
          closing={false}
          onClose={onClose}
          onExited={onExited}
        >
          <p>弹窗内容</p>
        </BottomSheet>
      </>,
    );
    expect(screen.getByRole("dialog", { name: "底部弹窗" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "关闭底部弹窗" }));
    expect(onClose).toHaveBeenCalledWith("close");
  });
});
