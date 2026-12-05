import { useQuery } from "@tanstack/react-query";

import { getSystemInfo } from "./api";

export const SYSTEM_INFO_INTERVAL_MS = 60_000;

export function useSystemInfo(
  refetchInterval: number | false = SYSTEM_INFO_INTERVAL_MS,
) {
  return useQuery({
    queryKey: ["system"],
    queryFn: ({ signal }) => getSystemInfo(signal),
    refetchInterval,
    staleTime: 5_000,
  });
}
