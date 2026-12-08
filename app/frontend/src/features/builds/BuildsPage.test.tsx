import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { BuildStatus } from "../../lib/api";
import { renderPage } from "../../test/renderPage";
import { BuildsPage, buildPrimaryControl } from "./BuildsPage";

function makeBuild(
  buildId: string,
  state: string,
  overrides: Partial<BuildStatus> = {},
): BuildStatus {
  return {
    build_id: buildId,
    site_key: `${buildId}.test`,
    state,
    outcome: null,
    mode: "build",
    workspace: null,
    session_id: null,
    model: null,
    proxy: null,
    proxy_configured: false,
    error: null,
    rule: null,
    created_at: "2026-12-08T09:00:00Z",
    updated_at: "2026-12-08T10:00:00Z",
    started_at: null,
    finished_at: null,
    elapsed_seconds: null,
    events: [],
    pending_permissions: [],
    pending_dependencies: [],
    trace_available: false,
    reasoning_capture_enabled: false,
    reasoning_live: false,
    reasoning_retained: false,
    ...overrides,
  } as BuildStatus;
}

function installFetch(builds: BuildStatus[]) {
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const parsed = new URL(String(url), "http://127.0.0.1:8765");
    const path = parsed.pathname;
    if (path === "/api/builds" && (!init?.method || init.method === "GET")) {
      return Response.json({ builds });
    }
    if (path === "/api/builds/bulk/control" && init?.method === "POST") {
      const body = JSON.parse(String(init.body)) as {
        action: "pause" | "resume" | "cancel" | "stop";
        build_ids: string[];
      };
      const items = body.build_ids.map((buildId) => ({
        build_id: buildId,
        ok: true,
        state:
          body.action === "pause"
            ? "PAUSED"
            : body.action === "resume"
              ? "RUNNING"
              : body.action === "stop"
                ? "FINISHED"
                : "CANCELLED",
        outcome: body.action === "stop" ? "interrupted" : null,
        updated_at: "2026-12-08T10:05:00Z",
      }));
      return Response.json({
        action: body.action,
        items,
        succeeded: items.length,
        skipped: 0,
        failed: 0,
      });
    }
    if (path.endsWith("/stop") && init?.method === "POST") {
      return Response.json({
        accepted: true,
        build: { state: "FINISHED", outcome: "interrupted" },
      });
    }
    throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function bodyOf(call: unknown[]): Record<string, unknown> {
  return JSON.parse(String((call[1] as RequestInit | undefined)?.body ?? "{}"));
}

describe("builds page controls", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("maps build states to the same primary control as the detail page", () => {
    expect(buildPrimaryControl("QUEUED")).toBe("cancel");
    expect(buildPrimaryControl("CREATED")).toBe("cancel");
    expect(buildPrimaryControl("RUNNING")).toBe("pause");
    expect(buildPrimaryControl("PAUSED")).toBe("resume");
    expect(buildPrimaryControl("PAUSING")).toBeNull();
    expect(buildPrimaryControl("VALIDATING")).toBeNull();
    expect(buildPrimaryControl("FINISHED")).toBeNull();
  });

  it("shows row controls for active builds only", async () => {
    installFetch([
      makeBuild("build-run", "RUNNING"),
      makeBuild("build-queued", "QUEUED"),
      makeBuild("build-paused", "PAUSED"),
      makeBuild("build-validating", "VALIDATING"),
    ]);
    renderPage("/builds", "/builds", <BuildsPage />);

    expect(await screen.findByLabelText("暂停构建")).toBeVisible();
    expect(screen.getByLabelText("取消排队")).toBeVisible();
    expect(screen.getByLabelText("继续构建")).toBeVisible();
    expect(screen.queryByLabelText("取消构建")).not.toBeInTheDocument();
  });

  it("bulk pauses only running builds and reports the result", async () => {
    const fetchMock = installFetch([
      makeBuild("build-run", "RUNNING"),
      makeBuild("build-queued", "QUEUED"),
      makeBuild("build-paused", "PAUSED"),
    ]);
    renderPage("/builds", "/builds", <BuildsPage />);

    fireEvent.click(await screen.findByLabelText("选择构建 build-run"));
    fireEvent.click(screen.getByLabelText("选择构建 build-queued"));
    fireEvent.click(screen.getByLabelText("选择构建 build-paused"));

    const bar = screen.getByRole("region", { name: "批量操作" });
    expect(bar).toHaveTextContent("已选 3 个构建");
    expect(within(bar).getByRole("button", { name: "暂停（1）" })).toBeVisible();
    expect(within(bar).getByRole("button", { name: "继续（1）" })).toBeVisible();
    expect(within(bar).getByRole("button", { name: "取消（3）" })).toBeVisible();

    fireEvent.click(within(bar).getByRole("button", { name: "暂停（1）" }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(([url]) =>
        String(url).includes("/api/builds/bulk/control"),
      );
      expect(call).toBeTruthy();
      expect(bodyOf(call!)).toEqual({
        action: "pause",
        build_ids: ["build-run"],
      });
    });
    expect(await screen.findByText("批量暂停已完成")).toBeVisible();
  });

  it("stops the running turn without cancelling the build", async () => {
    const fetchMock = installFetch([
      makeBuild("build-run", "RUNNING"),
      makeBuild("build-paused", "PAUSED"),
    ]);
    renderPage("/builds", "/builds", <BuildsPage />);

    fireEvent.click(await screen.findByLabelText("选择构建 build-run"));
    fireEvent.click(screen.getByLabelText("选择构建 build-paused"));

    const bar = screen.getByRole("region", { name: "批量操作" });
    fireEvent.click(within(bar).getByRole("button", { name: "停止本轮（2）" }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(([url]) =>
        String(url).includes("/api/builds/bulk/control"),
      );
      expect(call).toBeTruthy();
      expect(bodyOf(call!)).toEqual({
        action: "stop",
        build_ids: ["build-run", "build-paused"],
      });
    });
    expect(await screen.findByText("批量停止本轮已完成")).toBeVisible();
  });

  it("confirms before cancelling selected builds", async () => {
    const fetchMock = installFetch([
      makeBuild("build-run", "RUNNING"),
      makeBuild("build-queued", "QUEUED"),
    ]);
    renderPage("/builds", "/builds", <BuildsPage />);

    fireEvent.click(await screen.findByLabelText("选择构建 build-run"));
    fireEvent.click(screen.getByLabelText("选择构建 build-queued"));

    const bar = screen.getByRole("region", { name: "批量操作" });
    fireEvent.click(within(bar).getByRole("button", { name: "取消（2）" }));

    expect(await screen.findByText("取消所选 2 个构建？")).toBeVisible();
    expect(
      fetchMock.mock.calls.some(([url]) =>
        String(url).includes("/api/builds/bulk/control"),
      ),
    ).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: "确认取消 2 个构建" }));

    await waitFor(() => {
      const call = fetchMock.mock.calls.find(([url]) =>
        String(url).includes("/api/builds/bulk/control"),
      );
      expect(call).toBeTruthy();
      expect(bodyOf(call!)).toEqual({
        action: "cancel",
        build_ids: ["build-run", "build-queued"],
      });
    });
  });
});
