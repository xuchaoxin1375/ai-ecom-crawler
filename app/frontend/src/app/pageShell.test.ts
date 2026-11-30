import { describe, expect, it } from "vitest";
import { isWorkbenchFullBleedPath } from "./pageShell";

describe("isWorkbenchFullBleedPath", () => {
  it("keeps only the workbench index full-bleed", () => {
    expect(isWorkbenchFullBleedPath("/workbench")).toBe(true);
    expect(isWorkbenchFullBleedPath("/workbench/")).toBe(true);
  });

  it("does not make workbench child routes or sibling pages full-bleed", () => {
    expect(isWorkbenchFullBleedPath("/workbench/tasks/n-1")).toBe(false);
    expect(isWorkbenchFullBleedPath("/workbench/tasks/n-1/")).toBe(false);
    expect(isWorkbenchFullBleedPath("/tasks/web-1")).toBe(false);
    expect(isWorkbenchFullBleedPath("/builds/build-1")).toBe(false);
  });
});
