import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { BuildDeletePreview, BuildStatus } from "../../lib/api";
import { renderPage } from "../../test/renderPage";
import { BuildsPage } from "./BuildsPage";

function makeBuild(buildId: string, state: string): BuildStatus {
  return {
    build_id: buildId,
    site_key: `${buildId}.test`,
    state,
    outcome: state === "FINISHED" ? "succeeded" : null,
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
    repair_limit: 0,
    repair_round: 0,
    repairs: [],
    continuations: [],
    archive: null,
    archive_stats: null,
    catalog: null,
  } as BuildStatus;
}

function preview(buildIds: string[]): BuildDeletePreview {
  return {
    requested: buildIds.length,
    items: buildIds.map((buildId) => ({
      build_id: buildId,
      site_key: `${buildId}.test`,
      state: "FINISHED",
      outcome: "succeeded",
      workspace_exists: true,
      bytes: 2048,
      files: 4,
      continuations: 0,
      rule_references: [],
      feedback_references: [],
      blockers: [],
      can_delete: true,
    })),
    missing: [],
    deletable_build_ids: buildIds,
    blocked_build_ids: [],
    blockers: [],
    can_delete: true,
    total_bytes: buildIds.length * 2048,
    total_files: buildIds.length * 4,
  };
}

function installFetch(builds: BuildStatus[]) {
  let current = [...builds];
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const parsed = new URL(String(url), "http://127.0.0.1:8765");
    const path = parsed.pathname;
    if (path === "/api/builds" && (!init?.method || init.method === "GET")) {
      return Response.json({ builds: current });
    }
    if (path === "/api/builds/delete-preview" && init?.method === "POST") {
      const body = JSON.parse(String(init.body)) as { build_ids: string[] };
      return Response.json(preview(body.build_ids));
    }
    if (path === "/api/builds/batch-delete" && init?.method === "POST") {
      const body = JSON.parse(String(init.body)) as { build_ids: string[] };
      current = current.filter((build) => !body.build_ids.includes(build.build_id));
      return Response.json({
        deleted: body.build_ids.length,
        build_ids: body.build_ids,
        bytes: 2048,
        files: 4,
        cleanup: { status: "DONE" },
      });
    }
    throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

describe("builds page deletion", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("deletes the selected build through preview and removes it from the list", async () => {
    const fetchMock = installFetch([
      makeBuild("build-done", "FINISHED"),
      makeBuild("build-other", "FINISHED"),
    ]);
    renderPage("/builds", "/builds", <BuildsPage />);

    fireEvent.click(await screen.findByLabelText("选择构建 build-done"));
    const bar = screen.getByRole("region", { name: "批量操作" });
    expect(within(bar).getByRole("button", { name: "停止本轮" })).toBeDisabled();
    fireEvent.click(within(bar).getByRole("button", { name: "删除所选…" }));

    const dialog = await screen.findByRole("dialog");
    expect(await within(dialog).findByText("build-done")).toBeVisible();
    const previewCall = fetchMock.mock.calls.find(([url]) =>
      String(url).includes("/api/builds/delete-preview"),
    );
    expect(previewCall).toBeTruthy();
    expect(JSON.parse(String((previewCall?.[1] as RequestInit).body))).toEqual({
      build_ids: ["build-done"],
    });

    fireEvent.click(
      screen.getByLabelText("我已了解构建记录、工作区文件和证据不可恢复。"),
    );
    fireEvent.click(screen.getByRole("button", { name: "永久删除 1 条" }));

    expect(await screen.findByText("已删除 1 条构建记录，释放 2.0 KB。")).toBeVisible();
    await waitFor(() => {
      expect(screen.queryByLabelText("选择构建 build-done")).not.toBeInTheDocument();
    });
    const deleteCall = fetchMock.mock.calls.find(([url]) =>
      String(url).includes("/api/builds/batch-delete"),
    );
    expect(JSON.parse(String((deleteCall?.[1] as RequestInit).body))).toEqual({
      build_ids: ["build-done"],
      request_id: expect.stringMatching(/^build-delete-/),
      accept_delete: true,
    });
  });
});
