import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  getHealth,
  getPreviewSettings,
  getSystemInfo,
  getSystemMetrics,
  logout,
} from "../lib/api";
import { AppShell } from "./AppShell";

vi.mock("../lib/api", async (importOriginal) => {
  const actual = await importOriginal<typeof import("../lib/api")>();
  return {
    ...actual,
    getHealth: vi.fn(),
    getPreviewSettings: vi.fn(),
    getSystemInfo: vi.fn(),
    getSystemMetrics: vi.fn(),
    logout: vi.fn(),
  };
});

function LocationProbe() {
  const location = useLocation();
  return (
    <p data-testid="location">
      {location.pathname}
      {location.search}
    </p>
  );
}

const clipboardDescriptor = Object.getOwnPropertyDescriptor(navigator, "clipboard");

function renderShell() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/workbench"]}>
        <Routes>
          <Route path="/" element={<AppShell />}>
            <Route
              path="workbench"
              element={
                <>
                  <p>工作台内容</p>
                  <LocationProbe />
                </>
              }
            />
            <Route path="tasks" element={<p>运行记录内容</p>} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.stubGlobal(
    "matchMedia",
    vi.fn().mockImplementation((query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    })),
  );
  window.scrollTo = vi.fn();
  vi.mocked(getHealth).mockResolvedValue({} as never);
  vi.mocked(getSystemInfo).mockResolvedValue({
    server: { dev_no_auth_active: false, auth_required: false },
  } as never);
  vi.mocked(getPreviewSettings).mockResolvedValue({} as never);
  vi.mocked(getSystemMetrics).mockResolvedValue({
    uptime_seconds: 0,
    started_at: "2026-12-03T00:00:00Z",
    resources: { available: false },
  } as never);
});

afterEach(() => {
  if (clipboardDescriptor) {
    Object.defineProperty(navigator, "clipboard", clipboardDescriptor);
  } else {
    Reflect.deleteProperty(navigator, "clipboard");
  }
  vi.unstubAllGlobals();
});

describe("skip link", () => {
  it("focuses main without changing the route", () => {
    renderShell();

    const main = document.getElementById("main");
    expect(main).not.toBeNull();
    const skip = screen.getByRole("link", { name: "跳到主要内容" });

    fireEvent.click(skip);

    expect(main).toHaveFocus();
    expect(window.location.hash).toBe("");
  });
});

