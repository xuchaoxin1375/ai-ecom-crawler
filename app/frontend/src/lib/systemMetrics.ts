import { useQuery } from "@tanstack/react-query";

import { getSystemMetrics } from "./api";

export const SYSTEM_METRICS_INTERVAL_MS = 5_000;

export function useSystemMetrics(
  refetchInterval: number | false = SYSTEM_METRICS_INTERVAL_MS,
) {
  return useQuery({
    queryKey: ["system-metrics"],
    queryFn: ({ signal }) => getSystemMetrics(signal),
    refetchInterval,
    staleTime: 3_000,
  });
}
