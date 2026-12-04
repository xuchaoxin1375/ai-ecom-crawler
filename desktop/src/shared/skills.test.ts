import fs from "node:fs/promises";
import os from "node:os";
import path from "node:path";

import { afterEach, describe, expect, it } from "vitest";

import { countSkillFiles, findSkillsDirectory, skillsArchiveUrls } from "./skills";

const tempDirs: string[] = [];

afterEach(async () => {
  await Promise.all(tempDirs.splice(0).map((dir) => fs.rm(dir, { recursive: true, force: true })));
});

describe("skills helpers", () => {
  it("deduplicates archive URLs and keeps order", () => {
    expect(
      skillsArchiveUrls({
        schema: 1,
        source: "github",
        ref: "abc",
        archiveSha256: "hash",
        archiveUrl: "https://mirror/archive.zip",
        fallbackUrl: "https://origin/archive.zip",
      }),
    ).toEqual(["https://mirror/archive.zip", "https://origin/archive.zip"]);
  });

  it("finds the skills directory inside an extracted archive", async () => {
    const root = await fs.mkdtemp(path.join(os.tmpdir(), "ecom-skills-"));
    tempDirs.push(root);
    await fs.mkdir(path.join(root, "repo-abc", "skills", "one"), { recursive: true });
    await fs.writeFile(path.join(root, "repo-abc", "skills", "one", "SKILL.md"), "# one\n");
    const found = await findSkillsDirectory(root);
    expect(found).toBe(path.join(root, "repo-abc", "skills"));
    expect(await countSkillFiles(found as string)).toBe(1);
  });
});
