export type CheckLevel = "required" | "feature" | "optional";
export type CheckStatus = "ok" | "missing" | "outdated" | "unverified" | "blocked";

export type ResourceKind =
  | "python"
  | "skills"
  | "browser"
  | "browser-executable"
  | "opencode"
  | "uv";
export type ResourceSource = "override" | "managed" | "auto" | "path" | "system";

export interface ResourceOverrides {
  pythonPath?: string;
  venvRoot?: string;
  skillsRoot?: string;
  browserRoot?: string;
  browserExecutable?: string;
  opencodePath?: string;
  uvPath?: string;
}

export interface NetworkSettings {
  proxy?: string;
  browserDownloadHost?: string;
}

export interface ResolvedResource {
  path: string | null;
  source: ResourceSource | null;
  label?: string;
}

export interface ResolvedResources {
  uv: ResolvedResource;
  python: ResolvedResource;
  venv: ResolvedResource;
  skills: ResolvedResource;
  browser: ResolvedResource;
  browserExecutable: ResolvedResource;
  opencode: ResolvedResource;
}

export interface EnvCheck {
  id: string;
  label: string;
  level: CheckLevel;
  status: CheckStatus;
  detail: string;
  action?: string;
}

export interface EnvReport {
  schema: 1;
  checkedAt: string;
  platform: string;
  arch: string;
  home: string;
  dataRoot: string;
  backendRoot: string;
  ok: boolean;
  degraded: boolean;
  checks: EnvCheck[];
  resolved?: ResolvedResources;
}

export interface EnvironmentManifest {
  schema: 1;
  coreVersion?: string;
  platform?: string;
  updatedAt: string;
  uv?: {
    path: string;
    version: string;
    sha256?: string;
  };
  python?: {
    version: string;
    path?: string;
  };
  venv?: {
    path: string;
    lockSha256?: string;
    syncedAt?: string;
  };
  browser?: {
    kind: string;
    path: string;
    version?: string;
  };
  opencode?: {
    path?: string;
    version?: string;
    status?: string;
  };
  skills?: {
    source?: string;
    ref?: string;
    sha256?: string;
    path?: string;
  };
  checks?: Record<string, CheckStatus>;
}

export interface CommandResult {
  code: number;
  stdout: string;
  stderr: string;
}
