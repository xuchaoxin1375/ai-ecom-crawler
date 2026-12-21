import {
  createContext,
  forwardRef,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
  type AnchorHTMLAttributes,
  type ButtonHTMLAttributes,
  type CSSProperties,
  type KeyboardEvent,
  type MouseEvent,
  type ReactNode,
} from "react";
import { createPortal } from "react-dom";
import { Check, ExternalLink, Image as ImageIcon, Monitor } from "lucide-react";
import { Button } from "../../components/ui/Button";
import { usePreviewDisplaySettings } from "../../lib/previewSettings";
import { PagePreviewWindow } from "./PagePreviewWindow";
import type { PagePreviewTarget } from "./types";

export type { PagePreviewTarget } from "./types";

type MenuActionKey = "internal" | "external";
type MenuIcon = "monitor" | "image" | "external";

interface PagePreviewOpenOptions {
  taskId?: string | null;
  title?: string | null;
  returnFocus?: HTMLElement | null;
}

interface SourceMenuInput {
  href: string;
  taskId?: string | null;
  onBeforeOpen?: () => void;
}

interface ImageMenuInput {
  imageUrl: string;
  onOpenInternal: () => void;
}

interface HoverMenuAction {
  key: MenuActionKey;
  label: string;
  icon: MenuIcon;
  onSelect: () => void;
}

interface HoverMenuState {
  anchor: HTMLElement;
  rect: { left: number; top: number; bottom: number };
  container: HTMLElement | null;
  focusFirst: boolean;
  ariaLabel: string;
  defaultKey: MenuActionKey;
  actions: HoverMenuAction[];
}

export interface PagePreviewContextValue {
  openPagePreview: (url: string, options?: PagePreviewOpenOptions) => void;
  closePagePreview: () => void;
  openSourceMenu: (
    anchor: HTMLElement,
    input: SourceMenuInput,
    options?: { focusFirst?: boolean },
  ) => void;
  openImageMenu: (
    anchor: HTMLElement,
    input: ImageMenuInput,
    options?: { focusFirst?: boolean },
  ) => void;
  closeSourceMenu: () => void;
  scheduleSourceMenuClose: () => void;
}

const PagePreviewContext = createContext<PagePreviewContextValue | null>(null);
const MENU_WIDTH = 236;
const MENU_HEIGHT = 108;
const MENU_HOVER_DELAY = 220;
const MENU_CLOSE_DELAY = 160;

export function usePagePreviewMenu(): PagePreviewContextValue | null {
  return useContext(PagePreviewContext);
}

export function TaskPagePreviewButton({
  url,
  taskId,
}: {
  url: string;
  taskId: string;
}) {
  const preview = usePagePreviewMenu();
  if (!preview) return null;
  return (
    <Button
      variant="ghost"
      size="sm"
      className="size-9 shrink-0 px-0 lg:size-7"
      aria-label="内部预览商品页"
      title="内部预览商品页"
      onClick={(event) =>
        preview.openPagePreview(url, { taskId, returnFocus: event.currentTarget })
      }
    >
      <Monitor size={14} aria-hidden="true" />
    </Button>
  );
}

function menuLayout(
  menu: HoverMenuState,
): { portal: HTMLElement; style: CSSProperties } | null {
  if (menu.container) {
    if (!menu.container.isConnected) return null;
    const base = menu.container.getBoundingClientRect();
    let left = menu.rect.left - base.left;
    let top = menu.rect.bottom - base.top + 6;
    if (top + MENU_HEIGHT > base.height - 8) {
      top = menu.rect.top - base.top - MENU_HEIGHT - 6;
    }
    left = Math.min(Math.max(8, left), Math.max(8, base.width - MENU_WIDTH - 8));
    top = Math.max(8, top);
    return {
      portal: menu.container,
      style: {
        position: "absolute",
        left,
        top,
        width: MENU_WIDTH,
        zIndex: 60,
      },
    };
  }
  const left = Math.min(
    Math.max(8, menu.rect.left),
    Math.max(8, window.innerWidth - MENU_WIDTH - 8),
  );
  let top = menu.rect.bottom + 6;
  if (top + MENU_HEIGHT > window.innerHeight - 8) {
    top = menu.rect.top - MENU_HEIGHT - 6;
  }
  top = Math.max(8, top);
  return {
    portal: document.body,
    style: {
      position: "fixed",
      left,
      top,
      width: MENU_WIDTH,
      zIndex: 80,
    },
  };
}

