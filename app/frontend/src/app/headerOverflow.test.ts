import { describe, expect, it } from "vitest";

import { HEADER_ITEMS, selectHeaderItems, sameHeaderItems } from "./headerOverflow";

const WIDTHS = { uptime: 120, dev: 90, agent: 100, build: 95, resources: 170 };

function select(contentWidth: number) {
  return selectHeaderItems({
    contentWidth,
    brandWidth: 200,
    commandWidth: 40,
    themeWidth: 36,
    serviceWidth: 60,
    moreWidth: 36,
    itemWidths: WIDTHS,
  });
}

describe("selectHeaderItems", () => {
  it("keeps every item when there is room", () => {
    const result = select(1200);
    expect(result.shown).toEqual(HEADER_ITEMS);
    expect(result.collapsed).toEqual([]);
  });

  it("collapses from the lowest priority item first", () => {
    const all = select(1200);
    const oneLess = select(760);
    // 全部放不下时，最先收起的是“开发免登录”。
    expect(all.shown).toContain("dev");
    expect(oneLess.shown).not.toContain("dev");
    expect(oneLess.shown).toEqual(expect.arrayContaining(["agent", "build"]));
  });

  it("keeps the visible set as a high-priority prefix", () => {
    const result = select(540);
    expect(result.shown).toEqual(["agent"]);
    expect(result.collapsed).toEqual(["uptime", "dev", "build", "resources"]);
  });

  it("reserves the persistent theme control when budgeting", () => {
    const base = {
      contentWidth: 520,
      brandWidth: 200,
      commandWidth: 40,
      serviceWidth: 60,
      moreWidth: 36,
      itemWidths: WIDTHS,
    };
    // 同一宽度下，主题入口占用的宽度会让原本次重要的 Agent 项也必须收起。
    expect(selectHeaderItems({ ...base, themeWidth: 0 }).shown).toEqual(["agent"]);
    expect(selectHeaderItems({ ...base, themeWidth: 36 }).shown).toEqual([]);
  });

  it("collapses everything when even one item plus the menu does not fit", () => {
    const result = select(300);
    expect(result.shown).toEqual([]);
    expect(result.collapsed).toEqual(HEADER_ITEMS);
  });

  it("leaves room for the more button while collapsing", () => {
    // 恰好能放下 agent 但放不下 agent + more 时，必须整项收起，
    // 而不是挤掉“更多”按钮再露出内容。
    const tight = selectHeaderItems({
      contentWidth: 200 + 40 + 100 + 8 + 8 + 4 + 120 + 12 - 20,
      brandWidth: 200,
      commandWidth: 40,
      themeWidth: 36,
      serviceWidth: 0,
      moreWidth: 36,
      itemWidths: WIDTHS,
    });
    expect(tight.shown).not.toContain("uptime");
  });

  it("ignores items without data", () => {
    const result = selectHeaderItems({
      contentWidth: 1200,
      brandWidth: 200,
      commandWidth: 40,
      themeWidth: 36,
      serviceWidth: 60,
      moreWidth: 36,
      itemWidths: { agent: 100, resources: 0 },
    });
    expect(result.shown).toEqual(["agent"]);
    // 无数据的项既不会显示，也不会出现在“更多”菜单里。
    expect(result.collapsed).toEqual([]);
  });

  it("never shows more as the width grows", () => {
    let previous: string[] = [];
    for (let width = 300; width <= 1600; width += 20) {
      const shown = select(width).shown;
      // 宽了只允许增加，不允许已有项消失（避免边界来回闪）。
      for (const key of previous) {
        if (!shown.includes(key as never)) {
          throw new Error(`${width}px lost ${key}: ${previous} -> ${shown}`);
        }
      }
      previous = shown;
    }
  });
});

describe("sameHeaderItems", () => {
  it("compares by membership, not order", () => {
    expect(sameHeaderItems(["agent", "dev"], ["dev", "agent"])).toBe(true);
    expect(sameHeaderItems(["agent"], ["agent", "dev"])).toBe(false);
  });
});
