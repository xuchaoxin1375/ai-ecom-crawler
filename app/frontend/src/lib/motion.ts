import { useCallback, useEffect, useState } from "react";

/**
 * 动效偏好：跟随系统（默认）／减弱动画／关闭动画三态。
 *
 * documentElement 的 data-motion 为生效值（full/reduced/off）：
 * 系统设为减弱时即使不打开设置，动画也按生效值降级；手动模式持久化覆盖系统。
 * 减弱/关闭的视觉降级由 styles/index.css 的全局规则统一处理。
 */

export type MotionMode = "system" | "reduced" | "off";
export type MotionEffective = "full" | "reduced" | "off";

export const MOTION_STORAGE_KEY = "ecom.motion.v1";

export const MOTION_MODE_LABELS: Record<MotionMode, string> = {
  system: "动画跟随系统",
  reduced: "减弱动画",
  off: "关闭动画",
};

export const MOTION_EFFECTIVE_LABELS: Record<MotionEffective, string> = {
  full: "动画正常",
  reduced: "动画减弱",
  off: "动画关闭",
};

export function isMotionMode(value: unknown): value is MotionMode {
  return value === "system" || value === "reduced" || value === "off";
}

export function readMotionMode(): MotionMode {
  try {
    const stored = localStorage.getItem(MOTION_STORAGE_KEY);
    return isMotionMode(stored) ? stored : "system";
  } catch {
    return "system";
  }
}

export function systemPrefersReducedMotion(): boolean {
  return (
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(prefers-reduced-motion: reduce)").matches
  );
}

export function effectiveMotion(
  mode: MotionMode,
  systemReduced: boolean,
): MotionEffective {
  if (mode === "off") return "off";
  if (mode === "reduced") return "reduced";
  return systemReduced ? "reduced" : "full";
}

/** 把生效动效写到 <html data-motion> 并持久化模式；返回生效值。 */
export function applyMotionDocument(
  mode: MotionMode,
  systemReduced: boolean,
): MotionEffective {
  const effective = effectiveMotion(mode, systemReduced);
  document.documentElement.dataset.motion = effective;
  try {
    localStorage.setItem(MOTION_STORAGE_KEY, mode);
  } catch {
    // 持久化不可用时仍可切换本次会话动效。
  }
  return effective;
}

export function useMotion() {
  const [mode, setModeState] = useState<MotionMode>(readMotionMode);
  const [systemReduced, setSystemReduced] = useState(systemPrefersReducedMotion);
  const effective = effectiveMotion(mode, systemReduced);

  useEffect(() => {
    const query = window.matchMedia?.("(prefers-reduced-motion: reduce)");
    if (!query) return;
    const handler = (event: MediaQueryListEvent) => setSystemReduced(event.matches);
    query.addEventListener?.("change", handler);
    return () => query.removeEventListener?.("change", handler);
  }, []);

  useEffect(() => {
    applyMotionDocument(mode, systemReduced);
  }, [mode, systemReduced]);

  const setMode = useCallback((next: MotionMode) => {
    setModeState(next);
  }, []);

  return { mode, effective, setMode };
}