function menuIcon(icon: MenuIcon) {
  if (icon === "monitor") {
    return <Monitor size={14} className="shrink-0 text-ink-3" aria-hidden="true" />;
  }
  if (icon === "image") {
    return <ImageIcon size={14} className="shrink-0 text-ink-3" aria-hidden="true" />;
  }
  return <ExternalLink size={14} className="shrink-0 text-ink-3" aria-hidden="true" />;
}

function HoverMenu({
  menu,
  style,
  onEnter,
  onLeave,
  onDismiss,
  onSelect,
}: {
  menu: HoverMenuState;
  style: CSSProperties;
  onEnter: () => void;
  onLeave: () => void;
  onDismiss: () => void;
  onSelect: (action: HoverMenuAction) => void;
}) {
  const menuRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!menu.focusFirst) return;
    const first = menuRef.current?.querySelector<HTMLButtonElement>("[role=menuitem]");
    first?.focus();
  }, [menu.focusFirst]);

  const handleKeyDown = (event: KeyboardEvent<HTMLDivElement>) => {
    const items = Array.from(
      menuRef.current?.querySelectorAll<HTMLButtonElement>("[role=menuitem]") ?? [],
    );
    const index = items.indexOf(document.activeElement as HTMLButtonElement);
    if (event.key === "Escape") {
      event.preventDefault();
      event.stopPropagation();
      onDismiss();
      return;
    }
    if (event.key === "Tab") {
      event.preventDefault();
      onDismiss();
      return;
    }
    if (event.key === "ArrowDown") {
      event.preventDefault();
      items[(index + 1) % items.length]?.focus();
      return;
    }
    if (event.key === "ArrowUp") {
      event.preventDefault();
      items[(index - 1 + items.length) % items.length]?.focus();
    }
  };

  const itemClass =
    "flex w-full items-center gap-2 rounded-control px-2.5 py-2 text-left text-xs text-ink transition-colors hover:bg-surface-muted focus:bg-surface-muted focus:outline-none";

  return (
    <div
      ref={menuRef}
      role="menu"
      aria-label={menu.ariaLabel}
      tabIndex={-1}
      className="rounded-panel border border-line bg-surface p-1 shadow-overlay"
      style={style}
      onMouseEnter={onEnter}
      onMouseLeave={onLeave}
      onKeyDown={handleKeyDown}
    >
      {menu.actions.map((action) => (
        <button
          key={action.key}
          type="button"
          role="menuitem"
          tabIndex={-1}
          className={itemClass}
          onClick={() => onSelect(action)}
        >
          {menuIcon(action.icon)}
          <span className="min-w-0 flex-1">{action.label}</span>
          {menu.defaultKey === action.key ? (
            <>
              <Check size={13} className="shrink-0 text-accent" aria-hidden="true" />
              <span className="sr-only">默认</span>
            </>
          ) : null}
        </button>
      ))}
    </div>
  );
}

