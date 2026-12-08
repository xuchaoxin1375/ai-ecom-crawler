import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import type { BuildDeletePreview, BuildDeletePreviewItem } from "../../lib/api";
import { BuildDeleteDialog } from "./BuildDeleteDialog";

function item(
  buildId: string,
  overrides: Partial<BuildDeletePreviewItem> = {},
): BuildDeletePreviewItem {
  return {
    build_id: buildId,
    site_key: `${buildId}.test`,
    state: "FINISHED",
    outcome: "succeeded",
    workspace_exists: true,
    bytes: 1024,
    files: 2,
    continuations: 1,
    rule_references: [],
    feedback_references: [],
    blockers: [],
    can_delete: true,
    ...overrides,
  };
}

function preview(
  items: BuildDeletePreviewItem[],
  overrides: Partial<BuildDeletePreview> = {},
): BuildDeletePreview {
  const deletable = items
    .filter((entry) => entry.can_delete)
    .map((entry) => entry.build_id);
  const blocked = items
    .filter((entry) => !entry.can_delete)
    .map((entry) => entry.build_id);
  return {
    requested: items.length,
    items,
    missing: [],
    deletable_build_ids: deletable,
    blocked_build_ids: blocked,
    blockers: items.flatMap((entry) => entry.blockers),
    can_delete: deletable.length > 0 && blocked.length === 0,
    total_bytes: items.reduce((total, entry) => total + entry.bytes, 0),
    total_files: items.reduce((total, entry) => total + entry.files, 0),
    ...overrides,
  };
}

function installFetch(onDelete?: (body: Record<string, unknown>) => void) {
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const path = new URL(String(url), "http://127.0.0.1:8765").pathname;
    const body = JSON.parse(String(init?.body ?? "{}")) as {
      build_ids?: string[];
    };
    if (path === "/api/builds/delete-preview") {
      const ids = body.build_ids ?? [];
      if (ids.includes("build-blocked")) {
        return Response.json(
          preview([
            item("build-ok"),
            item("build-blocked", {
              can_delete: false,
              rule_references: [
                { rule_id: "example-rule", rule_version: "2026.12.08-1" },
              ],
              blockers: [
                {
                  build_id: "build-blocked",
                  code: "BUILD_REFERENCED_BY_RULE",
                  message: "被规则版本 example-rule@2026.12.08-1 引用",
                },
              ],
            }),
          ]),
        );
      }
      return Response.json(preview(ids.map((id) => item(id))));
    }
    if (path === "/api/builds/batch-delete") {
      onDelete?.(body);
      return Response.json({
        deleted: (body.build_ids ?? []).length,
        build_ids: body.build_ids ?? [],
        bytes: 1024,
        files: 2,
        cleanup: { status: "DONE" },
      });
    }
    throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);
  return fetchMock;
}

function renderDialog(
  buildIds: string[],
  onCompleted = vi.fn(),
  onOpenChange = vi.fn(),
) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, gcTime: Infinity } },
  });
  render(
    <QueryClientProvider client={client}>
      <BuildDeleteDialog
        open
        buildIds={buildIds}
        onOpenChange={onOpenChange}
        onCompleted={onCompleted}
      />
    </QueryClientProvider>,
  );
  return { onCompleted, onOpenChange };
}

describe("build delete dialog", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("requires the irreversible acknowledgement before deleting", async () => {
    const fetchMock = installFetch();
    const { onCompleted } = renderDialog(["build-ok"]);

    expect(await screen.findByText("build-ok")).toBeVisible();
    const confirm = screen.getByRole("button", { name: "永久删除 1 条" });
    expect(confirm).toBeDisabled();

    fireEvent.click(
      screen.getByLabelText("我已了解构建记录、工作区文件和证据不可恢复。"),
    );
    expect(confirm).toBeEnabled();
    fireEvent.click(confirm);

    await waitFor(() => {
      expect(onCompleted).toHaveBeenCalledWith(
        expect.objectContaining({ deleted: 1, build_ids: ["build-ok"] }),
      );
    });
    const call = fetchMock.mock.calls.find(([url]) =>
      String(url).includes("/api/builds/batch-delete"),
    );
    expect(call).toBeTruthy();
    expect(JSON.parse(String((call?.[1] as RequestInit).body))).toEqual({
      build_ids: ["build-ok"],
      request_id: expect.stringMatching(/^build-delete-/),
      accept_delete: true,
    });
  });

  it("shrinks to deletable rows when a reference blocks the batch", async () => {
    const fetchMock = installFetch();
    const { onCompleted } = renderDialog(["build-ok", "build-blocked"]);

    expect(
      await screen.findByText("被规则版本 example-rule@2026.12.08-1 引用"),
    ).toBeVisible();
    expect(screen.getByRole("button", { name: "永久删除 1 条" })).toBeDisabled();

    fireEvent.click(screen.getByRole("button", { name: "只删除可删除的 1 条" }));
    await waitFor(() => {
      const last = fetchMock.mock.calls
        .filter(([url]) => String(url).includes("/api/builds/delete-preview"))
        .at(-1);
      expect(JSON.parse(String((last?.[1] as RequestInit).body))).toEqual({
        build_ids: ["build-ok"],
      });
    });
    await waitFor(() => {
      expect(screen.queryByText("正在读取删除预检…")).not.toBeInTheDocument();
    });

    fireEvent.click(
      screen.getByLabelText("我已了解构建记录、工作区文件和证据不可恢复。"),
    );
    fireEvent.click(screen.getByRole("button", { name: "永久删除 1 条" }));

    await waitFor(() => {
      expect(onCompleted).toHaveBeenCalledWith(
        expect.objectContaining({ deleted: 1, build_ids: ["build-ok"] }),
      );
    });
  });

  it("shows a preview failure and keeps the dialog open", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => Response.json({ error: "boom" }, { status: 500 })),
    );
    const { onCompleted, onOpenChange } = renderDialog(["build-ok"]);

    expect(await screen.findByText("读取删除预检失败")).toBeVisible();
    expect(screen.getByRole("button", { name: "取消" })).toBeEnabled();
    fireEvent.click(screen.getByRole("button", { name: "取消" }));
    expect(onOpenChange).toHaveBeenCalledWith(false);
    expect(onCompleted).not.toHaveBeenCalled();
  });
});