describe("command palette", () => {
  it("opens from the header button and filters commands", async () => {
    renderShell();

    fireEvent.click(screen.getByRole("button", { name: "打开命令面板" }));
    expect(await screen.findByRole("dialog", { name: "命令面板" })).toBeInTheDocument();
    const input = screen.getByRole("combobox", { name: "搜索命令" });
    expect(input).toHaveFocus();

    fireEvent.change(input, { target: { value: "构建" } });
    expect(screen.getByRole("option", { name: /构建记录/ })).toBeInTheDocument();
    expect(
      screen.queryByRole("option", { name: /任务工作台/ }),
    ).not.toBeInTheDocument();
  });

  it("opens with both shortcuts and resets the query on reopen", async () => {
    renderShell();

    fireEvent.keyDown(window, { key: "k", ctrlKey: true });
    const input = await screen.findByRole("combobox", { name: "搜索命令" });
    fireEvent.change(input, { target: { value: "设置" } });
    expect(input).toHaveValue("设置");

    fireEvent.keyDown(document, { key: "Escape" });
    await waitFor(() =>
      expect(
        screen.queryByRole("dialog", { name: "命令面板" }),
      ).not.toBeInTheDocument(),
    );

    fireEvent.keyDown(window, { key: "P", ctrlKey: true, shiftKey: true });
    expect(await screen.findByRole("dialog", { name: "命令面板" })).toBeInTheDocument();
    expect(screen.getByRole("combobox", { name: "搜索命令" })).toHaveValue("");
  });

  it("returns focus to the header trigger after closing", async () => {
    renderShell();
    const trigger = screen.getByRole("button", { name: "打开命令面板" });
    trigger.focus();
    fireEvent.click(trigger);
    await screen.findByRole("combobox", { name: "搜索命令" });

    fireEvent.keyDown(document, { key: "Escape" });

    await waitFor(() => expect(trigger).toHaveFocus());
  });

  it.each([
    ["data-state", { "data-state": "open" }],
    ["aria-modal", { "aria-modal": "true" }],
  ])("does not stack over an existing %s dialog", (_label, attributes) => {
    renderShell();
    const modal = document.createElement("div");
    modal.setAttribute("role", "dialog");
    for (const [name, value] of Object.entries(attributes)) {
      modal.setAttribute(name, value);
    }
    document.body.appendChild(modal);

    fireEvent.keyDown(window, { key: "k", ctrlKey: true });

    expect(screen.queryByRole("dialog", { name: "命令面板" })).not.toBeInTheDocument();
    modal.remove();
  });

  it("navigates to a page command", async () => {
    renderShell();
    fireEvent.click(screen.getByRole("button", { name: "打开命令面板" }));
    fireEvent.click(await screen.findByRole("option", { name: /Agent 运行记录/ }));
    expect(await screen.findByText("运行记录内容")).toBeInTheDocument();
    expect(screen.queryByRole("dialog", { name: "命令面板" })).not.toBeInTheDocument();
  });

  it("links new-task commands to the workbench dialog parameter", async () => {
    renderShell();
    fireEvent.click(screen.getByRole("button", { name: "打开命令面板" }));
    fireEvent.click(await screen.findByRole("option", { name: "新建任务" }));

    await waitFor(() =>
      expect(screen.getByTestId("location")).toHaveTextContent("/workbench?new=task"),
    );
  });

  it("hides create commands on read-only instances", async () => {
    vi.mocked(getSystemInfo).mockResolvedValue({
      server: { dev_no_auth_active: false, auth_required: false },
      runtime: { read_only: true },
    } as never);
    renderShell();

    fireEvent.click(screen.getByRole("button", { name: "打开命令面板" }));
    await screen.findByRole("option", { name: /回收站/ });
    await waitFor(() =>
      expect(
        screen.queryByRole("option", { name: "新建任务" }),
      ).not.toBeInTheDocument(),
    );
    expect(
      screen.queryByRole("option", { name: "批量创建任务" }),
    ).not.toBeInTheDocument();
  });

  it("copies the current link and shows a toast", async () => {
    const writeText = vi.fn().mockResolvedValue(undefined);
    Object.defineProperty(navigator, "clipboard", {
      configurable: true,
      value: { writeText },
    });
    renderShell();

    fireEvent.click(screen.getByRole("button", { name: "打开命令面板" }));
    fireEvent.click(await screen.findByRole("option", { name: "复制当前页链接" }));

    await waitFor(() => expect(writeText).toHaveBeenCalledWith(window.location.href));
    expect(await screen.findByText("已复制当前页链接")).toBeInTheDocument();
  });

  it("confirms logout before ending the session", async () => {
    vi.mocked(getSystemInfo).mockResolvedValue({
      server: {
        dev_no_auth_active: false,
        auth_required: true,
        token_configured: true,
      },
      runtime: { read_only: false },
    } as never);
    vi.mocked(logout).mockResolvedValue({} as never);
    const assign = vi.fn();
    vi.stubGlobal("location", { ...window.location, assign });
    renderShell();

    fireEvent.click(screen.getByRole("button", { name: "打开命令面板" }));
    fireEvent.click(await screen.findByRole("option", { name: "退出登录" }));

    const dialog = await screen.findByRole("dialog", { name: "退出登录？" });
    fireEvent.click(within(dialog).getByRole("button", { name: "退出登录" }));

    await waitFor(() => expect(logout).toHaveBeenCalledTimes(1));
    expect(assign).toHaveBeenCalledWith("/login");
  });
});

describe("header status", () => {
  it("keeps every status pill in the header when there is no layout", async () => {
    // jsdom 没有布局，收纳逻辑应保守地全部保留，保证内容可达。
    vi.mocked(getSystemInfo).mockResolvedValue({
      server: { dev_no_auth_active: true, auth_required: true },
      work: {
        tasks_total: 0,
        tasks_active: 0,
        tasks_queued: 0,
        tasks_paused: 1,
        tasks_by_state: {},
        builds_active: 0,
        builds_queued: 0,
      },
    } as never);
    vi.mocked(getSystemMetrics).mockResolvedValue({
      uptime_seconds: 120,
      started_at: "2026-12-03T00:00:00Z",
      resources: {
        available: true,
        cpu_percent: 12,
        memory_percent: 40,
        sampled_at: "2026-12-03T00:00:00Z",
      },
      storage: { disk_total_bytes: 100, disk_used_bytes: 50, disk_free_bytes: 50 },
    } as never);

    renderShell();

    // 测量行是 aria-hidden 的副本，真正可读的是带 data-header-item 的那份。
    const uptime = await screen.findAllByLabelText(/本次服务已运行 2 分/);
    expect(
      uptime.some((node) => node.closest("[data-header-item='uptime']") !== null),
    ).toBe(true);
    expect(screen.getByLabelText(/Agent 暂停 1/)).toBeVisible();
    expect(
      screen.getByLabelText(/系统资源：CPU 12% · 内存 40% · 磁盘 50%/),
    ).toBeVisible();
    expect(screen.getByLabelText(/开发免登录/)).toBeVisible();
    expect(
      screen.queryByRole("button", { name: "更多页眉状态" }),
    ).not.toBeInTheDocument();
  });
});