export function PagePreviewProvider({ children }: { children: ReactNode }) {
  const { sourceLinkMode } = usePreviewDisplaySettings();
  const [target, setTarget] = useState<PagePreviewTarget | null>(null);
  const [menu, setMenu] = useState<HoverMenuState | null>(null);
  const returnFocusRef = useRef<HTMLElement | null>(null);
  const closeTimerRef = useRef<number | null>(null);

  const cancelMenuClose = useCallback(() => {
    if (closeTimerRef.current !== null) {
      window.clearTimeout(closeTimerRef.current);
      closeTimerRef.current = null;
    }
  }, []);

  const closeSourceMenu = useCallback(() => {
    cancelMenuClose();
    setMenu(null);
  }, [cancelMenuClose]);

  const scheduleSourceMenuClose = useCallback(() => {
    cancelMenuClose();
    closeTimerRef.current = window.setTimeout(() => {
      setMenu(null);
      closeTimerRef.current = null;
    }, MENU_CLOSE_DELAY);
  }, [cancelMenuClose]);

  const openPagePreview = useCallback(
    (url: string, options?: PagePreviewOpenOptions) => {
      const active =
        typeof document !== "undefined"
          ? (document.activeElement as HTMLElement | null)
          : null;
      returnFocusRef.current = options?.returnFocus ?? active;
      setTarget({
        url,
        taskId: options?.taskId ?? null,
        title: options?.title ?? null,
      });
    },
    [],
  );

  const openMenuAt = useCallback(
    (
      anchor: HTMLElement,
      options: { focusFirst?: boolean },
      content: Omit<HoverMenuState, "anchor" | "rect" | "container" | "focusFirst">,
    ) => {
      cancelMenuClose();
      const rect = anchor.getBoundingClientRect();
      setMenu({
        ...content,
        anchor,
        rect: { left: rect.left, top: rect.top, bottom: rect.bottom },
        container: anchor.closest<HTMLElement>('[role="dialog"]'),
        focusFirst: Boolean(options.focusFirst),
      });
    },
    [cancelMenuClose],
  );

  const openSourceMenu = useCallback(
    (
      anchor: HTMLElement,
      input: SourceMenuInput,
      options?: { focusFirst?: boolean },
    ) => {
      openMenuAt(anchor, options ?? {}, {
        ariaLabel: "打开来源页方式",
        defaultKey: sourceLinkMode === "window" ? "internal" : "external",
        actions: [
          {
            key: "internal",
            label: "内部窗口预览",
            icon: "monitor",
            onSelect: () => {
              input.onBeforeOpen?.();
              openPagePreview(input.href, {
                taskId: input.taskId,
                returnFocus: anchor,
              });
            },
          },
          {
            key: "external",
            label: "新标签页打开",
            icon: "external",
            onSelect: () => window.open(input.href, "_blank", "noopener,noreferrer"),
          },
        ],
      });
    },
    [openMenuAt, openPagePreview, sourceLinkMode],
  );

  const openImageMenu = useCallback(
    (
      anchor: HTMLElement,
      input: ImageMenuInput,
      options?: { focusFirst?: boolean },
    ) => {
      openMenuAt(anchor, options ?? {}, {
        ariaLabel: "打开图片方式",
        defaultKey: sourceLinkMode === "window" ? "internal" : "external",
        actions: [
          {
            key: "internal",
            label: "弹窗内预览",
            icon: "image",
            onSelect: input.onOpenInternal,
          },
          {
            key: "external",
            label: "新标签页打开原图",
            icon: "external",
            onSelect: () =>
              window.open(input.imageUrl, "_blank", "noopener,noreferrer"),
          },
        ],
      });
    },
    [openMenuAt, sourceLinkMode],
  );

  const closePagePreview = useCallback(() => {
    const focus = returnFocusRef.current;
    setTarget(null);
    window.setTimeout(() => {
      if (focus?.isConnected) {
        focus.focus();
        return;
      }
      document.getElementById("main")?.focus();
    }, 0);
  }, []);

  useEffect(() => {
    if (!menu) return;
    const close = () => closeSourceMenu();
    window.addEventListener("scroll", close, true);
    window.addEventListener("resize", close);
    return () => {
      window.removeEventListener("scroll", close, true);
      window.removeEventListener("resize", close);
    };
  }, [menu, closeSourceMenu]);

  useEffect(
    () => () => {
      cancelMenuClose();
    },
    [cancelMenuClose],
  );

  const handleSelect = useCallback(
    (action: HoverMenuAction) => {
      closeSourceMenu();
      action.onSelect();
    },
    [closeSourceMenu],
  );

  const dismissMenu = useCallback(() => {
    const anchor = menu?.anchor;
    closeSourceMenu();
    anchor?.focus();
  }, [menu, closeSourceMenu]);

  const contextValue = useMemo(
    () => ({
      openPagePreview,
      closePagePreview,
      openSourceMenu,
      openImageMenu,
      closeSourceMenu,
      scheduleSourceMenuClose,
    }),
    [
      openPagePreview,
      closePagePreview,
      openSourceMenu,
      openImageMenu,
      closeSourceMenu,
      scheduleSourceMenuClose,
    ],
  );
  const layout = menu ? menuLayout(menu) : null;

  return (
    <PagePreviewContext.Provider value={contextValue}>
      {children}
      {target
        ? createPortal(
            <PagePreviewWindow
              key={`${target.url}|${target.taskId ?? ""}`}
              target={target}
              onClose={closePagePreview}
            />,
            document.body,
          )
        : null}
      {menu && layout
        ? createPortal(
            <HoverMenu
              menu={menu}
              style={layout.style}
              onEnter={cancelMenuClose}
              onLeave={scheduleSourceMenuClose}
              onDismiss={dismissMenu}
              onSelect={handleSelect}
            />,
            layout.portal,
          )
        : null}
    </PagePreviewContext.Provider>
  );
}

