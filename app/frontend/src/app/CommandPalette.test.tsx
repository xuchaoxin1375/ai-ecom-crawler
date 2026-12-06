import { fireEvent, render, screen } from "@testing-library/react";
import axe from "axe-core";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { CommandPalette } from "./CommandPalette";
import type { AppCommand } from "./commands";

const commands: AppCommand[] = [
  {
    id: "page-workbench",
    label: "任务工作台",
    group: "页面",
    keywords: "工作台 workbench 首页",
    run: vi.fn(),
  },
  {
    id: "page-builds",
    label: "构建记录",
    group: "页面",
    keywords: "构建 builds",
    run: vi.fn(),
  },
  {
    id: "action-copy",
    label: "复制当前页链接",
    group: "操作",
    keywords: "复制 copy",
    run: vi.fn(),
  },
  {
    id: "action-logout",
    label: "退出登录",
    group: "操作",
    keywords: "退出 logout",
    tone: "danger",
    run: vi.fn(),
  },
];

function renderPalette(onOpenChange = vi.fn()) {
  return {
    onOpenChange,
    ...render(<CommandPalette open commands={commands} onOpenChange={onOpenChange} />),
  };
}

beforeEach(() => {
  vi.clearAllMocks();
});

describe("CommandPalette", () => {
  it("focuses the search input and lists grouped commands", () => {
    renderPalette();

    const input = screen.getByRole("combobox", { name: "搜索命令" });
    expect(input).toHaveFocus();
    expect(screen.getByRole("group", { name: "页面" })).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "操作" })).toBeInTheDocument();
    expect(screen.getAllByRole("option")).toHaveLength(4);
    expect(screen.getByRole("option", { name: /任务工作台/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );
  });

  it("filters by label and keyword and shows an empty state", () => {
    renderPalette();
    const input = screen.getByRole("combobox", { name: "搜索命令" });

    fireEvent.change(input, { target: { value: "构建" } });
    expect(screen.getAllByRole("option")).toHaveLength(1);
    expect(screen.getByRole("option", { name: /构建记录/ })).toBeInTheDocument();

    fireEvent.change(input, { target: { value: "workbench" } });
    expect(screen.getAllByRole("option")).toHaveLength(1);
    expect(screen.getByRole("option", { name: /任务工作台/ })).toBeInTheDocument();

    fireEvent.change(input, { target: { value: "不存在" } });
    expect(screen.queryAllByRole("option")).toHaveLength(0);
    expect(screen.getByRole("status")).toHaveTextContent("没有匹配的命令");
  });

  it("moves with arrows, wraps, and executes with Enter", () => {
    const { onOpenChange } = renderPalette();
    const input = screen.getByRole("combobox", { name: "搜索命令" });

    fireEvent.keyDown(input, { key: "ArrowDown" });
    const builds = screen.getByRole("option", { name: /构建记录/ });
    expect(builds).toHaveAttribute("aria-selected", "true");
    fireEvent.keyDown(input, { key: "ArrowUp" });
    expect(screen.getByRole("option", { name: /任务工作台/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    fireEvent.keyDown(input, { key: "ArrowUp" });
    expect(screen.getByRole("option", { name: /退出登录/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    fireEvent.keyDown(input, { key: "Enter" });

    expect(commands[3].run).toHaveBeenCalledTimes(1);
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it("supports Home and End and ignores Enter during IME composition", () => {
    renderPalette();
    const input = screen.getByRole("combobox", { name: "搜索命令" });

    fireEvent.keyDown(input, { key: "End" });
    expect(screen.getByRole("option", { name: /退出登录/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );
    fireEvent.keyDown(input, { key: "Home" });
    expect(screen.getByRole("option", { name: /任务工作台/ })).toHaveAttribute(
      "aria-selected",
      "true",
    );

    fireEvent.change(input, { target: { value: "复制" } });
    fireEvent.keyDown(input, { key: "Enter", isComposing: true });
    expect(commands[2].run).not.toHaveBeenCalled();
  });

  it("executes a clicked command and closes the palette", () => {
    const { onOpenChange } = renderPalette();
    fireEvent.click(screen.getByRole("option", { name: /构建记录/ }));
    expect(commands[1].run).toHaveBeenCalledTimes(1);
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it("closes on Escape", () => {
    const { onOpenChange } = renderPalette();
    fireEvent.keyDown(document, { key: "Escape" });
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });

  it("renders text-only command rows", () => {
    renderPalette();
    const option = screen.getByRole("option", { name: /任务工作台/ });
    expect(option.querySelector("svg")).toBeNull();
    expect(option).toHaveTextContent("任务工作台");
  });

  it("has no axe violations", async () => {
    renderPalette();
    const dialog = screen.getByRole("dialog", { name: "命令面板" });
    const results = await axe.run(dialog, {
      rules: { "color-contrast": { enabled: false } },
    });
    expect(results.violations).toEqual([]);
  });
});
