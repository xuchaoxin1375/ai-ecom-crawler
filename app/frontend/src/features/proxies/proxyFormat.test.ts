import { describe, expect, it } from "vitest";

import {
  countryLabel,
  formatDate,
  formatDelay,
  formatPercent,
  formatRate,
  healthLabel,
  healthTone,
  instanceStatusTone,
  providerFreshnessTone,
  webshareStatusTone,
} from "./proxyFormat";

describe("proxyFormat", () => {
  it("maps status and health to readable labels and tones", () => {
    expect(instanceStatusTone("online")).toBe("success");
    expect(instanceStatusTone("offline")).toBe("danger");
    expect(healthLabel("untested")).toBe("未测速");
    expect(healthTone("failed")).toBe("danger");
    expect(providerFreshnessTone("stale")).toBe("warning");
    expect(webshareStatusTone("bandwidth_limit")).toBe("warning");
  });

  it("formats rates, percentages, delays and countries", () => {
    expect(formatRate(1024)).toBe("1.0 KB/s");
    expect(formatRate(null)).toBe("—");
    expect(formatPercent(0.123)).toBe("12.3%");
    expect(formatDelay(120)).toBe("120 ms");
    expect(formatDelay(null)).toBe("—");
    expect(formatDate(new Date(2026, 11, 4, 12).toISOString())).toBe("2026-12-04");
    expect(formatDate(null)).toBe("—");
    expect(countryLabel("US")).toBe("美国");
    expect(countryLabel("EU")).toBe("欧洲");
    expect(countryLabel("")).toBe("—");
  });
});