export interface PagePreviewLinkProps extends AnchorHTMLAttributes<HTMLAnchorElement> {
  href: string;
  taskId?: string | null;
  onBeforeOpen?: () => void;
  /** Render a plain new-tab link without the preview hover menu. */
  plain?: boolean;
}

export const PagePreviewLink = forwardRef<HTMLAnchorElement, PagePreviewLinkProps>(
  function PagePreviewLink(
    {
      href,
      taskId,
      onBeforeOpen,
      plain = false,
      onClick,
      onMouseEnter,
      onMouseLeave,
      onKeyDown,
      children,
      ...props
    },
    ref,
  ) {
    const context = useContext(PagePreviewContext);
    const { sourceLinkMode } = usePreviewDisplaySettings();
    const hoverTimerRef = useRef<number | null>(null);

    const clearHover = () => {
      if (hoverTimerRef.current !== null) {
        window.clearTimeout(hoverTimerRef.current);
        hoverTimerRef.current = null;
      }
    };

    useEffect(
      () => () => {
        if (hoverTimerRef.current !== null) {
          window.clearTimeout(hoverTimerRef.current);
        }
      },
      [],
    );

    if (plain) {
      return (
        <a
          ref={ref}
          href={href}
          target="_blank"
          rel="noreferrer"
          onClick={onClick}
          onMouseEnter={onMouseEnter}
          onMouseLeave={onMouseLeave}
          onKeyDown={onKeyDown}
          {...props}
        >
          {children}
        </a>
      );
    }

    const openMenu = (anchor: HTMLElement, focusFirst = false) => {
      if (!context) return;
      clearHover();
      context.openSourceMenu(anchor, { href, taskId, onBeforeOpen }, { focusFirst });
    };

    const handleMouseEnter = (event: MouseEvent<HTMLAnchorElement>) => {
      onMouseEnter?.(event);
      if (!context || event.defaultPrevented) return;
      clearHover();
      const anchor = event.currentTarget;
      hoverTimerRef.current = window.setTimeout(() => {
        context.openSourceMenu(anchor, { href, taskId, onBeforeOpen });
        hoverTimerRef.current = null;
      }, MENU_HOVER_DELAY);
    };

    const handleMouseLeave = (event: MouseEvent<HTMLAnchorElement>) => {
      onMouseLeave?.(event);
      clearHover();
      context?.scheduleSourceMenuClose();
    };

    const handleKeyDown = (event: KeyboardEvent<HTMLAnchorElement>) => {
      onKeyDown?.(event);
      if (!context || event.defaultPrevented) return;
      if (event.key === "ArrowDown") {
        event.preventDefault();
        openMenu(event.currentTarget, true);
      } else if (event.key === "Escape") {
        context.closeSourceMenu();
      }
    };

    const handleClick = (event: MouseEvent<HTMLAnchorElement>) => {
      onClick?.(event);
      if (!context || event.defaultPrevented) return;
      clearHover();
      context.closeSourceMenu();
      if (
        event.button !== 0 ||
        event.metaKey ||
        event.ctrlKey ||
        event.shiftKey ||
        event.altKey
      ) {
        return;
      }
      if (sourceLinkMode === "tab") {
        return;
      }
      event.preventDefault();
      const trigger = event.currentTarget;
      onBeforeOpen?.();
      context.openPagePreview(href, { taskId, returnFocus: trigger });
    };

    return (
      <a
        ref={ref}
        href={href}
        target="_blank"
        rel="noreferrer"
        aria-haspopup={context ? "menu" : undefined}
        onClick={handleClick}
        onMouseEnter={handleMouseEnter}
        onMouseLeave={handleMouseLeave}
        onKeyDown={handleKeyDown}
        {...props}
      >
        {children}
      </a>
    );
  },
);
PagePreviewLink.displayName = "PagePreviewLink";

