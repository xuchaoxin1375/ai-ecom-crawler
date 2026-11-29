import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";
import type { TrashItem } from "../../lib/api";
import { renderPage } from "../../test/renderPage";
import { TrashPage } from "./TrashPage";

afterEach(() => vi.unstubAllGlobals());

function trashItem(overrides: Partial<TrashItem> = {}): TrashItem {
  return {
    trash_id: "tr-1",
    kind: "run",
    label: "fixture.example",
    status: "READY",
    bytes: 2048,
    process_bytes: 512,
    created_at: "2026-11-29T00:00:00Z",
    expires_at: "2026-12-06T00:00:00Z",
    restored_at: null,
    purged_at: null,
    error: null,
    summary: { task_id: "web-1" },
    ...overrides,
  };
}

function trashResponse(items: TrashItem[]) {
  return {
    items,
    bytes: items.reduce((total, item) => total + item.bytes, 0),
    failed_items: 0,
    failed_bytes: 0,
    next_expires_at: items[0]?.expires_at ?? null,
    settings: { retention_days: 7, quota_bytes: 20 * 1024 ** 3 },
    quota_exceeded: false,
  };
}

it("restores a trash item from the list", async () => {
  let items = [trashItem()];
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.split("?")[0];
    if (path === "/api/system") {
      return Response.json({ runtime: { read_only: false } });
    }
    if (path === "/api/trash" && (!init?.method || init.method === "GET")) {
      return Response.json(trashResponse(items));
    }
    if (path === "/api/trash/tr-1/restore" && init?.method === "POST") {
      items = [];
      return Response.json({ restored: true, item: null, warnings: [] });
    }
    throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);

  renderPage("*", "/", <TrashPage />);

  expect((await screen.findAllByText("fixture.example")).length).toBeGreaterThan(0);
  fireEvent.click(screen.getAllByRole("button", { name: "还原" })[0]);

  await screen.findByText("已还原「fixture.example」。");
  await waitFor(() =>
    expect(
      fetchMock.mock.calls.some(
        ([url, init]) =>
          String(url) === "/api/trash/tr-1/restore" && init?.method === "POST",
      ),
    ).toBe(true),
  );
});

it("saves retention settings and purges a single item", async () => {
  const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
    const path = url.split("?")[0];
    if (path === "/api/system") {
      return Response.json({ runtime: { read_only: false } });
    }
    if (path === "/api/trash" && (!init?.method || init.method === "GET")) {
      return Response.json(trashResponse([trashItem()]));
    }
    if (path === "/api/trash/settings" && init?.method === "PUT") {
      const body = JSON.parse(String(init.body));
      return Response.json({
        ...trashResponse([]),
        settings: body,
      });
    }
    if (path === "/api/trash/tr-1/purge" && init?.method === "POST") {
      return Response.json({ purged: true, item: null });
    }
    throw new Error(`Unexpected request: ${init?.method ?? "GET"} ${url}`);
  });
  vi.stubGlobal("fetch", fetchMock);

  renderPage("*", "/", <TrashPage />);

  expect((await screen.findAllByText("fixture.example")).length).toBeGreaterThan(0);
  fireEvent.change(screen.getByLabelText("保留天数（1–90）"), {
    target: { value: "14" },
  });
  fireEvent.click(screen.getByRole("button", { name: "保存设置" }));
  await screen.findByText("回收站设置已保存。");
  const put = fetchMock.mock.calls.find(
    ([url, init]) => String(url) === "/api/trash/settings" && init?.method === "PUT",
  );
  expect(JSON.parse(String(put?.[1]?.body))).toMatchObject({
    retention_days: 14,
  });

  fireEvent.click(screen.getAllByRole("button", { name: "彻底删除" })[0]);
  const dialog = await screen.findByRole("dialog");
  fireEvent.change(within(dialog).getByLabelText("输入「彻底删除」以确认"), {
    target: { value: "彻底删除" },
  });
  fireEvent.click(within(dialog).getByRole("button", { name: "彻底删除" }));
  await waitFor(() =>
    expect(
      fetchMock.mock.calls.some(
        ([url, init]) =>
          String(url) === "/api/trash/tr-1/purge" && init?.method === "POST",
      ),
    ).toBe(true),
  );
});
