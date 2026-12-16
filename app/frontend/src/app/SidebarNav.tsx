import {
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent,
  type ReactNode,
} from "react";
import { NavLink, useLocation } from "react-router-dom";
import {
  Activity,
  ArrowLeftRight,
  ChevronRight,
  Cpu,
  ListTodo,
  ListTree,
  Network,
  Settings2,
  Trash2,
  Wrench,
} from "lucide-react";
import { cn } from "../lib/cn";
import {
  SETTINGS_WORKSPACES,
  isSettingsWorkspacePath,
} from "../features/settings/settingsWorkspaces";

const SIDEBAR_DURATION = "duration-[var(--sidebar-duration)]";
const SIDEBAR_EASE_SOFT = "ease-[var(--sidebar-ease-soft)]";
const BRANCH_STORAGE_KEY = "ecom.sidebar.branches";
const HOVER_BRANCH_INTENT_MS = 140;
const HOVER_BRANCH_RETIRE_MS = 150;
const SETTINGS_BRANCH_KEY = "settings";
const MODELS_BRANCH_KEY = "models";

interface SidebarNavProps {
  expanded: boolean;
  idPrefix: string;
  allowHoverBranches?: boolean;
  onNavigate: () => void;
}

function readBranchState(): Record<string, boolean> {
  try {
    const stored = localStorage.getItem(BRANCH_STORAGE_KEY);
    const parsed = stored ? (JSON.parse(stored) as unknown) : null;
    if (parsed && typeof parsed === "object" && !Array.isArray(parsed)) {
      return parsed as Record<string, boolean>;
    }
  } catch {
    // Storage can be unavailable; keep the in-memory state.
  }
  return {};
}

function persistBranchState(state: Record<string, boolean>): void {
  try {
    localStorage.setItem(BRANCH_STORAGE_KEY, JSON.stringify(state));
  } catch {
    // Persistence is a preference, not a functional requirement.
  }
}

function finePointer(): boolean {
  return Boolean(
    typeof window !== "undefined" &&
    window.matchMedia?.("(hover: hover) and (pointer: fine)").matches,
  );
}

function SidebarLink({
  to,
  icon,
  label,
  expanded,
  end = false,
  onNavigate,
}: {
  to: string;
  icon: ReactNode;
  label: string;
  expanded: boolean;
  end?: boolean;
  onNavigate: () => void;
}) {
  return (
    <NavLink
      className={({ isActive }) =>
        cn(
          "flex h-9 items-center gap-2.5 overflow-hidden rounded-control px-2.5 text-sm text-ink-2 transition-colors hover:bg-surface-muted hover:text-ink",
          isActive && "bg-accent-soft font-semibold text-ink",
        )
      }
      to={to}
      end={end}
      aria-label={expanded ? undefined : label}
      title={expanded ? undefined : label}
      onClick={onNavigate}
    >
      <span
        className="flex h-5 w-5 shrink-0 items-center justify-center text-ink-3"
        aria-hidden="true"
      >
        {icon}
      </span>
      <span
        className={cn(
          "overflow-hidden whitespace-nowrap transition-[max-width,transform]",
          SIDEBAR_DURATION,
          SIDEBAR_EASE_SOFT,
          expanded ? "max-w-[180px] translate-x-0" : "max-w-0 -translate-x-1",
        )}
        aria-hidden={!expanded || undefined}
      >
        {label}
      </span>
    </NavLink>
  );
}

function SidebarSubLink({
  to,
  label,
  onNavigate,
}: {
  to: string;
  label: string;
  onNavigate: () => void;
}) {
  return (
    <NavLink
      to={to}
      end
      onClick={onNavigate}
      className={({ isActive }) =>
        cn(
          "flex h-8 items-center rounded-control px-2.5 text-[13px] text-ink-2 transition-colors hover:bg-surface-muted hover:text-ink",
          isActive && "bg-accent-soft font-semibold text-ink",
        )
      }
    >
      {label}
    </NavLink>
  );
}

function SidebarGroup({
  label,
  expanded,
  showLabel = true,
  children,
}: {
  label: string;
  expanded: boolean;
  showLabel?: boolean;
  children: ReactNode;
}) {
  return (
    <div className="relative grid gap-0.5" role="group" aria-label={label}>
      {showLabel ? (
        <div className="relative h-7" aria-hidden={!expanded || undefined}>
          <span
            aria-hidden="true"
            className={cn(
              "pointer-events-none absolute left-2 right-2 top-1/2 h-px bg-line transition-opacity",
              SIDEBAR_DURATION,
              SIDEBAR_EASE_SOFT,
              expanded ? "opacity-0" : "opacity-100",
            )}
          />
          <p
            className={cn(
              "pointer-events-none absolute inset-x-0 top-0 px-2.5 pb-1 pt-2 text-[10px] font-semibold tracking-[0.08em] text-ink-3 uppercase transition-opacity",
              SIDEBAR_DURATION,
              SIDEBAR_EASE_SOFT,
              expanded ? "opacity-100" : "opacity-0",
            )}
          >
            {label}
          </p>
        </div>
      ) : null}
      {children}
    </div>
  );
}

