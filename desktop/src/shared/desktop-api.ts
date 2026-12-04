import type {
  EnvReport,
  NetworkSettings,
  ResourceKind,
} from "./types";

export type InstallProfile = "runtime" | "browser" | "build" | "full";

export interface DesktopApi {
  getConfig(): Promise<{
    home: string;
    dataRoot: string;
    backendRoot: string;
    version: string;
    proxy?: string;
    browserDownloadHost?: string;
  }>;
  check(): Promise<EnvReport>;
  install(profile: InstallProfile): Promise<EnvReport>;
  syncSkills(): Promise<EnvReport>;
  onSetupOutput(callback: (line: string) => void): () => void;
  chooseDataDir(): Promise<EnvReport | null>;
  chooseResource(kind: ResourceKind): Promise<EnvReport | null>;
  resetResources(): Promise<EnvReport>;
  saveNetworkSettings(settings: NetworkSettings): Promise<NetworkSettings>;
  start(): Promise<{ ok: true }>;
  openLogs(): Promise<string>;
  openOpencodeDocs(): Promise<void>;
  quit(): Promise<void>;
}
