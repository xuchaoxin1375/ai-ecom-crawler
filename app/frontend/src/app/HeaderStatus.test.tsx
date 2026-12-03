import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { SystemMetrics } from "../lib/api";
import { renderPage } from "../test/renderPage";
import { HeaderResourceStatus, HeaderUptimeStatus } from "./HeaderStatus";

function metrics(overrides: Partial<SystemMetrics> = {}): SystemMetrics {
  return {
    status: "ok",
    started_at: "2026-12-03T00:00:00Z",
    uptime_seconds: 3720,
    resources: {
      available: true,
      cpu_percent: 18.4,
      cpu_count: 8,
      cpu_window_ms: 5000,
      memory_used_bytes: 8 * 1024 * 1024 * 1024,
      memory_total_bytes: 16 * 1024 * 1024 * 1024,
      memory_percent: 50,
      process_rss_bytes: 256 * 1024 * 1024,
      sampled_at: "2026-12-03T01:02:05Z",
    },
    storage: {
      db_bytes: 12 * 1024 * 1024,
      disk_total_bytes: 500 * 1024 * 1024 * 1024,
      disk_used_bytes: 200 * 1024 * 1024 * 1024,
      disk_free_bytes: 300 * 1024 * 1024 * 1024,
      disk_path: "C:\\",
    },
    history: {
      window_seconds: 300,
      sample_interval_seconds: 5,
      disk_sample_interval_seconds: 30,
      points: [],
    },
    ...overrides,
  };
}

function stubMetrics(data: SystemMetrics) {
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => Response.json(data)),
  );
}

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("header status", () => {
  it("shows uptime and all three resources", async () => {
    stubMetrics(metrics());
    renderPage(
      "/",
      "/",
      <>
        <HeaderUptimeStatus />
        <HeaderResourceStatus />
      </>,
    );

    expect(await screen.findByLabelText(/本次服务已运行 1 小时 2 分/)).toBeVisible();
    const resource = screen.getByRole("link", {
      name: /系统资源：CPU 18% · 内存 50% · 磁盘 40%/,
    });
    expect(resource).toHaveAttribute("href", "/settings/runtime");
    expect(resource).toHaveAttribute(
      "title",
      "CPU 18% · 内存 50% · 磁盘 40%（剩余 300 GB）",
    );
  });

  it("hides resources when the sampler is unavailable", async () => {
    stubMetrics(
      metrics({
        resources: {
          available: false,
          cpu_percent: null,
          cpu_count: null,
          cpu_window_ms: null,
          memory_used_bytes: null,
          memory_total_bytes: null,
          memory_percent: null,
          process_rss_bytes: null,
          sampled_at: null,
        },
      }),
    );
    renderPage(
      "/",
      "/",
      <>
        <HeaderUptimeStatus />
        <HeaderResourceStatus />
      </>,
    );

    expect(await screen.findByLabelText(/本次服务已运行/)).toBeVisible();
    expect(screen.queryByRole("link", { name: /系统资源/ })).not.toBeInTheDocument();
  });
});
