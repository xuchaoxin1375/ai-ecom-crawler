import { describe, expect, it } from "vitest";
import {
  activeFastConfirmUntil,
  controlStateChangeNeedsReadback,
  controlTargetReached,
  extendFastConfirmDeadline,
  failureBackoffMs,
  WORKBENCH_POLL,
  workbenchProgressPollMs,
  workbenchRecentPollMs,
  workbenchRuntimePollMs,
  workbenchStatePollMs,
} from "./workbenchPolling";

describe("workbench polling policy", () => {
  it("uses a shared 400 ms fast window, then returns to the 2 s idle cadence", () => {
    const now = 10_000;
    const until = extendFastConfirmDeadline(now, 0);
    expect(until).toBe(now + WORKBENCH_POLL.fastConfirmMs);
    expect(workbenchStatePollMs({ failures: 0, fastConfirmUntil: until, now })).toBe(
      400,
    );
    expect(
      workbenchStatePollMs({
        failures: 0,
        fastConfirmUntil: until,
        now: until - 1,
      }),
    ).toBe(400);
    expect(
      workbenchStatePollMs({ failures: 0, fastConfirmUntil: until, now: until }),
    ).toBe(2_000);
    expect(workbenchStatePollMs({ failures: 0 })).toBe(2_000);
  });

  it("picks the faster selected tier and keeps visible and recent costs bounded", () => {
    expect(workbenchProgressPollMs({ failures: 0, tier: "selected" })).toBe(1_000);
    expect(workbenchProgressPollMs({ failures: 0, tier: "visible" })).toBe(2_500);
    expect(workbenchRecentPollMs({ failures: 0, hasActive: true })).toBe(5_000);
    expect(workbenchRecentPollMs({ failures: 0, hasActive: false })).toBe(30_000);
    expect(workbenchRuntimePollMs({ failures: 0, active: true })).toBe(5_000);
    expect(workbenchRuntimePollMs({ failures: 0, active: false })).toBe(false);
  });

  it("backs off failures to 5, 10 and 30 seconds without exceeding 30 seconds", () => {
    expect(failureBackoffMs(0)).toBeNull();
    expect(failureBackoffMs(1)).toBe(5_000);
    expect(failureBackoffMs(2)).toBe(10_000);
    expect(failureBackoffMs(3)).toBe(30_000);
    expect(failureBackoffMs(9)).toBe(30_000);
    for (const failures of [1, 2, 3]) {
      expect(
        workbenchStatePollMs({
          failures,
          fastConfirmUntil: 99_999,
          now: 0,
        }),
      ).toBe(failureBackoffMs(failures));
      expect(workbenchProgressPollMs({ failures, tier: "selected" })).toBe(
        failureBackoffMs(failures),
      );
      expect(workbenchRecentPollMs({ failures, hasActive: true })).toBe(
        failureBackoffMs(failures),
      );
      expect(workbenchRuntimePollMs({ failures, active: true })).toBe(
        failureBackoffMs(failures),
      );
    }
  });

  it("only stops fast confirmation on the expected phase or a terminal state", () => {
    expect(controlTargetReached("pause", "PAUSING")).toBe(false);
    expect(controlTargetReached("pause", "PAUSED")).toBe(true);
    expect(controlTargetReached("resume", "QUEUED")).toBe(false);
    expect(controlTargetReached("resume", "RUNNING")).toBe(true);
    expect(controlTargetReached("cancel", "CANCELLING")).toBe(false);
    expect(controlTargetReached("cancel", "CANCELLED")).toBe(true);
    expect(controlTargetReached("pause", "FINISHED")).toBe(true);
    expect(controlTargetReached("resume", "FINISHED")).toBe(true);
    expect(controlTargetReached("cancel", "FINISHED")).toBe(true);
    expect(activeFastConfirmUntil({})).toBe(0);
  });

  it("reads full data once on target or terminal phases, not for receipt-covered intermediates", () => {
    expect(controlStateChangeNeedsReadback("pause", "PAUSING", "PAUSING")).toBe(false);
    expect(controlStateChangeNeedsReadback("pause", "PAUSING", "PAUSED")).toBe(true);
    expect(controlStateChangeNeedsReadback("pause", "PAUSED", "PAUSED")).toBe(true);
    expect(controlStateChangeNeedsReadback("resume", "QUEUED", "QUEUED")).toBe(false);
    expect(controlStateChangeNeedsReadback("resume", "QUEUED", "RUNNING")).toBe(true);
    expect(controlStateChangeNeedsReadback("cancel", "CANCELLING", "CANCELLED")).toBe(
      true,
    );
    expect(controlStateChangeNeedsReadback("pause", "PAUSING", "FINISHED")).toBe(true);
    expect(controlStateChangeNeedsReadback("pause", null, "RUNNING")).toBe(true);
    expect(controlStateChangeNeedsReadback("pause", "PAUSING", null)).toBe(false);
  });

  it("shares one fast deadline across batch entries and ignores settled or expired ones", () => {
    const now = 20_000;
    const deadline = extendFastConfirmDeadline(now, 0);
    const entries = {
      "web-1": {
        action: "pause" as const,
        phase: "accepted" as const,
        receiptState: "PAUSING",
        fastConfirmUntil: deadline,
      },
      "web-2": {
        action: "pause" as const,
        phase: "accepted" as const,
        receiptState: "PAUSING",
        fastConfirmUntil: deadline,
      },
      "web-3": {
        action: "pause" as const,
        phase: "accepted" as const,
        receiptState: "PAUSED",
        fastConfirmUntil: deadline,
      },
      "web-4": {
        action: "pause" as const,
        phase: "rejected" as const,
        receiptState: null,
        fastConfirmUntil: deadline,
      },
    };
    expect(activeFastConfirmUntil(entries, now)).toBe(deadline);
    expect(activeFastConfirmUntil(entries, deadline)).toBe(0);
    const laterDeadline = deadline + 5_000;
    expect(extendFastConfirmDeadline(now, laterDeadline)).toBe(laterDeadline);
    expect(extendFastConfirmDeadline(now + 5_000, deadline)).toBe(
      now + 5_000 + WORKBENCH_POLL.fastConfirmMs,
    );
  });
});
