import { act, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { MemoryRouter } from "react-router-dom";
import { SidebarNav } from "./SidebarNav";

function renderNav(path: string, expanded = true, allowHoverBranches = false) {
  return render(
    <MemoryRouter initialEntries={[path]}>
      <SidebarNav
        expanded={expanded}
        idPrefix="test"
        allowHoverBranches={allowHoverBranches}
        onNavigate={() => undefined}
      />
    </MemoryRouter>,
  );
}

beforeEach(() => {
  localStorage.clear();
});

afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  localStorage.clear();
});

describe("sidebar settings branch", () => {
  it("opens the branch that owns the current settings page", () => {
    renderNav("/settings/data");

    const toggle = screen.getByRole("button", { name: /系统设置/ });
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("link", { name: "数据与环境" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("toggles and persists the branch on click", () => {
    renderNav("/workbench");

    const toggle = screen.getByRole("button", { name: /系统设置/ });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("link", { name: "设置总览" })).toBeNull();

    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("link", { name: "设置总览" })).toBeVisible();
    expect(
      JSON.parse(String(localStorage.getItem("ecom.sidebar.branches"))),
    ).toMatchObject({ settings: true });

    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "false");
  });

  it("supports keyboard disclosure on the active settings page", () => {
    renderNav("/settings/access");

    const toggle = screen.getByRole("button", { name: /系统设置/ });
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    fireEvent.keyDown(toggle, { key: "ArrowLeft" });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    fireEvent.keyDown(toggle, { key: "ArrowRight" });
    expect(toggle).toHaveAttribute("aria-expanded", "true");
  });

  it("previews a collapsed branch on hover and retires it after leaving", () => {
    vi.useFakeTimers();
    vi.stubGlobal(
      "matchMedia",
      vi.fn().mockReturnValue({
        matches: true,
        media: "(hover: hover) and (pointer: fine)",
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
      }),
    );
    renderNav("/workbench", true, true);

    const toggle = screen.getByRole("button", { name: /系统设置/ });
    const nav = screen.getByRole("navigation", { name: "主导航" });
    expect(screen.queryByRole("link", { name: "设置总览" })).toBeNull();

    fireEvent.pointerOver(toggle);
    act(() => vi.advanceTimersByTime(140));
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("link", { name: "设置总览" })).toBeVisible();

    fireEvent.pointerLeave(nav);
    act(() => vi.advanceTimersByTime(150));
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("link", { name: "设置总览" })).toBeNull();
  });

  it("hides the submenu when the sidebar is a rail", () => {
    renderNav("/settings/runtime", false);

    const toggle = screen.getByRole("button", { name: /系统设置/ });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("link", { name: "设置总览" })).toBeNull();
  });

  it("opens the model branch that owns the current page", () => {
    renderNav("/models");

    const toggle = screen.getByRole("button", { name: /模型配置/ });
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("link", { name: "模型池" })).toHaveAttribute(
      "aria-current",
      "page",
    );
    expect(screen.getByRole("link", { name: "订阅用量" })).toBeVisible();
  });

  it("marks the subscription page and keeps the model branch open", () => {
    renderNav("/models/subscriptions");

    expect(screen.getByRole("button", { name: /模型配置/ })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
    expect(screen.getByRole("link", { name: "订阅用量" })).toHaveAttribute(
      "aria-current",
      "page",
    );
  });

  it("toggles and persists the model branch on click", () => {
    renderNav("/workbench");

    const toggle = screen.getByRole("button", { name: /模型配置/ });
    expect(toggle).toHaveAttribute("aria-expanded", "false");
    expect(screen.queryByRole("link", { name: "订阅用量" })).toBeNull();

    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "true");
    expect(screen.getByRole("link", { name: "订阅用量" })).toBeVisible();
    expect(
      JSON.parse(String(localStorage.getItem("ecom.sidebar.branches"))),
    ).toMatchObject({ models: true });

    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute("aria-expanded", "false");
  });
});
