import {
  type KeyboardEvent as ReactKeyboardEvent,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from "react";
import { MoreHorizontal } from "lucide-react";
import { createPortal } from "react-dom";
import { positionContextMenu } from "./context-menu";
import {
  RowActionMenuItems,
  useRowActionMenuKeyboard,
  type RowActionGroups,
  type RowActionItem,
} from "./rowActions";

export interface RowContextMenuProps {
  x: number;
  y: number;
  targetLabel: string;
  ariaLabel: string;
  groups: RowActionGroups;
  busy?: boolean;
  focusMode: "pointer" | "keyboard";
  onClose: (restoreFocus: boolean) => void;
}

/**
 * 共享行右键菜单：portal 到 body，按指针坐标翻转夹取；支持方向键/Home/End/
 * Enter/Esc/Tab 与回焦，禁用项显示原因。
 */
export function RowContextMenu({
  x,
  y,
  targetLabel,
  ariaLabel,
  groups,
  busy = false,
  focusMode,
  onClose,
}: RowContextMenuProps) {
  const menuRef = useRef<HTMLDivElement>(null);
  const onCloseRef = useRef(onClose);

  useEffect(() => {
    onCloseRef.current = onClose;
  }, [onClose]);
  const [position, setPosition] = useState<{ left: number; top: number } | null>(null);
  const visibleGroups = useMemo(
    () => groups.filter((group) => group.length > 0),
    [groups],
  );
  const handleKeyDown = useRowActionMenuKeyboard({
    containerRef: menuRef,
    onClose: (restore) => onCloseRef.current(restore),
  });

  useLayoutEffect(() => {
    const menu = menuRef.current;
    if (!menu) return;
    const rect = menu.getBoundingClientRect();
    setPosition(
      positionContextMenu({
        x,
        y,
        width: rect.width,
        height: rect.height,
        viewportWidth: window.innerWidth,
        viewportHeight: window.innerHeight,
      }),
    );
  }, [x, y, visibleGroups.length]);

  useLayoutEffect(() => {
    if (!position) return;
    const menu = menuRef.current;
    if (!menu) return;
    if (focusMode === "keyboard") {
      const first = menu.querySelector<HTMLButtonElement>(
        'button[role="menuitem"]:not(:disabled):not([aria-disabled="true"])',
      );
      (first ?? menu).focus({ preventScroll: true });
    } else {
      menu.focus({ preventScroll: true });
    }
  }, [position, focusMode]);

  useEffect(() => {
    function handlePointerDown(event: PointerEvent) {
      if (!(event.target instanceof Node) || menuRef.current?.contains(event.target)) {
        return;
      }
      onCloseRef.current(false);
    }
    function handleScroll() {
      onCloseRef.current(false);
    }
    function handleResize() {
      onCloseRef.current(false);
    }
    document.addEventListener("pointerdown", handlePointerDown, true);
    document.addEventListener("scroll", handleScroll, true);
    window.addEventListener("resize", handleResize);
    return () => {
      document.removeEventListener("pointerdown", handlePointerDown, true);
      document.removeEventListener("scroll", handleScroll, true);
      window.removeEventListener("resize", handleResize);
    };
  }, []);

  function handleMenuKeyDown(event: ReactKeyboardEvent<HTMLDivElement>) {
    handleKeyDown(event);
  }

  function selectItem(item: RowActionItem) {
    if (busy || item.disabled) return;
    onCloseRef.current(true);
    item.onSelect();
  }

  if (typeof document === "undefined") return null;

  return createPortal(
    <div
      ref={menuRef}
      className="row-context-menu fixed z-[100] w-[248px] animate-menu-in rounded-panel border border-line bg-surface p-1.5 shadow-overlay outline-none"
      role="menu"
      aria-label={ariaLabel}
      tabIndex={-1}
      style={{
        left: position?.left ?? x,
        top: position?.top ?? y,
        visibility: position ? "visible" : "hidden",
      }}
      onKeyDown={handleMenuKeyDown}
    >
      <div className="mb-1 flex min-w-0 items-center gap-1.5 border-b border-line px-2.5 pt-1 pb-2 text-[11px] text-ink-3">
        <MoreHorizontal size={13} aria-hidden="true" />
        <span
          className="min-w-0 overflow-hidden font-mono text-[11px] text-ellipsis whitespace-nowrap text-ink-2"
          title={targetLabel}
        >
          {targetLabel}
        </span>
      </div>
      <RowActionMenuItems
        groups={visibleGroups}
        busy={busy}
        showGroupSeparators
        onSelect={selectItem}
      />
    </div>,
    document.body,
  );
}
