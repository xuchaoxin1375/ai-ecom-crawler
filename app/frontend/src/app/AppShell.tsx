import {
  useCallback,
  useEffect,
  lazy,
  Suspense,
  useLayoutEffect,
  useRef,
  useState,
  type CSSProperties,
  type FocusEvent,
  type KeyboardEvent,
} from "react";
import { Link, Outlet, useLocation, useNavigate } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import { isWorkbenchFullBleedPath } from "./pageShell";
import {
  Bot,
  Clock3,
  Cpu,
  FlaskConical,
  Hammer,
  Menu,
  PanelLeftClose,
  PanelLeftOpen,
  Search,
  X,
} from "lucide-react";
import { getHealth, logout } from "../lib/api";
import { copyText } from "../lib/clipboard";
import { cn } from "../lib/cn";
import { useSystemInfo } from "../lib/systemInfo";
import { PreviewSettingsProvider } from "../lib/previewSettings";
import { PagePreviewProvider } from "../features/preview/PagePreviewProvider";
import { SETTINGS_WORKSPACES } from "../features/settings/settingsWorkspaces";
import { errorText, isLoopbackClient } from "../features/settings/settingsShared";
import { ConfirmActionDialog } from "../components/ui/ConfirmActionDialog";
import { Toast, useToast } from "../components/ui/Toast";
import { AppMark } from "../components/brand/AppMark";
import { CommandPalette } from "./CommandPalette";
import { createAppCommands } from "./commands";
import type { HeaderMoreItem } from "./HeaderMoreMenu";

// “更多”菜单把 Radix 下拉菜单带入首屏包（约 +58 kB）；它只在需要收纳时出现，
// 因此按需加载，避免拖大所有页面的主包。
const HeaderMoreMenu = lazy(() =>
  import("./HeaderMoreMenu").then((mod) => ({ default: mod.HeaderMoreMenu })),
);

// 主题菜单同样使用 Radix 下拉，懒加载并以同尺寸占位保持页眉布局稳定。
const ThemeMenu = lazy(() =>
  import("./ThemeMenu").then((mod) => ({ default: mod.ThemeMenu })),
);
import {
  describeAgentStatus,
  describeBuildStatus,
  describeResources,
  describeUptime,
  HeaderAgentStatus,
  HeaderBuildStatus,
  HeaderDevModeStatus,
  HeaderResourceStatus,
  HeaderUptimeStatus,
} from "./HeaderStatus";
import { useHeaderOverflow } from "./useHeaderOverflow";
import { HEADER_ITEMS } from "./headerOverflow";
import { useSystemMetrics } from "../lib/systemMetrics";
import { SidebarNav } from "./SidebarNav";

const SIDEBAR_KEY = "ecom.sidebar.pinned";
const SIDEBAR_EXPANDED = 248;
const SIDEBAR_RAIL = 64;
// 容器展开用强 S 曲线（CF 实况 250ms）；内层元素用柔和曲线，避免文字先于空间到位。
const SIDEBAR_DURATION = "duration-[var(--sidebar-duration)]";
const SIDEBAR_EASE = "ease-[var(--sidebar-ease)]";
const SIDEBAR_EASE_SOFT = "ease-[var(--sidebar-ease-soft)]";

function readPinned(): boolean {
  try {
    const stored = localStorage.getItem(SIDEBAR_KEY);
    if (stored !== null) return stored === "true";
  } catch {
    // Storage can be unavailable in private mode; keep the default.
  }
  return true;
}

function persistPinned(pinned: boolean): void {
  try {
    localStorage.setItem(SIDEBAR_KEY, String(pinned));
  } catch {
    // Persistence is a preference, not a functional requirement.
  }
}

