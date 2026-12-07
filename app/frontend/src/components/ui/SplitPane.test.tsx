import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";

import { SplitPane } from "./SplitPane";

function renderPane() {
  return render(
    <SplitPane
      storageKey="test-split"
      aside={<div>侧栏</div>}
      asideLabel="调整测试侧栏"
      defaultWidth={240}
      minWidth={160}
      maxWidth={360}
      minMainWidth={0}
    >
      <div>主内容</div>
    </SplitPane>,
  );
}

describe("SplitPane", () => {
  beforeEach(() => {
    localStorage.clear();
  });

  it("exposes the separator values and supports keyboard resizing", () => {
    renderPane();
    const separator = screen.getByRole("separator", {
      name: "调整测试侧栏",
    });
    expect(separator).toHaveAttribute("aria-valuenow", "240");
    expect(separator).toHaveAttribute("aria-valuemin", "160");
    expect(separator).toHaveAttribute("aria-valuemax", "360");

    fireEvent.keyDown(separator, { key: "ArrowRight" });
    expect(separator).toHaveAttribute("aria-valuenow", "248");
    expect(localStorage.getItem("ecom.split.test-split.width.v1")).toBe("248");

    fireEvent.keyDown(separator, { key: "Home" });
    expect(separator).toHaveAttribute("aria-valuenow", "160");
    fireEvent.keyDown(separator, { key: "End" });
    expect(separator).toHaveAttribute("aria-valuenow", "360");
    fireEvent.keyDown(separator, { key: "Enter" });
    expect(separator).toHaveAttribute("aria-valuenow", "240");
  });

  it("supports pointer dragging and resets on double click", () => {
    renderPane();
    const separator = screen.getByRole("separator", {
      name: "调整测试侧栏",
    });

    fireEvent.pointerDown(separator, { button: 0, clientX: 200 });
    fireEvent.pointerMove(separator, { clientX: 220 });
    fireEvent.pointerUp(separator, { clientX: 220 });
    expect(separator).toHaveAttribute("aria-valuenow", "260");

    fireEvent.doubleClick(separator);
    expect(separator).toHaveAttribute("aria-valuenow", "240");
  });
});
