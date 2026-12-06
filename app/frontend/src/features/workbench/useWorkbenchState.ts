import { useQuery } from "@tanstack/react-query";
import { useRef } from "react";
import { getWorkbenchState } from "../../lib/api";

export const WORKBENCH_STATE_KEY = ["workbench-state"] as const;
const POLL_DELAYS = [2_000, 5_000, 10_000, 30_000] as const;

/**
 * Small live state channel for the workbench.
 *
 * The tree and recent list carry structure, names and definitions and should
 * not be refetched every few seconds.  This query only carries task/build
 * states and is safe to poll while the page is visible.
 */
export function useWorkbenchState(nodeId?: string, enabled = true) {
  const failures = useRef(0);
  return useQuery({
    queryKey: nodeId ? [...WORKBENCH_STATE_KEY, nodeId] : WORKBENCH_STATE_KEY,
    queryFn: async ({ signal }) => {
      try {
        const state = await getWorkbenchState(signal, nodeId);
        failures.current = 0;
        return state;
      } catch (error) {
        if (!signal.aborted) failures.current += 1;
        throw error;
      }
    },
    enabled,
    staleTime: 0,
    retry: false,
    refetchOnWindowFocus: "always",
    refetchOnReconnect: "always",
    refetchInterval: () =>
      POLL_DELAYS[Math.min(failures.current, POLL_DELAYS.length - 1)],
    refetchIntervalInBackground: false,
  });
}
