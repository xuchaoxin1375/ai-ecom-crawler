import {
  useEffect,
  useRef,
  useState,
  type KeyboardEvent,
  type PointerEvent as ReactPointerEvent,
} from "react";
import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  Archive,
  ExternalLink,
  Globe,
  Loader2,
  MoveDiagonal2,
  RefreshCw,
  X,
} from "lucide-react";
import {
  ApiError,
  getPagePreview,
  type PagePreviewProxyRoute,
  type PagePreviewResult,
  type PagePreviewSource,
  type PagePreviewStrategy,
} from "../../lib/api";
import { cn } from "../../lib/cn";
import { formatBytes, formatTime } from "../../lib/format";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import {
  browserViewport,
  clampPreviewRect,
  defaultPreviewRect,
  isNarrowViewport,
  type PreviewRect,
  type PreviewViewport,
} from "./geometry";
import type { PagePreviewTarget } from "./types";
import { RuleTrialDialog } from "./RuleTrialDialog";

const iconButton =
  "flex h-8 w-8 shrink-0 items-center justify-center rounded-control text-ink-3 transition-colors hover:bg-surface-muted hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40 disabled:pointer-events-none disabled:opacity-50";
const segmentButton =
  "h-6 rounded-[5px] px-2 text-[11px] font-medium transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40 disabled:pointer-events-none disabled:opacity-40";
const segmentActive = "bg-surface text-ink shadow-sm";
const segmentIdle = "text-ink-3 hover:text-ink";

const proxyLabels: Record<PagePreviewProxyRoute, string> = {
  task: "任务出口",
  service: "服务出口",
  system: "系统预览代理",
  direct: "直连",
};

function hostOf(value: string): string {
  try {
    return new URL(value).host;
  } catch {
    return value;
  }
}

function blockReasonLabel(
  reason: PagePreviewResult["frame_block_reason"],
): string | null {
  if (reason === "x-frame-options") return "站点禁止内嵌（X-Frame-Options）";
  if (reason === "csp-frame-ancestors") {
    return "站点禁止内嵌（CSP frame-ancestors）";
  }
  return null;
}

interface PagePreviewWindowProps {
  target: PagePreviewTarget;
  onClose: () => void;
}

interface Interaction {
  mode: "move" | "resize";
  startX: number;
  startY: number;
  rect: PreviewRect;
}

const RECT_STORAGE_KEY = "ecom-crawler.page-preview.rect";
const NARROW_TOP_OFFSET = 56;

function readStoredRect(): PreviewRect | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.sessionStorage.getItem(RECT_STORAGE_KEY);
    if (!raw) return null;
    const value = JSON.parse(raw) as Partial<PreviewRect>;
    if (
      [value.x, value.y, value.width, value.height].every(
        (item) => typeof item === "number" && Number.isFinite(item),
      )
    ) {
      return value as PreviewRect;
    }
  } catch {
    return null;
  }
  return null;
}

function storeRect(rect: PreviewRect): void {
  if (typeof window === "undefined") return;
  try {
    window.sessionStorage.setItem(RECT_STORAGE_KEY, JSON.stringify(rect));
  } catch {
    // Geometry persistence is best effort; a blocked storage must not break
    // the preview.
  }
}

