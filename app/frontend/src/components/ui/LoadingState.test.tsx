import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import { LoadingState } from "./LoadingState";

describe("LoadingState", () => {
  it("announces the wait and renders a spinner", () => {
    render(
      <LoadingState
        label="正在发现本机实例"
        description="扫描进程、配置目录和手动 controller"
      />,
    );

    const status = screen.getByRole("status");
    expect(status).toHaveTextContent("正在发现本机实例");
    expect(status).toHaveTextContent("扫描进程、配置目录和手动 controller");
    expect(status).toHaveAttribute("aria-busy", "true");
    expect(status.querySelector(".animate-spin")).not.toBeNull();
  });
});
