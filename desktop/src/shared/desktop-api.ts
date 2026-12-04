import type { EnvReport } from "./types";

export type InstallProfile = "runtime" | "browser" | "build" | "full";

export interface DesktopApi {
  getConfig(): Promise<{ home: string; dataRoot: string; backendRoot: string; version: string }>;
  check(): Promise<EnvReport>;
  install(profile: InstallProfile): Promise<EnvReport>;
  onSetupOutput(callback: (line: string) => void): () => void;
  chooseDataDir(): Promise<EnvReport | null>;
  start(): Promise<{ ok: true }>;
  openLogs(): Promise<string>;
  quit(): Promise<void>;
}
