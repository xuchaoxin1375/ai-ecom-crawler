import fs from "node:fs/promises";
import path from "node:path";

export interface SkillsLock {
  schema: number;
  source: string;
  ref: string;
  archiveSha256: string;
  archiveUrl?: string;
  fallbackUrl?: string;
  submodules?: string[];
  note?: string;
}

export function skillsArchiveUrls(lock: SkillsLock): string[] {
  const urls = [lock.archiveUrl, lock.fallbackUrl].filter(
    (value): value is string => typeof value === "string" && value.trim().length > 0,
  );
  return [...new Set(urls)];
}

export async function findSkillsDirectory(extractRoot: string): Promise<string | null> {
  const entries = await fs.readdir(extractRoot, { withFileTypes: true });
  for (const entry of entries) {
    if (!entry.isDirectory()) continue;
    const candidate = path.join(extractRoot, entry.name, "skills");
    try {
      const stat = await fs.stat(candidate);
      if (stat.isDirectory()) return candidate;
    } catch {
      // Try the next top-level directory.
    }
  }
  return null;
}

export async function countSkillFiles(root: string): Promise<number> {
  let count = 0;
  const entries = await fs.readdir(root, { withFileTypes: true });
  for (const entry of entries) {
    const full = path.join(root, entry.name);
    if (entry.isDirectory()) {
      count += await countSkillFiles(full);
    } else if (entry.name === "SKILL.md") {
      count += 1;
    }
  }
  return count;
}
