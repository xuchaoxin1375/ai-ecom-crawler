import { describe, expect, it } from "vitest";
import {
  BUCKET_PRESETS,
  DEFAULT_VISIBILITY,
  PRESET_GROUPS,
  RANGE_PRESETS,
  axisSeriesOrder,
  bucketLabel,
  countBuckets,
  durationSeconds,
  durationValueLabel,
  formatShortDateTime,
  formatWindowDuration,
  naturalDurationUnit,
  normalizeAnimationStyle,
  normalizeLineWidth,
  normalizeWheelStep,
  parseDurationInput,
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
    expect(formatWindowDuration(90)).toBe("1.5 分钟");
    expect(formatWindowDuration(86400)).toBe("1 天");
    expect(bucketLabel(300)).toBe("5 分钟");
    expect(bucketLabel(3600)).toBe("1 小时");
  });

  it("支持秒/分钟/小时/天四种单位和数值换算", () => {
    expect(durationSeconds(90, "second")).toBe(90);
    expect(durationSeconds(2, "day")).toBe(172800);
    expect(parseDurationInput("1,5", "hour")).toBe(5400);
    expect(parseDurationInput("", "minute")).toBeNull();
    expect(durationValueLabel(5400, "hour")).toBe("1.5");
    expect(naturalDurationUnit(86400)).toBe("day");
    expect(naturalDurationUnit(5400)).toBe("minute");
    expect(formatShortDateTime("2026-12-16T14:20:51Z", true)).toMatch(
      /^\d{2}-\d{2} \d{2}:\d{2}:\d{2}$/,
    );
  });
});

describe("时间桶与动画偏好", () => {
  it("预设按秒/分/时/天分组，桶宽只含有效档位", () => {
    expect(PRESET_GROUPS).toEqual(["秒", "分钟", "小时", "天"]);
    expect(RANGE_PRESETS.some((preset) => preset.group === "秒")).toBe(true);
    expect(RANGE_PRESETS.some((preset) => preset.group === "分钟")).toBe(true);
    expect(RANGE_PRESETS.some((preset) => preset.group === "小时")).toBe(true);
    expect(RANGE_PRESETS.some((preset) => preset.group === "天")).toBe(true);
    expect(BUCKET_PRESETS.map((preset) => preset.sec)).toEqual([
      60, 300, 900, 1800, 3600,
    ]);
    expect(countBuckets(900, 300)).toBe(3);
    expect(countBuckets(900, 60)).toBe(15);
  });

  it("线宽、滚轮步进与动画样式按边界规范化", () => {
    expect(normalizeLineWidth(9)).toBe(5);
    expect(normalizeLineWidth(0.2)).toBe(1);
    expect(normalizeLineWidth(2.3)).toBe(2.5);
    expect(normalizeWheelStep(0.1)).toBe(0.5);
    expect(normalizeWheelStep(0.66)).toBe(0.65);
    expect(normalizeWheelStep(1)).toBe(0.95);
    expect(normalizeAnimationStyle("draw")).toBe("draw");
    expect(normalizeAnimationStyle("unknown")).toBe("drop");
  });
});