export function SidebarNav({
  expanded,
  idPrefix,
  allowHoverBranches = false,
  onNavigate,
}: SidebarNavProps) {
  const location = useLocation();
  const activeSettingsBranch = isSettingsWorkspacePath(location.pathname);
  const activeModelsBranch =
    location.pathname === "/models" || location.pathname.startsWith("/models/");
  const [branches, setBranches] = useState<Record<string, boolean>>(readBranchState);
  const [collapsedActiveKey, setCollapsedActiveKey] = useState<string | null>(null);
  const [collapsedModelsKey, setCollapsedModelsKey] = useState<string | null>(null);
  const settingsOpen =
    expanded &&
    (Boolean(branches[SETTINGS_BRANCH_KEY]) ||
      (activeSettingsBranch && collapsedActiveKey !== location.key));
  const modelsOpen =
    expanded &&
    (Boolean(branches[MODELS_BRANCH_KEY]) ||
      (activeModelsBranch && collapsedModelsKey !== location.key));
  const branchToggleRef = useRef<HTMLButtonElement | null>(null);
  const hoverPreviewsRef = useRef<Set<string>>(new Set());
  const hoverSuppressedRef = useRef("");
  const hoverPendingRef = useRef("");
  const hoverIntentTimerRef = useRef<number | null>(null);
  const hoverRetireTimerRef = useRef<number | null>(null);
  const childrenId = `sidebar-${idPrefix}-settings-children`;
  const modelsChildrenId = `sidebar-${idPrefix}-models-children`;

  function clearHoverIntent() {
    if (hoverIntentTimerRef.current !== null) {
      window.clearTimeout(hoverIntentTimerRef.current);
      hoverIntentTimerRef.current = null;
    }
    hoverPendingRef.current = "";
  }

  function clearHoverRetire() {
    if (hoverRetireTimerRef.current !== null) {
      window.clearTimeout(hoverRetireTimerRef.current);
      hoverRetireTimerRef.current = null;
    }
  }

  function closeHoverPreviews() {
    clearHoverIntent();
    clearHoverRetire();
    const previews = hoverPreviewsRef.current;
    hoverPreviewsRef.current = new Set();
    if (!previews.size) return;
    setBranches((previous) => {
      const next = { ...previous };
      previews.forEach((key) => {
        next[key] = false;
      });
      return next;
    });
  }

  function setBranch(key: string, open: boolean, persist = false) {
    setBranches((previous) => {
      const next = { ...previous, [key]: open };
      if (persist) persistBranchState(next);
      return next;
    });
  }

  useEffect(() => {
    if (expanded) return;
    closeHoverPreviews();
    // `closeHoverPreviews` is intentionally called only when the rail closes;
    // it does not write storage, so remembered branches return on next expand.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [expanded]);

  useEffect(() => {
    return () => {
      clearHoverIntent();
      clearHoverRetire();
    };
  }, []);

  function toggleSettingsBranch() {
    clearHoverIntent();
    hoverPreviewsRef.current.delete(SETTINGS_BRANCH_KEY);
    hoverSuppressedRef.current = SETTINGS_BRANCH_KEY;
    const next = !settingsOpen;
    setCollapsedActiveKey(next ? null : activeSettingsBranch ? location.key : null);
    setBranches((previous) => {
      const nextState = { ...previous, [SETTINGS_BRANCH_KEY]: next };
      persistBranchState(nextState);
      return nextState;
    });
  }

  function toggleModelsBranch() {
    const next = !modelsOpen;
    setCollapsedModelsKey(next ? null : activeModelsBranch ? location.key : null);
    setBranches((previous) => {
      const nextState = { ...previous, [MODELS_BRANCH_KEY]: next };
      persistBranchState(nextState);
      return nextState;
    });
  }

  function branchExpanded(key: string): boolean {
    if (key === SETTINGS_BRANCH_KEY) return settingsOpen;
    if (key === MODELS_BRANCH_KEY) return modelsOpen;
    return expanded && Boolean(branches[key]);
  }

  function branchKeyForTarget(target: EventTarget | null): string {
    if (!(target instanceof Element)) return "";
    const toggle = target.closest("[data-sidebar-branch]");
    if (toggle) return toggle.getAttribute("data-sidebar-branch") ?? "";
    return (
      target
        .closest("[data-sidebar-branch-children]")
        ?.getAttribute("data-sidebar-branch-children") ?? ""
    );
  }

  function retirePreviewsAbovePointer(clientY: number, keep: string) {
    if (!hoverPreviewsRef.current.size) return;
    hoverPreviewsRef.current.forEach((key) => {
      if (key === keep) return;
      const toggle = branchToggleRef.current;
      if (!toggle || toggle.getAttribute("data-sidebar-branch") !== key) return;
      if (clientY >= toggle.getBoundingClientRect().top) return;
      hoverPreviewsRef.current.delete(key);
      setBranch(key, false);
    });
  }

  function scheduleHoverOpen(key: string) {
    if (hoverPendingRef.current === key && hoverIntentTimerRef.current !== null) {
      return;
    }
    clearHoverIntent();
    hoverPendingRef.current = key;
    hoverIntentTimerRef.current = window.setTimeout(() => {
      hoverIntentTimerRef.current = null;
      hoverPendingRef.current = "";
      if (!allowHoverBranches || !expanded || !finePointer()) return;
      if (hoverSuppressedRef.current === key) return;
      if (branchExpanded(key)) return;
      hoverPreviewsRef.current.add(key);
      setBranch(key, true);
    }, HOVER_BRANCH_INTENT_MS);
  }

  function handleBranchPointer(event: PointerEvent<HTMLElement>) {
    if (!allowHoverBranches || !expanded || !finePointer()) return;
    clearHoverRetire();
    const key = branchKeyForTarget(event.target);
    if (key !== hoverSuppressedRef.current) hoverSuppressedRef.current = "";
    retirePreviewsAbovePointer(event.clientY, key);
    if (!key || key === hoverSuppressedRef.current || branchExpanded(key)) {
      clearHoverIntent();
      return;
    }
    scheduleHoverOpen(key);
  }

  function handleBranchLeave() {
    if (!allowHoverBranches) return;
    hoverSuppressedRef.current = "";
    clearHoverIntent();
    clearHoverRetire();
    hoverRetireTimerRef.current = window.setTimeout(() => {
      hoverRetireTimerRef.current = null;
      closeHoverPreviews();
    }, HOVER_BRANCH_RETIRE_MS);
  }

  function handleBranchKeyDown(event: KeyboardEvent<HTMLButtonElement>) {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    clearHoverIntent();
    hoverPreviewsRef.current.delete(SETTINGS_BRANCH_KEY);
    const next = event.key === "ArrowRight";
    setCollapsedActiveKey(next ? null : activeSettingsBranch ? location.key : null);
    setBranches((previous) => {
      const nextState = { ...previous, [SETTINGS_BRANCH_KEY]: next };
      persistBranchState(nextState);
      return nextState;
    });
  }

  function handleModelsKeyDown(event: KeyboardEvent<HTMLButtonElement>) {
    if (event.key !== "ArrowLeft" && event.key !== "ArrowRight") return;
    event.preventDefault();
    const next = event.key === "ArrowRight";
    setCollapsedModelsKey(next ? null : activeModelsBranch ? location.key : null);
    setBranches((previous) => {
      const nextState = { ...previous, [MODELS_BRANCH_KEY]: next };
      persistBranchState(nextState);
      return nextState;
    });
  }

  return (
    <nav
      className="flex-1 overflow-y-auto px-3 py-4"
      aria-label="主导航"
      onPointerOver={handleBranchPointer}
      onPointerMove={handleBranchPointer}
      onPointerLeave={handleBranchLeave}
    >
      <div className="space-y-1">
        <SidebarGroup label="采集工作台" expanded={expanded} showLabel={false}>
          <SidebarLink
            to="/workbench"
            icon={<ListTree size={17} />}
            label="任务工作台"
            expanded={expanded}
            onNavigate={onNavigate}
          />
          <SidebarLink
            to="/tasks"
            icon={<ListTodo size={17} />}
            label="Agent 运行记录"
            expanded={expanded}
            onNavigate={onNavigate}
          />
          <SidebarLink
            to="/proxies"
            icon={<Network size={17} />}
            label="代理监控"
            expanded={expanded}
            onNavigate={onNavigate}
          />
          <SidebarLink
            to="/monitor"
            icon={<Activity size={17} />}
            label="监视"
            expanded={expanded}
            onNavigate={onNavigate}
          />
        </SidebarGroup>
        <SidebarGroup label="工具" expanded={expanded}>
          <SidebarLink
            to="/tools/codec"
            icon={<ArrowLeftRight size={17} />}
            label="编解码工作台"
            expanded={expanded}
            onNavigate={onNavigate}
          />
        </SidebarGroup>
        <SidebarGroup label="规则与设置" expanded={expanded}>
          <SidebarLink
            to="/builds"
            icon={<Wrench size={17} />}
            label="构建记录"
            expanded={expanded}
            onNavigate={onNavigate}
          />
          <div className="relative">
            <button
              type="button"
              className={cn(
                "flex h-9 w-full items-center gap-2.5 overflow-hidden rounded-control px-2.5 text-sm text-ink-2 transition-colors hover:bg-surface-muted hover:text-ink",
                activeModelsBranch && "font-semibold text-ink",
              )}
              aria-expanded={modelsOpen}
              aria-controls={modelsChildrenId}
              title={expanded ? undefined : "模型配置"}
              onClick={toggleModelsBranch}
              onKeyDown={handleModelsKeyDown}
            >
              <span
                className="flex h-5 w-5 shrink-0 items-center justify-center text-ink-3"
                aria-hidden="true"
              >
                <Cpu size={17} />
              </span>
              <span
                className={cn(
                  "overflow-hidden whitespace-nowrap transition-[max-width,transform]",
                  SIDEBAR_DURATION,
                  SIDEBAR_EASE_SOFT,
                  expanded ? "max-w-[180px] translate-x-0" : "max-w-0 -translate-x-1",
                )}
                aria-hidden={!expanded || undefined}
              >
                模型配置
              </span>
              <ChevronRight
                size={15}
                className={cn(
                  "ml-auto shrink-0 text-ink-3 transition-transform duration-200",
                  modelsOpen && "rotate-90",
                  !expanded && "hidden",
                )}
                aria-hidden="true"
              />
            </button>
            <div
              id={modelsChildrenId}
              className={cn(
                "grid transition-[grid-template-rows] duration-200 ease-out motion-reduce:transition-none",
                modelsOpen ? "grid-rows-[1fr]" : "grid-rows-[0fr]",
              )}
              aria-hidden={!modelsOpen || undefined}
              inert={!modelsOpen || undefined}
            >
              <div className="min-h-0 overflow-hidden">
                <div className="ml-[22px] border-l border-line py-0.5 pl-2">
                  <SidebarSubLink to="/models" label="模型池" onNavigate={onNavigate} />
                  <SidebarSubLink
                    to="/models/subscriptions"
                    label="订阅用量"
                    onNavigate={onNavigate}
                  />
                </div>
              </div>
            </div>
          </div>

          <div className="relative">
            <button
              ref={branchToggleRef}
              type="button"
              data-sidebar-branch={SETTINGS_BRANCH_KEY}
              className={cn(
                "flex h-9 w-full items-center gap-2.5 overflow-hidden rounded-control px-2.5 text-sm text-ink-2 transition-colors hover:bg-surface-muted hover:text-ink",
                activeSettingsBranch && "font-semibold text-ink",
              )}
              aria-expanded={settingsOpen}
              aria-controls={childrenId}
              title={expanded ? undefined : "系统设置"}
              onClick={toggleSettingsBranch}
              onKeyDown={handleBranchKeyDown}
            >
              <span
                className="flex h-5 w-5 shrink-0 items-center justify-center text-ink-3"
                aria-hidden="true"
              >
                <Settings2 size={17} />
              </span>
              <span
                className={cn(
                  "overflow-hidden whitespace-nowrap transition-[max-width,transform]",
                  SIDEBAR_DURATION,
                  SIDEBAR_EASE_SOFT,
                  expanded ? "max-w-[180px] translate-x-0" : "max-w-0 -translate-x-1",
                )}
                aria-hidden={!expanded || undefined}
              >
                系统设置
              </span>
              <ChevronRight
                size={15}
                className={cn(
                  "ml-auto shrink-0 text-ink-3 transition-transform duration-200",
                  settingsOpen && "rotate-90",
                  !expanded && "hidden",
                )}
                aria-hidden="true"
              />
            </button>
            <div
              id={childrenId}
              data-sidebar-branch-children={SETTINGS_BRANCH_KEY}
              className={cn(
                "grid transition-[grid-template-rows] duration-200 ease-out motion-reduce:transition-none",
                settingsOpen ? "grid-rows-[1fr]" : "grid-rows-[0fr]",
              )}
              aria-hidden={!settingsOpen || undefined}
              inert={!settingsOpen || undefined}
            >
              <div className="min-h-0 overflow-hidden">
                <div className="ml-[22px] border-l border-line py-0.5 pl-2">
                  {SETTINGS_WORKSPACES.map((workspace) => (
                    <SidebarSubLink
                      key={workspace.key}
                      to={workspace.path}
                      label={workspace.label}
                      onNavigate={onNavigate}
                    />
                  ))}
                </div>
              </div>
            </div>
          </div>

          <SidebarLink
            to="/settings/trash"
            icon={<Trash2 size={17} />}
            label="回收站"
            expanded={expanded}
            onNavigate={onNavigate}
          />
        </SidebarGroup>
      </div>
    </nav>
  );
}