export interface ImagePreviewButtonProps extends Omit<
  ButtonHTMLAttributes<HTMLButtonElement>,
  "onClick"
> {
  imageUrl: string;
  onOpenInternal: () => void;
}

export function ImagePreviewButton({
  imageUrl,
  onOpenInternal,
  onMouseEnter,
  onMouseLeave,
  onKeyDown,
  children,
  ...props
}: ImagePreviewButtonProps) {
  const context = useContext(PagePreviewContext);
  const { sourceLinkMode } = usePreviewDisplaySettings();
  const hoverTimerRef = useRef<number | null>(null);

  const clearHover = () => {
    if (hoverTimerRef.current !== null) {
      window.clearTimeout(hoverTimerRef.current);
      hoverTimerRef.current = null;
    }
  };

  useEffect(
    () => () => {
      if (hoverTimerRef.current !== null) {
        window.clearTimeout(hoverTimerRef.current);
      }
    },
    [],
  );

  const openMenu = (anchor: HTMLElement, focusFirst = false) => {
    if (!context || !imageUrl) return;
    clearHover();
    context.openImageMenu(anchor, { imageUrl, onOpenInternal }, { focusFirst });
  };

  const handleMouseEnter = (event: MouseEvent<HTMLButtonElement>) => {
    onMouseEnter?.(event);
    if (!context || event.defaultPrevented || !imageUrl) return;
    clearHover();
    const anchor = event.currentTarget;
    hoverTimerRef.current = window.setTimeout(() => {
      context.openImageMenu(anchor, { imageUrl, onOpenInternal });
      hoverTimerRef.current = null;
    }, MENU_HOVER_DELAY);
  };

  const handleMouseLeave = (event: MouseEvent<HTMLButtonElement>) => {
    onMouseLeave?.(event);
    clearHover();
    context?.scheduleSourceMenuClose();
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLButtonElement>) => {
    onKeyDown?.(event);
    if (!context || event.defaultPrevented) return;
    if (event.key === "ArrowDown") {
      event.preventDefault();
      openMenu(event.currentTarget, true);
    } else if (event.key === "Escape") {
      context.closeSourceMenu();
    }
  };

  const handleClick = (event: MouseEvent<HTMLButtonElement>) => {
    if (!context) {
      onOpenInternal();
      return;
    }
    clearHover();
    context.closeSourceMenu();
    if (event.ctrlKey || event.metaKey) {
      event.preventDefault();
      if (imageUrl) {
        window.open(imageUrl, "_blank", "noopener,noreferrer");
      }
      return;
    }
    if (sourceLinkMode === "window" || !imageUrl) {
      event.preventDefault();
      onOpenInternal();
      return;
    }
    event.preventDefault();
    window.open(imageUrl, "_blank", "noopener,noreferrer");
  };

  return (
    <button
      type="button"
      aria-haspopup={context && imageUrl ? "menu" : undefined}
      onClick={handleClick}
      onMouseEnter={handleMouseEnter}
      onMouseLeave={handleMouseLeave}
      onKeyDown={handleKeyDown}
      {...props}
    >
      {children}
    </button>
  );
}
