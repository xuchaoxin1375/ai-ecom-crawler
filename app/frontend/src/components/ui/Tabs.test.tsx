import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";

import { Tabs } from "./Tabs";

const items = [
  { key: "instances", label: "mihomo 实例" },
  { key: "pools", label: "代理池", count: 2 },
] as const;

describe("Tabs", () => {
  it("renders the selected tab and reports clicks", () => {
    const onChange = vi.fn();
    render(
      <Tabs
        items={items}
        value="instances"
        onChange={onChange}
        ariaLabel="代理页面视图"
      />,
    );

    const instances = screen.getByRole("tab", { name: "mihomo 实例" });
    const pools = screen.getByRole("tab", { name: /代理池/ });
    expect(instances).toHaveAttribute("aria-selected", "true");
    expect(instances).toHaveAttribute("tabindex", "0");
    expect(pools).toHaveAttribute("tabindex", "-1");

    fireEvent.click(pools);
    expect(onChange).toHaveBeenCalledWith("pools");
  });

  it("renders compact sm tabs for toolbars", () => {
    const onChange = vi.fn();
    render(
      <Tabs
        size="sm"
        items={items}
        value="instances"
        onChange={onChange}
        ariaLabel="运行明细类型"
      />,
    );

    const instances = screen.getByRole("tab", { name: "mihomo 实例" });
    expect(instances).toHaveClass("text-xs");
    expect(instances).toHaveClass("sm:py-1");

    fireEvent.click(screen.getByRole("tab", { name: /代理池/ }));
    expect(onChange).toHaveBeenCalledWith("pools");
  });

  it("supports arrow, Home and End navigation", () => {
    const onChange = vi.fn();
    render(
      <Tabs
        items={items}
        value="instances"
        onChange={onChange}
        ariaLabel="代理页面视图"
      />,
    );

    const instances = screen.getByRole("tab", { name: "mihomo 实例" });
    fireEvent.keyDown(instances, { key: "ArrowRight" });
    expect(onChange).toHaveBeenLastCalledWith("pools");
    fireEvent.keyDown(instances, { key: "End" });
    expect(onChange).toHaveBeenLastCalledWith("pools");
    fireEvent.keyDown(instances, { key: "Home" });
    expect(onChange).toHaveBeenLastCalledWith("instances");
    fireEvent.keyDown(instances, { key: "ArrowLeft" });
    expect(onChange).toHaveBeenLastCalledWith("pools");
  });
});
