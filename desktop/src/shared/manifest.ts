import crypto from "node:crypto";
import fs from "node:fs/promises";
import path from "node:path";

import type { EnvironmentManifest } from "./types";

export async function readEnvironmentManifest(home: string): Promise<EnvironmentManifest | null> {
  try {
    const raw = await fs.readFile(path.join(home, "environment.json"), "utf8");
    const parsed = JSON.parse(raw) as EnvironmentManifest;
    if (parsed?.schema !== 1) return null;
    return parsed;
  } catch {
    return null;
  }
}

export async function writeEnvironmentManifest(
  home: string,
  manifest: EnvironmentManifest,
): Promise<void> {
  await fs.mkdir(home, { recursive: true });
  const target = path.join(home, "environment.json");
  const temp = path.join(home, `.environment.${process.pid}.${Date.now()}.tmp`);
  await fs.writeFile(temp, `${JSON.stringify(manifest, null, 2)}\n`, "utf8");
  await fs.rename(temp, target);
}

export async function sha256File(file: string): Promise<string> {
  const data = await fs.readFile(file);
  return crypto.createHash("sha256").update(data).digest("hex");
}

export function sha256Text(text: string): string {
  return crypto.createHash("sha256").update(text).digest("hex");
}
