import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import {
  getHealth,
  getPreviewSettings,
  getSystemInfo,
  getSystemMetrics,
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
  };
});

function renderShell() {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  });
  return render(
    <QueryClientProvider client={client}>
      <MemoryRouter initialEntries={["/workbench"]}>
        <Routes>
          <Route path="/" element={<AppShell />}>
            <Route path="workbench" element={<p>工作台内容</p>} />
          </Route>
        </Routes>
      </MemoryRouter>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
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
