import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import {
  clearStaleBuildGuardAfterBoot,
  isStaleChunkError,
  takeStaleReloadAttempt,
} from "./staleBuild";

describe("stale build detection", () => {
  it("recognizes dynamic import failures across browsers", () => {
    expect(
      isStaleChunkError(
        new TypeError(
          "Failed to fetch dynamically imported module: http://127.0.0.1:8765/assets/BuildsPage-old.js",
        ),
      ),
    ).toBe(true);
    expect(
      isStaleChunkError(new TypeError("error loading dynamically imported module")),
    ).toBe(true);
    expect(isStaleChunkError(new Error("Importing a module script failed."))).toBe(
      true,
    );
    expect(
      isStaleChunkError(new Error("Unable to preload CSS for /assets/index-old.css")),
    ).toBe(true);
    const chunkError = new Error("boom");
    chunkError.name = "ChunkLoadError";
    expect(isStaleChunkError(chunkError)).toBe(true);
  });

  it("leaves ordinary render and network errors to the route boundary", () => {
    expect(isStaleChunkError(new Error("Cannot read properties of undefined"))).toBe(
      false,
    );
    expect(isStaleChunkError({ detail: "500" })).toBe(false);
    expect(isStaleChunkError(null)).toBe(false);
  });
});

describe("stale build reload guard", () => {
  beforeEach(() => {
    sessionStorage.clear();
    vi.useFakeTimers();
  });

  afterEach(() => {
    vi.useRealTimers();
  });

  it("allows one reload and blocks retries inside the window", () => {
    expect(takeStaleReloadAttempt(1_000)).toBe(true);
    expect(takeStaleReloadAttempt(5_000)).toBe(false);
    expect(takeStaleReloadAttempt(20_999)).toBe(false);
    expect(takeStaleReloadAttempt(21_000)).toBe(true);
  });

  it("lets a healthy boot clear the guard for the next rebuild", () => {
    expect(takeStaleReloadAttempt(1_000)).toBe(true);
    expect(takeStaleReloadAttempt(2_000)).toBe(false);

    clearStaleBuildGuardAfterBoot();
    vi.advanceTimersByTime(5_000);

    expect(takeStaleReloadAttempt(3_000)).toBe(true);
  });
});
