import { describe, expect, it } from "vitest";
import { clampPreviewRect, defaultPreviewRect, isNarrowViewport } from "./geometry";

describe("page preview geometry", () => {
  it("anchors the desktop window to the right", () => {
    expect(defaultPreviewRect({ width: 1280, height: 800 })).toEqual({
      x: 591,
      y: 72,
      width: 665,
      height: 624,
    });
  });

  it("uses the full viewport on narrow screens", () => {
    expect(isNarrowViewport({ width: 390, height: 844 })).toBe(true);
    expect(defaultPreviewRect({ width: 390, height: 844 })).toEqual({
      x: 0,
      y: 0,
      width: 390,
      height: 844,
    });
    expect(
      clampPreviewRect(
        { x: 20, y: 30, width: 600, height: 500 },
        { width: 390, height: 844 },
      ),
    ).toEqual({ x: 0, y: 0, width: 390, height: 844 });
  });

  it("keeps part of the header visible when dragged off screen", () => {
    expect(
      clampPreviewRect(
        { x: -500, y: -100, width: 600, height: 500 },
        { width: 1280, height: 800 },
      ),
    ).toEqual({ x: -432, y: 0, width: 600, height: 500 });
    expect(
      clampPreviewRect(
        { x: 1200, y: 760, width: 600, height: 500 },
        { width: 1280, height: 800 },
      ),
    ).toEqual({ x: 1120, y: 752, width: 600, height: 500 });
  });

  it("enforces minimum and viewport sizes", () => {
    expect(
      clampPreviewRect(
        { x: 0, y: 0, width: 100, height: 100 },
        { width: 1280, height: 800 },
      ),
    ).toEqual({ x: 0, y: 0, width: 420, height: 320 });
    expect(
      clampPreviewRect(
        { x: 0, y: 0, width: 5000, height: 5000 },
        { width: 1280, height: 800 },
      ),
    ).toEqual({ x: 0, y: 0, width: 1264, height: 784 });
  });
});
