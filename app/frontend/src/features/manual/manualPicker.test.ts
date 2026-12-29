import { describe, expect, it } from "vitest";
import { PICKER_CHANNEL, buildPreviewSrcDoc, isPickerMessage } from "./manualPicker";

describe("manual preview picker", () => {
  it("injects the picker script with a CSP nonce instead of script-src none", () => {
    const html =
      '<!doctype html><html><head><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'none\'; img-src http: https: data:;"></head><body><ul><li class="card">A</li></ul></body></html>';
    const result = buildPreviewSrcDoc(html);
    expect(result).toContain("script-src 'nonce-ecom-manual-picker'");
    expect(result).not.toContain("script-src 'none'");
    expect(result).toContain('<script nonce="ecom-manual-picker">');
    expect(result).toContain("row-picked");
    expect(result).toContain("field-picked");
    expect(result).toContain("window.parent.postMessage");
    expect(result.indexOf("ecom-manual-picker")).toBeGreaterThan(0);
    expect(result.endsWith("</body></html>")).toBe(true);
  });

  it("recognises picker messages only for the picker channel", () => {
    expect(isPickerMessage({ channel: PICKER_CHANNEL, type: "ready" })).toBe(true);
    expect(isPickerMessage({ channel: "other", type: "ready" })).toBe(false);
    expect(isPickerMessage(null)).toBe(false);
  });
});
