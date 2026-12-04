import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";

import { afterEach, describe, expect, it } from "vitest";

import { inspectDataRoot } from "./data-root";

const tempDirs: string[] = [];

afterEach(async () => {
  await Promise.all(tempDirs.splice(0).map((dir) => fs.rm(dir, { recursive: true, force: true })));
});

describe("inspectDataRoot", () => {
  it("detects an existing tasks.db", async () => {
    const root = await fs.mkdtemp(path.join(os.tmpdir(), "ecom-data-root-"));
    tempDirs.push(root);
    await fs.writeFile(path.join(root, "tasks.db"), "sqlite");
    await expect(inspectDataRoot(root)).resolves.toEqual({ readable: true, hasLedger: true });
  });

  it("treats a readable directory without a ledger as new", async () => {
    const root = await fs.mkdtemp(path.join(os.tmpdir(), "ecom-data-root-"));
    tempDirs.push(root);
    await expect(inspectDataRoot(root)).resolves.toEqual({ readable: true, hasLedger: false });
  });

  it("reports unreadable directories", async () => {
    const root = path.join(os.tmpdir(), `ecom-missing-${Date.now()}`);
    await expect(inspectDataRoot(root)).resolves.toEqual({ readable: false, hasLedger: false });
  });
});
