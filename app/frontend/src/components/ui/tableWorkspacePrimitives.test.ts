import { createRef } from "react";
import { act, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { useCardDisplayMode } from "./useCardDisplayMode";
import { useColumnAutoFit } from "./useColumnAutoFit";
import { useRowSelection } from "./useRowSelection";
import { useViewMode } from "./useViewMode";
import { buildPaginationItems, clampPage, type PaginationItem } from "./pagination";
import { invertSelectionIds, summarizeSelection } from "./selection";
import { planToolbarOverflow } from "./toolbarOverflow";
import { resolveToolbarTier } from "./toolbarTier";
import {
  isListViewMode,
  readStoredListViewMode,
  resolveListViewMode,
  tableViewModeKey,
  writeStoredListViewMode,
} from "./viewMode";
import {
  isCardDisplayMode,
  readStoredCardDisplayMode,
  resolveCardDisplayMode,
  writeStoredCardDisplayMode,
} from "./cardDisplayMode";

function mockMatchMedia(matches: boolean) {
  const listeners = new Set<() => void>();
  const mql = {
    matches,
    addEventListener: (_: string, listener: () => void) => listeners.add(listener),
    removeEventListener: (_: string, listener: () => void) =>
      listeners.delete(listener),
    setMatches(next: boolean) {
      this.matches = next;
      for (const listener of listeners) listener();
    },
  };
  Object.defineProperty(window, "matchMedia", {
    configurable: true,
    writable: true,
    value: vi.fn(() => mql),
  });
  return mql;
}

afterEach(() => {
  vi.restoreAllMocks();
  delete (window as unknown as { matchMedia?: unknown }).matchMedia;
});

describe("pagination helpers", () => {
  it("clamps pages and builds compact page lists with first/last always present", () => {
    expect(clampPage(0, 5)).toBe(1);
    expect(clampPage(99, 5)).toBe(5);
    expect(clampPage(Number.NaN, 5)).toBe(1);
    expect(buildPaginationItems(1, 3)).toEqual<PaginationItem[]>([
      { type: "page", page: 1 },
      { type: "page", page: 2 },
      { type: "page", page: 3 },
    ]);
    const items = buildPaginationItems(6, 12);
    expect(items[0]).toEqual({ type: "page", page: 1 });
    expect(items[items.length - 1]).toEqual({ type: "page", page: 12 });
    expect(items.some((item) => item.type === "ellipsis")).toBe(true);
    expect(
      items.filter((item) => item.type === "page").map((item) => item.page),
    ).toContain(6);
  });
});

describe("selection helpers", () => {
  it("inverts only the provided ids and summarises filter boundaries", () => {
    expect([...invertSelectionIds(new Set(["x", "a"]), ["a", "b", "c"])]).toEqual([
      "x",
      "b",
      "c",
    ]);
    expect(summarizeSelection(new Set(["a", "b", "z"]), ["a", "b"])).toEqual({
      selected: 3,
      inFilter: 2,
      outsideFilter: 1,
    });
  });

  it("supports invertVisible without touching other pages", () => {
    const rows = [{ id: "a" }, { id: "b" }, { id: "c" }];
    const { result } = renderHook(() => useRowSelection(rows, (row) => row.id));
    act(() => result.current.toggle("c"));
    act(() => result.current.invertVisible([rows[0], rows[1]]));
    expect([...result.current.selectedKeys].sort()).toEqual(["a", "b", "c"]);
    act(() => result.current.invertVisible([rows[0], rows[1]]));
    expect([...result.current.selectedKeys]).toEqual(["c"]);
  });
});

describe("toolbar and view mode helpers", () => {
  it("resolves toolbar tiers by measured width and treats unmeasured containers as wide", () => {
    expect(resolveToolbarTier(0)).toBe("wide");
    expect(resolveToolbarTier(null)).toBe("wide");
    expect(resolveToolbarTier(500)).toBe("compact");
    expect(resolveToolbarTier(760)).toBe("medium");
    expect(resolveToolbarTier(1000)).toBe("wide");
    expect(planToolbarOverflow([{ id: "a" }], false)).toEqual({
      inlineItem: { id: "a" },
      moreItems: [],
      showMore: false,
    });
    expect(planToolbarOverflow([{ id: "a" }], true).showMore).toBe(true);
    expect(planToolbarOverflow([], false).showMore).toBe(false);
  });

  it("persists explicit table/card view mode and follows breakpoint by default", () => {
    const media = mockMatchMedia(false);
    const key = tableViewModeKey("demo");
    expect(key).toBe("ecom.table.demo.view-mode.v1");
    expect(isListViewMode("card")).toBe(true);
    expect(resolveListViewMode("bad", true)).toBe("card");
    expect(resolveListViewMode("bad", false)).toBe("table");

    const { result, rerender } = renderHook(() => useViewMode(key));
    expect(result.current.viewMode).toBe("table");
    expect(result.current.hasExplicitPreference).toBe(false);

    act(() => media.setMatches(true));
    rerender();
    expect(result.current.viewMode).toBe("card");

    act(() => result.current.setViewMode("table"));
    expect(localStorage.getItem(key)).toBe("table");
    expect(result.current.hasExplicitPreference).toBe(true);
    act(() => media.setMatches(true));
    rerender();
    expect(result.current.viewMode).toBe("table");

    const storage = { getItem: () => null, setItem: vi.fn() };
    writeStoredListViewMode("k", "card", storage);
    expect(storage.setItem).toHaveBeenCalledWith("k", "card");
    expect(readStoredListViewMode("k", storage)).toBeNull();
  });

  it("stores card display mode compact by default and detailed explicitly", () => {
    const key = "ecom.table.demo.card-display-mode.v1";
    expect(isCardDisplayMode("detailed")).toBe(true);
    expect(resolveCardDisplayMode("bad")).toBe("compact");
    const storage = { getItem: () => "detailed", setItem: vi.fn() };
    expect(readStoredCardDisplayMode(key, storage)).toBe("detailed");
    writeStoredCardDisplayMode(key, "detailed", storage);
    expect(storage.setItem).toHaveBeenCalledWith(key, "detailed");

    const { result } = renderHook(() => useCardDisplayMode(key));
    expect(result.current.cardDisplayMode).toBe("compact");
    act(() => result.current.setCardDisplayMode("detailed"));
    expect(localStorage.getItem(key)).toBe("detailed");
    expect(result.current.cardDisplayMode).toBe("detailed");
  });
});

describe("useColumnAutoFit", () => {
  it("returns null when the table is not rendered or visible", () => {
    const tableRef = createRef<HTMLTableElement>();
    const setWidth = vi.fn();
    const { result } = renderHook(() =>
      useColumnAutoFit({
        tableRef,
        columns: [{ key: "name", width: 200, min: 100, max: 300 }],
        setWidth,
      }),
    );
    expect(result.current.fitColumn("name")).toBeNull();
    expect(result.current.fitVisible()).toBe(0);
    expect(setWidth).not.toHaveBeenCalled();
  });
});
