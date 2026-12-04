import { describe, expect, it } from "vitest";
import type { BuildStatus } from "../../lib/api";
import { agentElapsedSeconds } from "./useAgentElapsed";

function build(overrides: Partial<BuildStatus>): BuildStatus {
  return {
    state: "RUNNING",
    started_at: "2026-12-04T00:00:00Z",
    finished_at: null,
    elapsed_seconds: null,
    ...overrides,
  } as BuildStatus;
}

describe("agentElapsedSeconds", () => {
  it("accumulates from started_at while the build runs", () => {
    const now = Date.parse("2026-12-04T00:01:05Z");
    expect(agentElapsedSeconds(build({}), now)).toBe(65);
  });

  it("does not count queue time", () => {
    const now = Date.parse("2026-12-04T00:01:05Z");
    expect(
      agentElapsedSeconds(
        build({ state: "QUEUED", started_at: null, elapsed_seconds: null }),
        now,
      ),
    ).toBeNull();
  });

  it("freezes at the server elapsed value after finishing", () => {
    const now = Date.parse("2026-12-04T01:00:00Z");
    expect(
      agentElapsedSeconds(
        build({
          state: "FINISHED",
          finished_at: "2026-12-04T00:10:00Z",
          elapsed_seconds: 734,
        }),
        now,
      ),
    ).toBe(734);
  });

  it("falls back to finished_at when elapsed_seconds is missing", () => {
    const now = Date.parse("2026-12-04T01:00:00Z");
    expect(
      agentElapsedSeconds(
        build({
          state: "FINISHED",
          started_at: "2026-12-04T00:00:00Z",
          finished_at: "2026-12-04T00:01:00Z",
          elapsed_seconds: null,
        }),
        now,
      ),
    ).toBe(60);
  });
});
