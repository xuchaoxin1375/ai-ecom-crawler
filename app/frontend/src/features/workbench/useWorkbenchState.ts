import { useQuery } from "@tanstack/react-query";
import { useEffect, useRef } from "react";
import { getWorkbenchState, type WorkbenchStatePayload } from "../../lib/api";
import { workbenchStatePollMs } from "./workbenchPolling";

export const WORKBENCH_STATE_KEY = ["workbench-state"] as const;

export interface UseWorkbenchStateOptions {
  fastConfirmUntil?: number;
  control?: {
    beginQueryFetch: () => number;
    reconcileStateData: (payload: WorkbenchStatePayload, seq: number) => void;
  };
}

/**
 * Small live state channel for the workbench.
 *
 * The tree and recent list carry structure, names and definitions and should
 * not be refetched every few seconds.  This query only carries task/build
 * states and is safe to poll while the page is visible.
 */
export function useWorkbenchState(
  nodeId?: string,
  enabled = true,
  options: UseWorkbenchStateOptions = {},
) {
  const failures = useRef(0);
  const fastConfirmUntil = options.fastConfirmUntil ?? 0;
  useEffect(() => {
    failures.current = 0;
  }, [nodeId, enabled]);
  return useQuery({
    queryKey: nodeId ? [...WORKBENCH_STATE_KEY, nodeId] : WORKBENCH_STATE_KEY,
    queryFn: async ({ signal }) => {
      // Order reads at dispatch, before another run in the batch can acknowledge.
      const seq = options.control?.beginQueryFetch();
      try {
        const state = await getWorkbenchState(signal, nodeId);
        if (!signal.aborted) {
          failures.current = 0;
          if (seq !== undefined) options.control?.reconcileStateData(state, seq);
        }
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
      workbenchStatePollMs({
        failures: failures.current,
        fastConfirmUntil,
      }),
    refetchIntervalInBackground: false,
  });
}
