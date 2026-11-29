import { describe, expect, it } from "vitest";
import { buildCandidateBlocked } from "./build";

describe("buildCandidateBlocked", () => {
  it("marks a completed build whose validation failed", () => {
    expect(
      buildCandidateBlocked({
        outcome: "succeeded",
        validation: { status: "FAILED" },
      }),
    ).toBe(true);
    expect(
      buildCandidateBlocked({
        outcome: "succeeded",
        validation: { status: "INCOMPLETE" },
      }),
    ).toBe(true);
  });

  it("does not mark a passed or failed build as a blocked candidate", () => {
    expect(
      buildCandidateBlocked({
        outcome: "succeeded",
        validation: { status: "PASSED" },
      }),
    ).toBe(false);
    expect(
      buildCandidateBlocked({
        outcome: "failed",
        validation: { status: "FAILED" },
      }),
    ).toBe(false);
    expect(buildCandidateBlocked(null)).toBe(false);
  });
});