function ServicePill() {
  const health = useQuery({
    queryKey: ["health"],
    queryFn: ({ signal }) => getHealth(signal),
    refetchInterval: 60_000,
  });

  const tone = health.isError ? "danger" : health.data ? "success" : "neutral";
  const text = health.isError
    ? "服务异常"
    : health.data
      ? health.data.worker === "managed"
        ? "服务正常 · 托管 worker"
        : "服务正常 · 外部 worker"
      : "读取中";
  const shortText = health.isError ? "异常" : health.data ? "正常" : "读取中";
  const title = health.isError
    ? health.error instanceof Error
      ? health.error.message
      : String(health.error)
    : health.data
      ? `版本 ${health.data.version} · worker ${health.data.worker ?? "未知"}`
      : "正在读取 /api/health";

  return (
    <span
      data-header-service=""
      className={cn(
        "inline-flex min-w-0 items-center justify-center gap-1.5 rounded-full border px-2.5 py-1 text-xs whitespace-nowrap lg:gap-2 lg:px-3",
        tone === "success" && "border-success/20 bg-success-soft text-success",
        tone === "danger" && "border-danger/20 bg-danger-soft text-danger",
        tone === "neutral" && "border-line bg-surface-muted text-ink-3",
      )}
      title={title}
      aria-label={text}
      role="status"
    >
      <span className="h-1.5 w-1.5 rounded-full bg-current" aria-hidden="true" />
      <span className="hidden lg:inline">{text}</span>
      <span className="lg:hidden">{shortText}</span>
    </span>
  );
}

function HeaderMorePlaceholder() {
  // 与真实“更多”按钮同尺寸，避免懒加载完成前后页眉跳动。
  return (
    <span
      data-header-more=""
      className="flex h-9 w-9 shrink-0 items-center justify-center rounded-control border border-line bg-surface-muted text-ink-2"
      aria-hidden="true"
    />
  );
}

