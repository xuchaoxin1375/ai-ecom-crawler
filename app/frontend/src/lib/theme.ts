import { useCallback, useEffect, useState } from "react";
import { flushSync } from "react-dom";

/**
 * 应用级主题：跟随系统（默认）／深色／浅色三态。
 *
 * documentElement 的 data-theme 实际生效值由模式与系统偏好共同决定；
 * 深色令牌只覆盖语义变量（见 styles/index.css 的 :root[data-theme="dark"]）。
 * 切换时可用 View Transitions 圆形涟漪从触发点扩散揭示新主题，
 * 不支持或减弱动效时瞬时切换。
 */

export type ThemeMode = "system" | "dark" | "light";

export const THEME_STORAGE_KEY = "ecom.theme.v1";

export const THEME_MODE_LABELS: Record<ThemeMode, string> = {
  system: "跟随系统",
  dark: "深色",
  light: "浅色",
};

export function isThemeMode(value: unknown): value is ThemeMode {
  return value === "system" || value === "dark" || value === "light";
}

export function readThemeMode(): ThemeMode {
  try {
    const stored = localStorage.getItem(THEME_STORAGE_KEY);
    return isThemeMode(stored) ? stored : "system";
  } catch {
    return "system";
  }
}

export function systemPrefersDark(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-color-scheme: dark)").matches
  );
}

export function effectiveDark(mode: ThemeMode, systemDark: boolean): boolean {
  return mode === "dark" || (mode === "system" && systemDark);
}

/** 把生效主题写到 <html data-theme> 并持久化模式；返回是否深色。 */
export function applyThemeDocument(mode: ThemeMode, systemDark: boolean): boolean {
  const dark = effectiveDark(mode, systemDark);
  document.documentElement.dataset.theme = dark ? "dark" : "light";
  try {
    localStorage.setItem(THEME_STORAGE_KEY, mode);
  } catch {
    // 持久化不可用时仍可切换本次会话主题。
  }
  return dark;
}

export function prefersReducedMotion(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

interface RippleViewTransition {
  ready: Promise<void>;
  finished: Promise<void>;
}

type StartViewTransition = (callback: () => void) => RippleViewTransition;

/**
 * 圆形涟漪揭示：以触发点为圆心，::view-transition-new(root) 的 clip-path
 * 从 0 扩散到覆盖全屏；无 API 或减弱动效时直接执行 apply。
 */
export function withRippleTransition(
  origin: { x: number; y: number } | undefined,
  apply: () => void,
): void {
  const doc = document as Document & {
    startViewTransition?: StartViewTransition;
  };
  const motionState = document.documentElement.dataset.motion;
  if (
    !origin ||
    prefersReducedMotion() ||
    (motionState !== undefined && motionState !== "full") ||
    typeof doc.startViewTransition !== "function"
  ) {
    apply();
    return;
  }
  const transition = doc.startViewTransition(apply);
  transition.ready
    .then(() => {
      const radius = Math.hypot(
        Math.max(origin.x, window.innerWidth - origin.x),
        Math.max(origin.y, window.innerHeight - origin.y),
      );
      document.documentElement.animate(
        {
          clipPath: [
            `circle(0px at ${origin.x}px ${origin.y}px)`,
            `circle(${radius}px at ${origin.x}px ${origin.y}px)`,
          ],
        },
        {
          duration: 650,
          easing: "cubic-bezier(0.22, 1, 0.36, 1)",
          pseudoElement: "::view-transition-new(root)",
        },
      );
    })
    .catch(() => undefined);
  transition.finished.catch(() => undefined);
}

export function useTheme() {
  const [mode, setModeState] = useState<ThemeMode>(readThemeMode);
  const [systemDark, setSystemDark] = useState(systemPrefersDark);

  useEffect(() => {
    const query = window.matchMedia?.("(prefers-color-scheme: dark)");
    if (!query) return;
    const handler = (event: MediaQueryListEvent) => setSystemDark(event.matches);
    query.addEventListener?.("change", handler);
    return () => query.removeEventListener?.("change", handler);
  }, []);

  useEffect(() => {
    applyThemeDocument(mode, systemDark);
  }, [mode, systemDark]);

  const setMode = useCallback(
    (next: ThemeMode, origin?: { x: number; y: number }) => {
      withRippleTransition(origin, () => {
        flushSync(() => {
          setModeState(next);
        });
        applyThemeDocument(next, systemDark);
      });
    },
    [systemDark],
  );

  return {
    mode,
    systemDark,
    dark: effectiveDark(mode, systemDark),
    setMode,
  };
}
