import { fireEvent, render, screen } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";

import type { SystemResourceHistory } from "../../lib/api";
import { ResourceHistoryChart } from "./ResourceHistoryChart";

function history(cpu = 15): SystemResourceHistory {
  return {
    window_seconds: 300,
    sample_interval_seconds: 5,
    disk_sample_interval_seconds: 30,
    points: [
      {
        sampled_at: "2026-12-03T00:00:00Z",
        cpu_percent: 10,
        memory_percent: 40,
        disk_percent: 55,
      },
      {
        sampled_at: "2026-12-03T00:02:30Z",
        cpu_percent: 20,
        memory_percent: 45,
        disk_percent: 55,
      },
      {
        sampled_at: "2026-12-03T00:05:00Z",
        cpu_percent: cpu,
        memory_percent: 42,
        disk_percent: 55,
      },
    ],
  };
}

beforeEach(() => {
  localStorage.clear();
});

describe("ResourceHistoryChart", () => {
  it("renders the reference-style controls, time range and chart placeholder", () => {
    render(<ResourceHistoryChart history={history()} />);

    expect(screen.getByRole("heading", { name: "最近 5 分钟负载" })).toBeVisible();
    expect(screen.getByText(/窗口 5 分钟 · 每 5 秒采样 · 当前 3 点/)).toBeVisible();
    expect(screen.getByRole("button", { name: "暂停" })).toBeVisible();
    expect(screen.getByRole("button", { name: "使用曲线" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getByRole("button", { name: "使用折线" })).toHaveAttribute(
      "aria-pressed",
      "false",
    );
    expect(screen.getByRole("checkbox", { name: "节点" })).not.toBeChecked();
    expect(screen.getByRole("checkbox", { name: "动画" })).toBeChecked();
    expect(screen.getByRole("slider", { name: "线宽" })).toHaveValue("2");
    expect(screen.getByTestId("resource-chart-placeholder")).toBeVisible();
    expect(screen.getByText(/时间区间/)).toBeVisible();
    expect(screen.getByText(/当前 3 \/ 3 点/)).toBeVisible();
  });

  it("toggles a series and the batch visibility controls from the same state", () => {
    render(<ResourceHistoryChart history={history()} />);
    const cpu = screen.getByRole("button", {
      name: "CPU 当前 15%，隐藏该系列",
    });

    fireEvent.click(cpu);

    expect(cpu).toHaveAttribute("aria-pressed", "false");
    expect(screen.getByText("显示 2 项")).toBeVisible();
    expect(screen.getByRole("button", { name: "全部显示" })).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "全部显示" }));
    expect(screen.getByText("显示 3 项")).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "反选" }));
    expect(screen.getByText("已隐藏全部系列")).toBeVisible();

    fireEvent.click(screen.getByRole("button", { name: "反选" }));
    expect(screen.getByText("显示 3 项")).toBeVisible();
  });

  it("switches curve style and node/animation settings", () => {
    render(<ResourceHistoryChart history={history()} />);

    fireEvent.click(screen.getByRole("button", { name: "使用折线" }));
    expect(screen.getByRole("button", { name: "使用折线" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );

    fireEvent.click(screen.getByRole("checkbox", { name: "节点" }));
    expect(screen.getByRole("checkbox", { name: "节点" })).toBeChecked();

    fireEvent.click(screen.getByRole("checkbox", { name: "动画" }));
    expect(screen.getByRole("checkbox", { name: "动画" })).not.toBeChecked();

    fireEvent.change(screen.getByRole("slider", { name: "线宽" }), {
      target: { value: "3" },
    });
    expect(screen.getByRole("slider", { name: "线宽" })).toHaveValue("3");
  });

  it("pauses the displayed window until explicitly resumed", () => {
    const { rerender } = render(<ResourceHistoryChart history={history(15)} />);

    fireEvent.click(screen.getByRole("button", { name: "暂停" }));
    expect(screen.getByText(/已暂停自动推进/)).toBeVisible();
    expect(screen.getAllByRole("button", { name: "继续" })).toHaveLength(2);

    rerender(<ResourceHistoryChart history={history(80)} />);

    expect(
      screen.getByRole("button", { name: "CPU 当前 15%，隐藏该系列" }),
    ).toBeVisible();

    fireEvent.click(screen.getAllByRole("button", { name: "继续" })[0]);
    expect(
      screen.getByRole("button", { name: "CPU 当前 80%，隐藏该系列" }),
    ).toBeVisible();
  });

  it("persists display preferences across remounts", () => {
    const { unmount } = render(<ResourceHistoryChart history={history()} />);
    fireEvent.click(screen.getByRole("button", { name: "使用折线" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "节点" }));
    unmount();

    render(<ResourceHistoryChart history={history()} />);
    expect(screen.getByRole("button", { name: "使用折线" })).toHaveAttribute(
      "aria-pressed",
      "true",
    );
    expect(screen.getByRole("checkbox", { name: "节点" })).toBeChecked();
  });

  it("explains when only one sample exists", () => {
    render(
      <ResourceHistoryChart
        history={{
          window_seconds: 300,
          sample_interval_seconds: 5,
          disk_sample_interval_seconds: 30,
          points: [
            {
              sampled_at: "2026-12-03T00:00:00Z",
              cpu_percent: 10,
              memory_percent: 40,
              disk_percent: 55,
            },
          ],
        }}
      />,
    );

    expect(
      screen.getByText("目前只有 1 个采样点，继续运行后才会形成趋势。"),
    ).toBeVisible();
  });

  it("shows an empty state until the first sample arrives", () => {
    render(
      <ResourceHistoryChart
        history={{
          window_seconds: 300,
          sample_interval_seconds: 5,
          disk_sample_interval_seconds: 30,
          points: [],
        }}
      />,
    );

    expect(
      screen.getByText("正在积累采样数据；服务启动并完成第一次采样后会显示曲线。"),
    ).toBeVisible();
    expect(screen.queryByTestId("resource-chart-placeholder")).not.toBeInTheDocument();
  });
});
