import { useQuery } from "@tanstack/react-query";
import { getWorkbenchState } from "../../lib/api";

/**
 * Small live state channel for the workbench.
 *
 * The tree and recent list carry structure, names and definitions and should
 * not be refetched every few seconds.  This query only carries task/build
 * states and is safe to poll while the page is visible.
 */
export function useWorkbenchState(enabled = true) {
  return useQuery({
    queryKey: ["workbench-state"],
    queryFn: ({ signal }) => getWorkbenchState(signal),
    enabled,
    refetchInterval: 2_000,
    refetchIntervalInBackground: false,
  });
}