export function AppShell() {
  const location = useLocation();
  const navigate = useNavigate();
  const mainRef = useRef<HTMLElement | null>(null);
  const headerRef = useRef<HTMLElement | null>(null);
  const moreButtonRef = useRef<HTMLButtonElement | null>(null);
  const panelRef = useRef<HTMLElement | null>(null);
  const toggleRef = useRef<HTMLButtonElement | null>(null);
  const commandButtonRef = useRef<HTMLButtonElement | null>(null);
  const mobilePanelRef = useRef<HTMLElement | null>(null);
  const mobileTriggerRef = useRef<HTMLButtonElement | null>(null);
  const mobileCloseRef = useRef<HTMLButtonElement | null>(null);
  const mobileReturnFocusRef = useRef<HTMLElement | null>(null);
  const keyboardFocusRef = useRef(false);
  const [pinned, setPinned] = useState(readPinned);
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const [suppressed, setSuppressed] = useState(false);
  const [mobileOpenPath, setMobileOpenPath] = useState<string | null>(null);
  const [paletteOpen, setPaletteOpen] = useState(false);
  const [paletteSession, setPaletteSession] = useState(0);
  const [logoutOpen, setLogoutOpen] = useState(false);
  const [logoutBusy, setLogoutBusy] = useState(false);
  const [logoutError, setLogoutError] = useState("");
  const { toast, showToast, dismissToast } = useToast();
  const system = useSystemInfo();
  const metrics = useSystemMetrics();
  const server = system.data?.server;
  const readOnly = Boolean(system.data?.runtime?.read_only);
  const canLogout =
    Boolean(server?.token_configured) &&
    !(server?.dev_no_auth_active && isLoopbackClient());
  const isTaskDetail = /^\/tasks\/[^/]+/.test(location.pathname);
  const isWorkbenchTaskDetail = /^\/workbench\/tasks\/[^/]+/.test(location.pathname);
  const isBuildDetail = /^\/builds\/[^/]+/.test(location.pathname);
  const isSubscriptionUsage = location.pathname.startsWith("/models/subscriptions");
  const isModelSettings = location.pathname.startsWith("/models");
  const isTrash = location.pathname.startsWith("/settings/trash");
  const isSystemSettings = location.pathname.startsWith("/settings");
  const isWorkbench = isWorkbenchFullBleedPath(location.pathname);

  const uptime = metrics.data ? describeUptime(metrics.data) : null;
  const agentStatus = system.data?.work ? describeAgentStatus(system.data.work) : null;
  const buildStatus = system.data?.work ? describeBuildStatus(system.data.work) : null;
  const resourceStatus = describeResources(metrics.data);
  const devMode = Boolean(server?.dev_no_auth_active && server?.auth_required);
  // 只有“该项是否有数据”变化时才需要重算；数值变化沿用同一份宽度口径。
  const headerRevision =
    1 +
    (uptime ? 1 : 0) +
    (agentStatus ? 1 : 0) +
    (buildStatus ? 1 : 0) +
    (resourceStatus ? 1 : 0) +
    (devMode ? 1 : 0);
  const shownItems = useHeaderOverflow(headerRef, headerRevision);

  const collapsedItems = HEADER_ITEMS.filter((key) => !shownItems.includes(key));

  const moreGroups: HeaderMoreItem[][] = [
    [
      ...(devMode && collapsedItems.includes("dev")
        ? [
            {
              key: "dev",
              label: "开发免登录",
              meta: "本机免密",
              icon: <FlaskConical size={14} aria-hidden="true" />,
              to: "/settings/access",
            },
          ]
        : []),
      ...(agentStatus && collapsedItems.includes("agent")
        ? [
            {
              key: "agent",
              label: `Agent ${agentStatus.stateText}`,
              meta: agentStatus.detail || "空闲",
              icon: <Bot size={14} aria-hidden="true" />,
              to: agentStatus.target,
            },
          ]
        : []),
      ...(buildStatus && collapsedItems.includes("build")
        ? [
            {
              key: "build",
              label: `构建 ${buildStatus.stateText}`,
              meta: buildStatus.detail,
              icon: <Hammer size={14} aria-hidden="true" />,
              to: buildStatus.target,
            },
          ]
        : []),
      ...(resourceStatus && collapsedItems.includes("resources")
        ? [
            {
              key: "resources",
              label: "系统资源",
              meta: `CPU ${resourceStatus.cpu}% · 内存 ${resourceStatus.memory}% · 磁盘 ${resourceStatus.diskText}`,
              icon: <Cpu size={14} aria-hidden="true" />,
              to: "/settings/runtime",
            },
          ]
        : []),
      ...(uptime && collapsedItems.includes("uptime")
        ? [
            {
              key: "uptime",
              label: `已运行 ${uptime.uptime}`,
              meta: `启动于 ${uptime.startedAt}`,
              icon: <Clock3 size={14} aria-hidden="true" />,
              to: "/settings/runtime",
            },
          ]
        : []),
    ],
  ];

  const visualOpen = pinned || (!suppressed && (hovered || focused));
  const peeking = !pinned && visualOpen;
  const mobileOpen = mobileOpenPath === location.pathname;
  const slotWidth = pinned ? SIDEBAR_EXPANDED : SIDEBAR_RAIL;
  const visualWidth = visualOpen ? SIDEBAR_EXPANDED : SIDEBAR_RAIL;
  const toggleLabel = pinned
    ? "收起侧边栏"
    : visualOpen
      ? "展开并固定侧边栏"
      : "展开侧边栏";

  useEffect(() => {
    persistPinned(pinned);
  }, [pinned]);

  // Portaled dialogs render under <body>; expose the reserved sidebar width
  // there too so a workspace dialog can sit exactly beside the app navigation.
  useLayoutEffect(() => {
    const root = document.documentElement;
    root.style.setProperty("--sidebar-slot", `${slotWidth}px`);
    return () => {
      root.style.removeProperty("--sidebar-slot");
    };
  }, [slotWidth]);

  useEffect(() => {
    document.documentElement.classList.toggle("workbench-fullbleed", isWorkbench);
    return () => document.documentElement.classList.remove("workbench-fullbleed");
  }, [isWorkbench]);

  useEffect(() => {
    const settingsTitle = SETTINGS_WORKSPACES.find(
      (workspace) => workspace.path === location.pathname,
    )?.label;
    const title = isTaskDetail
      ? "运行详情"
      : isWorkbenchTaskDetail
        ? "任务详情"
        : isBuildDetail
          ? "构建详情"
          : isSubscriptionUsage
            ? "订阅用量"
            : isModelSettings
              ? "模型配置"
              : location.pathname.startsWith("/proxies")
                ? "代理监控"
                : isTrash
                  ? "回收站"
                  : isSystemSettings
                    ? (settingsTitle ?? "系统设置")
                    : location.pathname.startsWith("/workbench")
                      ? "任务工作台"
                      : location.pathname.startsWith("/tasks")
                        ? "Agent 运行记录"
                        : location.pathname.startsWith("/builds")
                          ? "构建记录"
                          : "任务工作台";
    document.title = `${title} · 电商采集`;
  }, [
    isBuildDetail,
    isModelSettings,
    isSubscriptionUsage,
    isSystemSettings,
    isTaskDetail,
    isTrash,
    isWorkbenchTaskDetail,
    location.pathname,
  ]);

  useEffect(() => {
    function onPointerDown() {
      keyboardFocusRef.current = false;
    }
    function onKeyDown() {
      keyboardFocusRef.current = true;
    }
    document.addEventListener("pointerdown", onPointerDown, true);
    document.addEventListener("keydown", onKeyDown, true);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown, true);
      document.removeEventListener("keydown", onKeyDown, true);
    };
  }, []);

  useEffect(() => {
    mainRef.current?.focus({ preventScroll: true });
    window.scrollTo({ top: 0, behavior: "auto" });
  }, [location.pathname]);

  useEffect(() => {
    const media = window.matchMedia("(min-width: 1024px)");
    function onChange() {
      if (media.matches) setMobileOpenPath(null);
    }
    media.addEventListener("change", onChange);
    return () => media.removeEventListener("change", onChange);
  }, []);

  useEffect(() => {
    if (!mobileOpen) return;
    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const timer = window.setTimeout(() => mobileCloseRef.current?.focus(), 0);
    return () => {
      document.body.style.overflow = previousOverflow;
      window.clearTimeout(timer);
      mobileReturnFocusRef.current?.focus?.({ preventScroll: true });
    };
  }, [mobileOpen]);

  const openPalette = useCallback(() => {
    setPaletteSession((current) => current + 1);
    setPaletteOpen(true);
  }, []);

  useEffect(() => {
    function onShortcut(event: globalThis.KeyboardEvent) {
      if (event.defaultPrevented || event.altKey || event.repeat) return;
      if (!(event.ctrlKey || event.metaKey)) return;
      const key = event.key.toLowerCase();
      const isCommandK = key === "k" && !event.shiftKey;
      const isCommandShiftP = key === "p" && event.shiftKey;
      if (!isCommandK && !isCommandShiftP) return;
      // Do not stack the palette over task, build, or confirmation dialogs.
      // Radix marks open content with data-state; the mobile sidebar uses
      // aria-modal without Radix, so check both.
      if (
        document.querySelector(
          '[role="dialog"][data-state="open"], [role="dialog"][aria-modal="true"]',
        )
      ) {
        return;
      }
      event.preventDefault();
      openPalette();
    }
    window.addEventListener("keydown", onShortcut);
    return () => window.removeEventListener("keydown", onShortcut);
  }, [openPalette]);

  function handleCopyLink() {
    void copyText(window.location.href).then(
      () => showToast("success", "已复制当前页链接"),
      () => showToast("error", "复制失败，请从浏览器地址栏复制。"),
    );
  }

  function requestLogout() {
    setLogoutError("");
    setLogoutOpen(true);
  }

  function handleLogout() {
    if (logoutBusy) return;
    setLogoutBusy(true);
    setLogoutError("");
    void logout()
      .then(() => {
        window.location.assign("/login");
      })
      .catch((error) => setLogoutError(errorText(error)))
      .finally(() => setLogoutBusy(false));
  }

  const commands = createAppCommands({
    navigate,
    onCopyLink: handleCopyLink,
    onReload: () => window.location.reload(),
    onRequestLogout: requestLogout,
    readOnly,
    canLogout,
  });

  function openMobile() {
    mobileReturnFocusRef.current = document.activeElement as HTMLElement | null;
    setMobileOpenPath(location.pathname);
  }

  function closeMobile() {
    setMobileOpenPath(null);
  }

  function handleMobileKeyDown(event: KeyboardEvent<HTMLElement>) {
    if (event.key === "Escape") {
      event.preventDefault();
      closeMobile();
      mobileTriggerRef.current?.focus();
      return;
    }
    if (event.key !== "Tab") return;
    const focusable = mobilePanelRef.current?.querySelectorAll<HTMLElement>(
      'a[href], button:not([disabled]), [tabindex]:not([tabindex="-1"])',
    );
    if (!focusable?.length) return;
    const first = focusable[0];
    const last = focusable[focusable.length - 1];
    if (event.shiftKey && document.activeElement === first) {
      event.preventDefault();
      last.focus();
    } else if (!event.shiftKey && document.activeElement === last) {
      event.preventDefault();
      first.focus();
    }
  }

  function togglePinned() {
    const next = !pinned;
    setPinned(next);
    setSuppressed(!next);
  }

  function handleMouseEnter() {
    if (pinned) return;
    setHovered(true);
    setSuppressed(false);
  }

  function handleMouseLeave() {
    setHovered(false);
    if (document.activeElement !== toggleRef.current) setSuppressed(false);
  }

  function handleFocus(event: FocusEvent<HTMLElement>) {
    const focusVisible = keyboardFocusRef.current;
    setFocused(focusVisible);
    if (focusVisible && event.target !== toggleRef.current) setSuppressed(false);
  }

  function handleBlur(event: FocusEvent<HTMLElement>) {
    if (!event.currentTarget.contains(event.relatedTarget as Node | null)) {
      setFocused(false);
    }
  }

  function handleKeyDown(event: KeyboardEvent<HTMLElement>) {
    if (event.key !== "Escape" || pinned || !visualOpen) return;
    event.preventDefault();
    setHovered(false);
    setFocused(false);
    setSuppressed(true);
    toggleRef.current?.focus();
  }

  return (
    <div
      className="bg-canvas text-ink"
      style={{ "--sidebar-slot": `${slotWidth}px` } as CSSProperties}
    >
      <a
        className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[100] focus:rounded-control focus:bg-accent focus:px-4 focus:py-2 focus:text-sm focus:text-white"
        href="#main"
        onClick={(event) => {
          event.preventDefault();
          mainRef.current?.focus();
        }}
      >
        跳到主要内容
      </a>

      <header
        ref={headerRef}
        className={cn(
          "fixed inset-x-0 top-0 z-50 flex h-14 items-center border-b border-line bg-surface",
          isWorkbench ? "pr-2.5" : "pr-3 sm:pr-6 lg:pr-8",
        )}
      >
        <div
          data-header-brand=""
          className={cn(
            "hidden h-full shrink-0 items-center overflow-hidden border-r border-line transition-[width] lg:flex",
            SIDEBAR_DURATION,
            SIDEBAR_EASE,
          )}
          style={{ width: slotWidth }}
        >
          <Link
            className={cn(
              "flex h-9 w-full items-center overflow-hidden rounded-control text-ink transition-colors hover:bg-surface-muted",
              pinned ? "px-[18px]" : "justify-center",
            )}
            to="/workbench"
            aria-label="电商采集首页"
          >
            <span
              className={cn(
                "flex h-7 w-7 shrink-0 origin-left items-center justify-center transition-transform",
                SIDEBAR_DURATION,
                SIDEBAR_EASE_SOFT,
                pinned ? "scale-100" : "scale-[0.84]",
              )}
            >
              <AppMark />
            </span>
            <span
              className={cn(
                "overflow-hidden whitespace-nowrap text-[15px] font-semibold tracking-[0.01em] transition-[max-width,padding]",
                SIDEBAR_DURATION,
                SIDEBAR_EASE_SOFT,
                pinned ? "max-w-[160px] pl-2.5" : "max-w-0 pl-0",
              )}
              aria-hidden={!pinned || undefined}
            >
              电商采集
            </span>
          </Link>
        </div>

        <div
          data-header-brand=""
          className="flex shrink-0 items-center gap-1 lg:hidden"
        >
          <button
            ref={mobileTriggerRef}
            type="button"
            className="flex h-10 w-10 shrink-0 items-center justify-center rounded-control text-ink-2 transition-colors hover:bg-surface-muted hover:text-ink"
            aria-label="打开导航菜单"
            aria-expanded={mobileOpen}
            aria-controls="mobile-sidebar"
            onClick={openMobile}
          >
            <Menu size={20} aria-hidden="true" />
          </button>
          <Link
            className="flex shrink-0 items-center gap-2 rounded-control text-ink"
            to="/workbench"
            aria-label="电商采集首页"
          >
            <AppMark />
            <span className="hidden truncate text-[15px] font-semibold tracking-[0.01em] sm:inline">
              电商采集
            </span>
          </Link>
        </div>

        <div className="ml-1 flex min-w-0 shrink items-center lg:ml-2">
          {shownItems.includes("uptime") ? <HeaderUptimeStatus /> : null}
        </div>

        <div className="ml-auto flex shrink-0 items-center gap-2 pl-2">
          <button
            ref={commandButtonRef}
            type="button"
            data-header-command=""
            className="flex h-9 shrink-0 items-center gap-1.5 rounded-control border border-line bg-surface-muted px-2 text-xs text-ink-2 transition-colors hover:border-line-strong hover:bg-surface hover:text-ink"
            aria-label="打开命令面板"
            aria-haspopup="dialog"
            aria-expanded={paletteOpen}
            aria-controls={paletteOpen ? "command-palette" : undefined}
            aria-keyshortcuts="Control+K Meta+K Control+Shift+P Meta+Shift+P"
            title="命令面板（Ctrl+K / Ctrl+Shift+P）"
            onClick={openPalette}
          >
            <Search size={15} aria-hidden="true" />
            <span className="hidden 2xl:inline">命令</span>
            <kbd className="hidden rounded border border-line bg-surface px-1 py-0.5 font-mono text-[10px] text-ink-3 xl:inline">
              Ctrl K
            </kbd>
          </button>
          {shownItems.includes("dev") ? <HeaderDevModeStatus /> : null}
          {shownItems.includes("agent") ? <HeaderAgentStatus /> : null}
          {shownItems.includes("build") ? <HeaderBuildStatus /> : null}
          {shownItems.includes("resources") ? <HeaderResourceStatus /> : null}
          <ServicePill />
          <Suspense
            fallback={
              <span
                aria-hidden="true"
                className="flex h-9 w-9 shrink-0 items-center justify-center"
              />
            }
          >
            <ThemeMenu />
          </Suspense>
          {collapsedItems.length ? (
            <Suspense fallback={<HeaderMorePlaceholder />}>
              <HeaderMoreMenu groups={moreGroups} triggerRef={moreButtonRef} />
            </Suspense>
          ) : null}
        </div>

        {/*
          页眉状态项的隐藏测量行：固定定位、不参与文档滚动宽度，
          让每一项在任何宽度下都能量到自然尺寸；读屏与键盘不可达。
        */}
        <div
          data-header-measure-root=""
          aria-hidden="true"
          inert
          className="pointer-events-none fixed top-0 left-0 flex w-max min-w-max items-center gap-2 opacity-0 [&>*]:shrink-0"
        >
          <HeaderUptimeStatus measure />
          <HeaderDevModeStatus measure />
          <HeaderAgentStatus measure />
          <HeaderBuildStatus measure />
          <HeaderResourceStatus measure />
          <span
            data-header-more-measure=""
            className="flex h-9 w-9 shrink-0 items-center justify-center rounded-control border border-line bg-surface-muted px-0"
          />
        </div>
      </header>

      {/* The shell owns hover/focus peek; controls inside stay native links/buttons. */}
      {/* eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions */}
      <aside
        id="app-sidebar"
        ref={panelRef}
        aria-label="侧边栏"
        className={cn(
          "fixed bottom-0 left-0 top-14 z-40 hidden overflow-hidden border-r border-line bg-surface transition-[width] lg:block",
          SIDEBAR_DURATION,
          SIDEBAR_EASE,
          peeking && "shadow-overlay",
        )}
        style={{ width: visualWidth }}
        onMouseEnter={handleMouseEnter}
        onMouseLeave={handleMouseLeave}
        onFocusCapture={handleFocus}
        onBlurCapture={handleBlur}
        onKeyDown={handleKeyDown}
      >
        <div className="flex h-full flex-col">
          <SidebarNav
            expanded={visualOpen}
            idPrefix="desktop"
            allowHoverBranches
            onNavigate={() => {
              if (!pinned) setFocused(false);
            }}
          />

          <div className="border-t border-line px-3 py-3">
            <button
              ref={toggleRef}
              type="button"
              className="flex h-9 w-full items-center gap-2.5 overflow-hidden rounded-control px-2.5 text-sm text-ink-2 transition-colors hover:bg-surface-muted hover:text-ink"
              aria-expanded={visualOpen}
              aria-controls="app-sidebar"
              aria-label={toggleLabel}
              title={toggleLabel}
              onClick={togglePinned}
            >
              <span
                className="flex h-5 w-5 shrink-0 items-center justify-center text-ink-3"
                aria-hidden="true"
              >
                {pinned ? <PanelLeftClose size={17} /> : <PanelLeftOpen size={17} />}
              </span>
              <span
                className={cn(
                  "overflow-hidden whitespace-nowrap transition-transform",
                  SIDEBAR_DURATION,
                  SIDEBAR_EASE_SOFT,
                  visualOpen ? "translate-x-0" : "-translate-x-1",
                )}
                aria-hidden={!visualOpen || undefined}
              >
                {toggleLabel}
              </span>
            </button>
          </div>
        </div>
      </aside>

      {mobileOpen ? (
        <div className="fixed inset-0 z-[60] lg:hidden">
          <button
            type="button"
            tabIndex={-1}
            aria-hidden="true"
            className="animate-overlay-in absolute inset-0 bg-ink/35"
            onClick={closeMobile}
          />
          {/* eslint-disable-next-line jsx-a11y/no-noninteractive-element-interactions */}
          <aside
            id="mobile-sidebar"
            ref={mobilePanelRef}
            role="dialog"
            aria-modal="true"
            aria-label="导航菜单"
            className="animate-menu-in absolute inset-y-0 left-0 flex w-[min(320px,calc(100vw-48px))] flex-col border-r border-line bg-surface shadow-overlay"
            onKeyDown={handleMobileKeyDown}
          >
            <div className="flex h-14 items-center justify-between gap-3 border-b border-line px-4">
              <Link
                className="flex min-w-0 items-center gap-2.5 rounded-control text-ink"
                to="/workbench"
                aria-label="电商采集首页"
                onClick={closeMobile}
              >
                <AppMark />
                <span className="truncate text-[15px] font-semibold tracking-[0.01em]">
                  电商采集
                </span>
              </Link>
              <button
                ref={mobileCloseRef}
                type="button"
                className="flex h-10 w-10 shrink-0 items-center justify-center rounded-control text-ink-3 hover:bg-surface-muted hover:text-ink"
                aria-label="关闭导航菜单"
                onClick={closeMobile}
              >
                <X size={18} aria-hidden="true" />
              </button>
            </div>
            <SidebarNav expanded idPrefix="mobile" onNavigate={closeMobile} />
            <div className="border-t border-line px-4 py-3">
              <p className="text-xs leading-5 text-ink-3">
                本地单用户工作台；服务地址由当前浏览器决定。
              </p>
            </div>
          </aside>
        </div>
      ) : null}

      <main
        id="main"
        ref={mainRef}
        className={cn(
          "min-h-screen pt-14 transition-none lg:ml-[var(--sidebar-slot)] lg:transition-[margin-left]",
          SIDEBAR_DURATION,
          SIDEBAR_EASE,
        )}
        tabIndex={-1}
      >
        <div
          className={cn(
            "w-full",
            !isWorkbench && "mx-auto max-w-[1560px] px-4 py-6 sm:px-6 lg:px-8 lg:py-8",
          )}
        >
          <PreviewSettingsProvider>
            <PagePreviewProvider>
              <Outlet />
            </PagePreviewProvider>
          </PreviewSettingsProvider>
        </div>
      </main>

      <CommandPalette
        key={paletteSession}
        open={paletteOpen}
        commands={commands}
        onOpenChange={setPaletteOpen}
        onReturnFocus={() => commandButtonRef.current?.focus()}
      />

      <ConfirmActionDialog
        open={logoutOpen}
        title="退出登录？"
        description="当前浏览器会话会结束；如果已启用访问密钥，下次访问需要重新登录。"
        consequence="不会停止正在运行的任务或构建。"
        confirmLabel="退出登录"
        tone="danger"
        busy={logoutBusy}
        error={logoutError}
        onOpenChange={(next) => {
          if (logoutBusy) return;
          setLogoutOpen(next);
          if (!next) setLogoutError("");
        }}
        onConfirm={handleLogout}
        onCloseFocus={() => commandButtonRef.current?.focus()}
      />

      <Toast toast={toast} onDismiss={dismissToast} />
    </div>
  );
}
