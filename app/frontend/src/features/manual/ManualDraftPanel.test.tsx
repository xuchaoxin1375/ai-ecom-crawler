import { fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Route } from "react-router-dom";
import type { ManualDraftSummary, WorkbenchTaskRuleRecord } from "../../lib/api";
import { renderPage } from "../../test/renderPage";
import { ManualDraftPanel } from "./ManualDraftPanel";

const date = "2026-12-29T08:00:00Z";

function draft(overrides: Partial<ManualDraftSummary> = {}): ManualDraftSummary {
  return {
    draft_id: "md-1",
    node_id: "n-1",
    rule_id: "task-n-1",
    base_version: "2026.12.20-1",
    revision: 2,
    created_at: date,
    updated_at: date,
    schema_version: "manual-v1",
    legacy: false,
    read_only: false,
    ...overrides,
  };
}

function version(
  overrides: Partial<WorkbenchTaskRuleRecord> = {},
): WorkbenchTaskRuleRecord {
  return {
    rule_id: "task-n-1",
    rule_version: "2026.12.29-1",
    sha256: "a".repeat(64),
    parent_version: null,
    status: "candidate",
    source_build_id: null,
    source_feedback_id: null,
    path: "task-n-1-2026.12.29-1.yaml",
    created_at: date,
    activated_at: null,
    activated_by: null,
    reviewed_by: null,
    reviewed_at: null,
    notes: "manual draft md-1 revision 2 trial mt-1",
    is_current: false,
    validation_status: null,
    ...overrides,
  };
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function stubPanelFetch(
  options: {
    enabled?: boolean;
    items?: ManualDraftSummary[];
    created?: ManualDraftSummary;
  } = {},
) {
  const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = typeof input === "string" ? input : input.toString();
    if (url.includes("/api/system/manual-settings")) {
      return json({ enabled: options.enabled ?? true });
    }
    if (url.includes("/api/tasks/n-1/manual-drafts") && init?.method === "POST") {
      return json(options.created ?? draft({ draft_id: "md-new" }), 201);
    }
    if (url.includes("/api/tasks/n-1/manual-drafts")) {
      return json({ items: options.items ?? [] });
    }
    throw new Error(`unexpected fetch: ${init?.method ?? "GET"} ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("ManualDraftPanel", () => {
  it("stays hidden while the feature switch is off", async () => {
    stubPanelFetch({ enabled: false });
    renderPage(
      "/workbench/tasks/:nodeId",
      { pathname: "/workbench/tasks/n-1", search: "?view=rules" },
      <ManualDraftPanel nodeId="n-1" readOnly={false} versions={[]} />,
    );
    await waitFor(() => {
      expect(
        (globalThis.fetch as unknown as ReturnType<typeof vi.fn>).mock.calls.length,
      ).toBeGreaterThan(0);
    });
    expect(screen.queryByRole("heading", { name: "通用采集" })).toBeNull();
  });

  it("shows an empty state and creates a draft then navigates to the editor", async () => {
    const fetchMock = stubPanelFetch();
    renderPage(
      "/workbench/tasks/:nodeId",
      { pathname: "/workbench/tasks/n-1", search: "?view=rules" },
      <ManualDraftPanel nodeId="n-1" readOnly={false} versions={[]} />,
      <Route path="/tasks/:nodeId/manual/:draftId" element={<div>编辑器页</div>} />,
    );
    expect(await screen.findByRole("heading", { name: "通用采集" })).toBeVisible();
    expect(await screen.findByText("还没有通用采集草稿")).toBeVisible();
    fireEvent.click(screen.getByRole("button", { name: "新建草稿" }));
    await waitFor(() => {
      expect(fetchMock).toHaveBeenCalledWith(
        "/api/tasks/n-1/manual-drafts",
        expect.objectContaining({ method: "POST" }),
      );
    });
    expect(await screen.findByText("编辑器页")).toBeVisible();
  });

  it("lists drafts with revision, candidate status and a continue link", async () => {
    stubPanelFetch({ items: [draft()] });
    renderPage(
      "/workbench/tasks/:nodeId",
      { pathname: "/workbench/tasks/n-1", search: "?view=rules" },
      <ManualDraftPanel nodeId="n-1" readOnly={false} versions={[version()]} />,
    );
    expect(await screen.findByText("md-1")).toBeVisible();
    expect(screen.getByText("r2")).toBeVisible();
    expect(screen.getByText("候选 2026.12.29-1")).toBeVisible();
    const link = screen.getByRole("link", { name: "继续编辑" });
    expect(link).toHaveAttribute("href", "/tasks/n-1/manual/md-1");
    expect(screen.getByRole("button", { name: "新建草稿" })).toBeVisible();
  });

  it("marks legacy drafts and disables creating in read-only mode", async () => {
    stubPanelFetch({ items: [draft({ legacy: true, read_only: true })] });
    renderPage(
      "/workbench/tasks/:nodeId",
      { pathname: "/workbench/tasks/n-1", search: "?view=rules" },
      <ManualDraftPanel nodeId="n-1" readOnly versions={[]} />,
    );
    expect(await screen.findByText("旧版草稿 · 只读")).toBeVisible();
    expect(screen.getByRole("link", { name: "查看旧草稿" })).toHaveAttribute(
      "href",
      "/tasks/n-1/manual/md-1",
    );
    expect(screen.getByRole("button", { name: "新建草稿" })).toBeDisabled();
  });
});
