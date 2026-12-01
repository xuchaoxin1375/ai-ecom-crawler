import { useSyncExternalStore } from "react";

export type CodeTheme = "light" | "contrast";

const STORAGE_KEY = "ecom.code-theme.v1";
const listeners = new Set<() => void>();
let cached: CodeTheme | null = null;

function readTheme(): CodeTheme {
  if (typeof window === "undefined") return "light";
  try {
    return window.localStorage.getItem(STORAGE_KEY) === "contrast"
      ? "contrast"
      : "light";
  } catch {
    return "light";
  }
}

export function getCodeTheme(): CodeTheme {
  if (cached === null) cached = readTheme();
  return cached;
}

export function setCodeTheme(theme: CodeTheme) {
  cached = theme;
  try {
    window.localStorage.setItem(STORAGE_KEY, theme);
  } catch {
    // Keep the in-memory value when storage is unavailable.
  }
  listeners.forEach((listener) => listener());
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  const onStorage = (event: StorageEvent) => {
    if (event.key !== STORAGE_KEY) return;
    cached = readTheme();
    listeners.forEach((item) => item());
  };
  window.addEventListener("storage", onStorage);
  return () => {
    listeners.delete(listener);
    window.removeEventListener("storage", onStorage);
  };
}

export function useCodeTheme(): CodeTheme {
  return useSyncExternalStore(subscribe, getCodeTheme, () => "light");
}
