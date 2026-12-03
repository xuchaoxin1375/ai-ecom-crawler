import { screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { SystemInfo } from "../lib/api";
import { getSystemInfo } from "../lib/api";
import { renderPage } from "../test/renderPage";
import { HeaderAgentStatus } from "./HeaderStatus";

vi.mock("../lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/api")>();
  return {
    ...actual,
    getSystemInfo: vi.fn(),
  };
});

function systemWithWork(overrides: Partial<SystemInfo["work"]> = {}): SystemInfo {
  return {
    work: {
      tasks_total: 0,
      tasks_active: 0,
      tasks_queued: 0,
      tasks_paused: 0,
      tasks_by_state: {},
      builds_active: 0,
      builds_queued: 0,
      ...overrides,
    },
  } as SystemInfo;
}

afterEach(() => {
  vi.clearAllMocks();
});

describe("header agent status", () => {
  it("summarizes running and queued runs", async () => {
    vi.mocked(getSystemInfo).mockResolvedValue(
      systemWithWork({ tasks_active: 2, tasks_queued: 1 }),
    );
    renderPage("/", "/", <HeaderAgentStatus />);

    const link = await screen.findByRole("link", {
      name: /Agent 运行中 2，排队 1/,
    });
    expect(link).toHaveAttribute("href", "/tasks?state=RUNNING");
    expect(link).toHaveTextContent("运行中 2");
    expect(link).toHaveTextContent("排队 1");
  });

  it("shows idle and links to all runs", async () => {
    vi.mocked(getSystemInfo).mockResolvedValue(systemWithWork());
    renderPage("/", "/", <HeaderAgentStatus />);

    const link = await screen.findByRole("link", { name: /Agent 空闲/ });
    expect(link).toHaveAttribute("href", "/tasks");
  });

  it("shows queued runs when nothing is active", async () => {
    vi.mocked(getSystemInfo).mockResolvedValue(systemWithWork({ tasks_queued: 3 }));
    renderPage("/", "/", <HeaderAgentStatus />);

    const link = await screen.findByRole("link", { name: /Agent 排队 3/ });
    expect(link).toHaveAttribute("href", "/tasks?state=QUEUED");
  });

  it("shows paused runs when nothing is active or queued", async () => {
    vi.mocked(getSystemInfo).mockResolvedValue(systemWithWork({ tasks_paused: 1 }));
    renderPage("/", "/", <HeaderAgentStatus />);

    const link = await screen.findByRole("link", { name: /Agent 暂停 1/ });
    expect(link).toHaveAttribute("href", "/tasks?state=PAUSED");
  });
});
