import { describe, expect, it } from "vitest";
import {
  DEFAULT_VISIBILITY,
  axisSeriesOrder,
  durationSeconds,
  formatWindowDuration,
} from "./analysis";

describe("axisSeriesOrder", () => {
  it("轴数等于可见系列数且顺序稳定（产出在前、请求在后）", () => {
    expect(axisSeriesOrder(DEFAULT_VISIBILITY)).toEqual([
      "processed",
      "valid",
      "failed",
    ]);
    expect(axisSeriesOrder({ ...DEFAULT_VISIBILITY, processed: false })).toEqual([
      "valid",
      "failed",
    ]);
    expect(axisSeriesOrder({ ...DEFAULT_VISIBILITY, retries: true })).toEqual([
      "processed",
      "valid",
      "failed",
      "retries",
    ]);
    expect(
      axisSeriesOrder({
        processed: false,
        valid: false,
        failed: false,
        requests: false,
        retries: false,
        errors: false,
        rate_limited: false,
      }),
    ).toEqual([]);
  });
});

describe("窗口时长换算", () => {
  it("分钟/小时换算并夹在 60 秒到 30 天", () => {
    expect(durationSeconds(45, "minute")).toBe(2700);
    expect(durationSeconds(1.5, "hour")).toBe(5400);
    expect(durationSeconds(0, "minute")).toBe(60);
    expect(durationSeconds(99999, "hour")).toBe(2592000);
  });

  it("格式化为最近时长文案", () => {
    expect(formatWindowDuration(2700)).toBe("45 分钟");
    expect(formatWindowDuration(5400)).toBe("1.5 小时");
    expect(formatWindowDuration(7200)).toBe("2 小时");
  });
});
