/**
 * A rebuilt `dist` replaces every hashed chunk file. Tabs that loaded the
 * previous build still reference the old names, so the first lazy route they
 * open imports a chunk that no longer exists. Only a full reload can pick up
 * the new build; these helpers keep that reload automatic but bounded so a
 * broken build cannot trap the tab in a reload loop.
 */

const GUARD_KEY = "ecom.stale-build-reload";
const GUARD_WINDOW_MS = 20_000;
const HEALTHY_BOOT_MS = 5_000;

const STALE_CHUNK_PATTERNS = [
  /failed to fetch dynamically imported module/i,
  /error loading dynamically imported module/i,
  /importing a module script failed/i,
  /unable to preload (?:css|module) for/i,
  /loading chunk [\w-]+ failed/i,
];

/** Matches the dynamic-import failures browsers report for missing chunks. */
export function isStaleChunkError(error: unknown): boolean {
  if (error instanceof Error && error.name === "ChunkLoadError") return true;
  const message =
    error instanceof Error ? `${error.name}: ${error.message}` : String(error ?? "");
  return STALE_CHUNK_PATTERNS.some((pattern) => pattern.test(message));
}

/**
 * Reserves the one reload allowed inside the guard window. Split from the
 * navigation call so the guard can be tested without a real browser reload.
 */
export function takeStaleReloadAttempt(now = Date.now()): boolean {
  try {
    const lastAttempt = Number(sessionStorage.getItem(GUARD_KEY) ?? "");
    if (
      Number.isFinite(lastAttempt) &&
      lastAttempt > 0 &&
      now - lastAttempt < GUARD_WINDOW_MS
    ) {
      return false;
    }
    sessionStorage.setItem(GUARD_KEY, String(now));
  } catch {
    // Private mode can hide sessionStorage. Reloading still beats showing a
    // dead page, and the browser throttles rapid navigations on its own.
  }
  return true;
}

/** Reloads for a missing chunk and reports whether a reload was started. */
export function reloadForStaleBuild(now = Date.now()): boolean {
  if (!takeStaleReloadAttempt(now)) return false;
  window.location.reload();
  return true;
}

/**
 * Clears the guard once the reloaded app has stayed up long enough to prove
 * the new build works, so the next rebuild can reload again without waiting
 * out the whole guard window.
 */
export function clearStaleBuildGuardAfterBoot(): void {
  window.setTimeout(() => {
    try {
      sessionStorage.removeItem(GUARD_KEY);
    } catch {
      // Nothing to clear when storage is unavailable.
    }
  }, HEALTHY_BOOT_MS);
}