export function PagePreviewWindow({ target, onClose }: PagePreviewWindowProps) {
  const [viewport, setViewport] = useState<PreviewViewport>(browserViewport);
  const [rect, setRect] = useState<PreviewRect>(() => {
    const current = browserViewport();
    // Keep a desktop-sized rect even when the window opens on a narrow screen;
    // the renderer uses the full viewport there, and widening the browser later
    // restores this geometry instead of leaving a tiny full-screen rect.
    const desktop = isNarrowViewport(current) ? { width: 1280, height: 800 } : current;
    return clampPreviewRect(readStoredRect() ?? defaultPreviewRect(desktop), desktop);
  });
  const [sourcePreference, setSourcePreference] = useState<PagePreviewSource>("auto");
  const [reloadToken, setReloadToken] = useState(0);
  const [notice, setNotice] = useState<string | null>(null);
  const [strategyOverride, setStrategyOverride] = useState<PagePreviewStrategy | null>(
    null,
  );
  const [frameLoadedKey, setFrameLoadedKey] = useState<string | null>(null);
  const [interacting, setInteracting] = useState(false);
  const interactionRef = useRef<Interaction | null>(null);
  const closeButtonRef = useRef<HTMLButtonElement | null>(null);
  const windowRef = useRef<HTMLElement | null>(null);
  const narrow = isNarrowViewport(viewport);

  const query = useQuery({
    queryKey: [
      "page-preview",
      target.url,
      target.taskId ?? null,
      sourcePreference,
      reloadToken,
    ],
    queryFn: ({ signal }) =>
      getPagePreview(
        {
          url: target.url,
          taskId: target.taskId,
          source: sourcePreference,
        },
        signal,
      ),
    retry: false,
    refetchOnWindowFocus: false,
    staleTime: 0,
    gcTime: 0,
    placeholderData: (previous) => previous,
  });
  const data = query.data ?? null;
  const loading = query.isFetching;
  const error = query.error
    ? query.error instanceof ApiError
      ? query.error.message
      : "原网页抓取失败，请稍后重试。"
    : null;
  const effectiveOverride =
    strategyOverride === "frame" && !data?.frame_allowed ? null : strategyOverride;
  const strategy = effectiveOverride ?? data?.strategy ?? "source";
  const frameAllowed = Boolean(data && data.origin === "live" && data.frame_allowed);
  const archiveAvailable = Boolean(
    data && (data.archive_available || data.origin === "archive"),
  );
  const archiveActive = data?.origin === "archive";
  const displayUrl = data?.final_url ?? target.url;
  const displayTitle =
    data?.title || target.title || hostOf(target.url) || "原网页预览";
  const frameKey = data ? `frame-${data.final_url}-${reloadToken}` : "";
  const frameLoaded = Boolean(frameKey && frameLoadedKey === frameKey);

  useEffect(() => {
    const handleResize = () => {
      const next = browserViewport();
      setViewport(next);
      if (!isNarrowViewport(next)) {
        setRect((current) => clampPreviewRect(current, next));
      }
    };
    window.addEventListener("resize", handleResize);
    return () => window.removeEventListener("resize", handleResize);
  }, []);

  useEffect(() => {
    storeRect(rect);
  }, [rect]);

  useEffect(() => {
    const timer = window.setTimeout(() => closeButtonRef.current?.focus(), 0);
    return () => window.clearTimeout(timer);
  }, []);

  useEffect(() => {
    const handleKeyDown = (event: globalThis.KeyboardEvent) => {
      if (event.key !== "Escape" || !windowRef.current) return;
      const active = document.activeElement;
      if (active && windowRef.current.contains(active)) {
        event.stopPropagation();
        onClose();
      }
    };
    document.addEventListener("keydown", handleKeyDown, true);
    return () => document.removeEventListener("keydown", handleKeyDown, true);
  }, [onClose]);

  useEffect(() => {
    if (!data || strategy !== "frame" || frameLoaded) return;
    const timer = window.setTimeout(() => {
      setStrategyOverride("source");
      setNotice("内嵌页面 12 秒未加载完成，已改用源码渲染。");
    }, 12000);
    return () => window.clearTimeout(timer);
  }, [data, strategy, frameLoaded, reloadToken]);

  useEffect(() => {
    if (!interacting) return;
    const stop = () => {
      interactionRef.current = null;
      setInteracting(false);
    };
    window.addEventListener("pointerup", stop);
    window.addEventListener("pointercancel", stop);
    return () => {
      window.removeEventListener("pointerup", stop);
      window.removeEventListener("pointercancel", stop);
    };
  }, [interacting]);

  const reload = () => {
    setNotice(null);
    setFrameLoadedKey(null);
    setReloadToken((value) => value + 1);
  };

  const switchSource = (next: PagePreviewSource) => {
    if (next === sourcePreference) return;
    setSourcePreference(next);
    setStrategyOverride(null);
    setFrameLoadedKey(null);
    setNotice(null);
  };

  const switchStrategy = (next: PagePreviewStrategy) => {
    if (next === "frame" && !frameAllowed) return;
    setStrategyOverride(next);
    setFrameLoadedKey(null);
    setNotice(null);
  };

  const beginInteraction = (
    mode: Interaction["mode"],
    event: ReactPointerEvent<HTMLElement>,
  ) => {
    if (narrow || event.button !== 0) return;
    if (
      mode === "move" &&
      (event.target as HTMLElement).closest("button, a, input, select, textarea")
    ) {
      return;
    }
    event.preventDefault();
    interactionRef.current = {
      mode,
      startX: event.clientX,
      startY: event.clientY,
      rect,
    };
    setInteracting(true);
    event.currentTarget.setPointerCapture?.(event.pointerId);
  };

  const moveInteraction = (event: ReactPointerEvent<HTMLElement>) => {
    const current = interactionRef.current;
    if (!current) return;
    const dx = event.clientX - current.startX;
    const dy = event.clientY - current.startY;
    const next: PreviewRect =
      current.mode === "move"
        ? {
            ...current.rect,
            x: current.rect.x + dx,
            y: current.rect.y + dy,
          }
        : {
            ...current.rect,
            width: current.rect.width + dx,
            height: current.rect.height + dy,
          };
    setRect(clampPreviewRect(next, viewport));
  };

  const endInteraction = (event: ReactPointerEvent<HTMLElement>) => {
    if (!interactionRef.current) return;
    interactionRef.current = null;
    setInteracting(false);
    event.currentTarget.releasePointerCapture?.(event.pointerId);
  };

  const resizeWithKeyboard = (event: KeyboardEvent<HTMLButtonElement>) => {
    const step = event.shiftKey ? 40 : 10;
    let width = rect.width;
    let height = rect.height;
    if (event.key === "ArrowLeft") width -= step;
    else if (event.key === "ArrowRight") width += step;
    else if (event.key === "ArrowUp") height -= step;
    else if (event.key === "ArrowDown") height += step;
    else return;
    event.preventDefault();
    setRect(
      clampPreviewRect(
        { ...rect, width, height },
        { width: viewport.width, height: viewport.height },
      ),
    );
  };

  const blockReason = data ? blockReasonLabel(data.frame_block_reason) : null;
  let sourceReason: string | null = null;
  if (data && strategy === "source") {
    if (blockReason) {
      sourceReason = blockReason;
    } else if (
      data.origin === "live" &&
      data.proxy_route &&
      data.proxy_route !== "direct"
    ) {
      sourceReason = "经出口代理抓取，已默认源码渲染";
    }
  }
  const proxyLabel =
    strategy === "frame" ? "浏览器直连" : proxyLabels[data?.proxy_route ?? "direct"];
  const frameStyle = narrow
    ? {
        left: 0,
        top: NARROW_TOP_OFFSET,
        width: "100%",
        height: `calc(100% - ${NARROW_TOP_OFFSET}px)`,
      }
    : { left: rect.x, top: rect.y, width: rect.width, height: rect.height };

  return (
    <section
      ref={windowRef}
      role="dialog"
      aria-modal="false"
      aria-label="原网页预览"
      data-testid="page-preview-window"
      className={cn(
        "fixed z-[45] flex flex-col overflow-hidden border border-line bg-surface shadow-overlay",
        narrow ? "rounded-none" : "rounded-overlay",
        interacting && "select-none",
      )}
      style={frameStyle}
    >
      <header
        className={cn(
          "flex shrink-0 flex-col gap-2 border-b border-line px-3 py-2 sm:flex-row sm:items-start sm:justify-between sm:px-4",
          !narrow && "cursor-grab touch-none active:cursor-grabbing",
        )}
        onPointerDown={(event) => beginInteraction("move", event)}
        onPointerMove={moveInteraction}
        onPointerUp={endInteraction}
        onPointerCancel={endInteraction}
      >
        <div className="flex min-w-0 items-start gap-2">
          <Globe size={15} className="mt-0.5 shrink-0 text-ink-3" aria-hidden="true" />
          <div className="min-w-0">
            <p className="truncate text-sm font-semibold text-ink">{displayTitle}</p>
            <p
              className="truncate font-mono text-[10.5px] leading-4 text-ink-3"
              title={displayUrl}
            >
              {displayUrl}
            </p>
          </div>
        </div>
        <div className="flex flex-wrap items-center justify-end gap-1">
          <div
            role="group"
            aria-label="加载策略"
            className="flex items-center rounded-control border border-line bg-surface-muted p-0.5"
          >
            <button
              type="button"
              className={cn(
                segmentButton,
                strategy === "frame" ? segmentActive : segmentIdle,
              )}
              aria-pressed={strategy === "frame"}
              disabled={!frameAllowed || !data}
              title={
                frameAllowed
                  ? "内嵌实时页面（浏览器直连）"
                  : data?.origin === "archive"
                    ? "存档只能源码渲染，请先切换实时抓取"
                    : (blockReason ?? "当前没有可用的内嵌页面")
              }
              onClick={() => switchStrategy("frame")}
            >
              内嵌
            </button>
            <button
              type="button"
              className={cn(
                segmentButton,
                strategy === "source" ? segmentActive : segmentIdle,
              )}
              aria-pressed={strategy === "source"}
              disabled={!data}
              title="源码渲染（服务端出口）"
              onClick={() => switchStrategy("source")}
            >
              源码
            </button>
          </div>
          {archiveAvailable ? (
            <div
              role="group"
              aria-label="页面来源"
              className="flex items-center rounded-control border border-line bg-surface-muted p-0.5"
            >
              <button
                type="button"
                className={cn(
                  segmentButton,
                  archiveActive ? segmentActive : segmentIdle,
                )}
                aria-pressed={archiveActive}
                title="读取抓取时存档"
                onClick={() => switchSource("archive")}
              >
                <Archive size={11} className="mr-1 inline" aria-hidden="true" />
                存档
              </button>
              <button
                type="button"
                className={cn(
                  segmentButton,
                  !archiveActive ? segmentActive : segmentIdle,
                )}
                aria-pressed={!archiveActive}
                title="实时抓取原网页"
                onClick={() => switchSource("live")}
              >
                实时
              </button>
            </div>
          ) : null}
          <button
            type="button"
            className={iconButton}
            aria-label="重新抓取"
            title="重新抓取"
            onClick={reload}
          >
            <RefreshCw size={14} aria-hidden="true" />
          </button>
          <a
            className={iconButton}
            href={displayUrl}
            target="_blank"
            rel="noreferrer"
            aria-label="在新标签页打开"
            title="在新标签页打开"
          >
            <ExternalLink size={14} aria-hidden="true" />
          </a>
          <button
            ref={closeButtonRef}
            type="button"
            className={iconButton}
            aria-label="关闭原网页预览"
            title="关闭"
            onClick={onClose}
          >
            <X size={15} aria-hidden="true" />
          </button>
        </div>
      </header>

      {notice ? (
        <div className="flex shrink-0 items-start gap-2 border-b border-warning/30 bg-warning-soft px-3 py-1.5 text-xs text-warning sm:px-4">
          <AlertTriangle size={13} className="mt-0.5 shrink-0" aria-hidden="true" />
          <span className="min-w-0 flex-1">{notice}</span>
          <button
            type="button"
            className="shrink-0 text-warning/80 hover:text-warning"
            aria-label="关闭提示"
            onClick={() => setNotice(null)}
          >
            <X size={12} aria-hidden="true" />
          </button>
        </div>
      ) : null}

      {error && data ? (
        <div
          role="alert"
          className="flex shrink-0 items-start gap-2 border-b border-danger/30 bg-danger-soft px-3 py-1.5 text-xs text-danger sm:px-4"
        >
          <AlertTriangle size={13} className="mt-0.5 shrink-0" aria-hidden="true" />
          <span className="min-w-0 flex-1">{error}</span>
          <button
            type="button"
            className="shrink-0 font-medium underline"
            onClick={reload}
          >
            重试
          </button>
        </div>
      ) : null}

      <div className="relative min-h-0 flex-1 bg-white">
        {data ? (
          strategy === "frame" ? (
            <iframe
              key={frameKey}
              title="原网页内容"
              src={data.final_url}
              sandbox="allow-scripts allow-same-origin"
              referrerPolicy="no-referrer"
              className="h-full w-full border-0 bg-white"
              onLoad={() => setFrameLoadedKey(frameKey)}
              onError={() => {
                setStrategyOverride("source");
                setNotice("内嵌页面加载失败，已改用源码渲染。");
              }}
            />
          ) : (
            <iframe
              key={`source-${sourcePreference}-${reloadToken}`}
              title="原网页源码渲染"
              srcDoc={data.html}
              sandbox=""
              referrerPolicy="no-referrer"
              className="h-full w-full border-0 bg-white"
            />
          )
        ) : loading ? (
          <div className="flex h-full flex-col items-center justify-center gap-2 text-sm text-ink-3">
            <Loader2 size={20} className="animate-spin" aria-hidden="true" />
            <span>正在抓取原网页…</span>
          </div>
        ) : (
          <div className="flex h-full flex-col items-center justify-center gap-3 px-6 text-center">
            <AlertTriangle size={26} className="text-danger" aria-hidden="true" />
            <div>
              <p className="text-sm font-medium text-ink">原网页没有加载出来</p>
              <p className="mt-1 max-w-md text-xs leading-5 text-ink-3">
                {error ?? "未知错误"}
              </p>
            </div>
            <div className="flex flex-wrap items-center justify-center gap-2">
              <Button size="sm" onClick={reload}>
                重试
              </Button>
              <Button asChild size="sm" variant="ghost">
                <a href={target.url} target="_blank" rel="noreferrer">
                  <ExternalLink size={13} aria-hidden="true" />
                  在新标签页打开
                </a>
              </Button>
            </div>
          </div>
        )}
        {loading && data ? (
          <div className="absolute inset-x-0 top-0 h-0.5 overflow-hidden bg-accent/20">
            <div className="h-full w-1/2 animate-pulse bg-accent" />
          </div>
        ) : null}
        {interacting ? (
          <div className="absolute inset-0 z-10 cursor-grabbing" aria-hidden="true" />
        ) : null}
      </div>

      <footer className="flex shrink-0 flex-wrap items-center gap-x-3 gap-y-1 border-t border-line bg-surface-muted/60 px-3 py-1.5 pr-9 text-[11px] text-ink-3 sm:px-4">
        {data ? (
          <>
            <Badge tone={strategy === "frame" ? "info" : "neutral"} dot={false}>
              {strategy === "frame" ? "内嵌实时页面" : "源码渲染"}
            </Badge>
            <span>
              {archiveActive ? "抓取时存档" : "实时抓取"} ·{" "}
              {formatTime(data.fetched_at)}
            </span>
            <span>HTTP {data.http_status}</span>
            <span>出口 {proxyLabel}</span>
            <span>{formatBytes(data.bytes)}</span>
            {archiveActive &&
            data.archive?.task_id &&
            target.taskId &&
            data.archive.task_id !== target.taskId ? (
              <span>存档任务 {data.archive.task_id}</span>
            ) : null}
            {sourceReason ? <span className="text-warning">{sourceReason}</span> : null}
          </>
        ) : (
          <span>{loading ? "正在读取…" : "未加载"}</span>
        )}
        {target.taskId && (
          <RuleTrialDialog
            loading={loading && !data}
            sample={
              data?.archive?.task_id === target.taskId &&
              data.archive.fetched_at &&
              data.archive.sha256
                ? {
                    taskId: target.taskId,
                    url: target.url,
                    fetchedAt: data.archive.fetched_at,
                    archiveSha256: data.archive.sha256,
                  }
                : null
            }
          />
        )}
      </footer>

      {!narrow ? (
        <button
          type="button"
          className="absolute bottom-0.5 right-0.5 z-20 flex h-6 w-6 cursor-nwse-resize touch-none items-center justify-center rounded text-ink-3 hover:bg-surface-muted hover:text-ink focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent/40"
          aria-label="调整窗口大小"
          title="拖动调整大小；聚焦后可用方向键"
          onPointerDown={(event) => {
            event.stopPropagation();
            beginInteraction("resize", event);
          }}
          onPointerMove={moveInteraction}
          onPointerUp={endInteraction}
          onPointerCancel={endInteraction}
          onKeyDown={resizeWithKeyboard}
        >
          <MoveDiagonal2 size={13} aria-hidden="true" />
        </button>
      ) : null}
    </section>
  );
}
