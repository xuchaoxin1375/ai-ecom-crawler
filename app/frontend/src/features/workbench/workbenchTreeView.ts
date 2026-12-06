export type TreeDensity = "standard" | "compact";

export const TREE_DENSITY_KEY = "ecom.workbench.tree-density.v1";

export function readTreeDensity(): TreeDensity {
  if (typeof window === "undefined") return "standard";
  try {
    return window.localStorage.getItem(TREE_DENSITY_KEY) === "compact"
      ? "compact"
      : "standard";
  } catch {
    return "standard";
  }
}

export function writeTreeDensity(density: TreeDensity): void {
  if (typeof window === "undefined") return;
  try {
    window.localStorage.setItem(TREE_DENSITY_KEY, density);
  } catch {
    // The in-memory density still works when storage is unavailable.
  }
}
