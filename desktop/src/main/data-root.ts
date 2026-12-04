import fs from "node:fs/promises";
import path from "node:path";

export interface DataRootInspection {
  readable: boolean;
  hasLedger: boolean;
}

export async function inspectDataRoot(directory: string): Promise<DataRootInspection> {
  try {
    await fs.access(directory);
  } catch {
    return { readable: false, hasLedger: false };
  }
  try {
    const stat = await fs.stat(path.join(directory, "tasks.db"));
    return { readable: true, hasLedger: stat.isFile() };
  } catch {
    return { readable: true, hasLedger: false };
  }
}
