import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { Navigate, Outlet, useLocation } from "react-router-dom";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { getSystemInfo } from "../../lib/api";
import { useManualRefresh } from "../../lib/liveRefresh";
import type { SettingsOutletContext } from "./settingsContext";

const AUTO_REFRESH_MS = 60_000;

export function SettingsLayout() {
  const location = useLocation();
  const queryClient = useQueryClient();
  const [autoRefreshPaused, setAutoRefreshPaused] = useState(false);
  const { refreshing, runRefresh } = useManualRefresh();
  const query = useQuery({
    queryKey: ["system"],
    queryFn: ({ signal }) => getSystemInfo(signal),
    refetchInterval: autoRefreshPaused ? false : AUTO_REFRESH_MS,
    refetchOnWindowFocus: false,
  });

  if (
    location.pathname === "/settings" &&
    new URLSearchParams(location.search).get("focus") === "resources"
  ) {
    return <Navigate to="/settings/runtime" replace />;
  }

  if (query.isPending) {
    return (
      <p className="py-6 text-sm text-ink-2" role="status">
        正在读取系统设置…
      </p>
    );
  }

  if (query.isError || !query.data) {
    return (
      <ErrorNotice
        title="读取系统设置失败"
        message={
          query.error instanceof Error ? query.error.message : "服务没有返回系统状态。"
        }
        onRetry={() => void query.refetch()}
      />
    );
  }

  const system = query.data;
  const context: SettingsOutletContext = {
    system,
    readOnly: system.runtime.read_only,
    autoRefreshPaused,
    setAutoRefreshPaused,
    refreshing,
    refresh: () => {
      void runRefresh(async () => {
        await Promise.all([
          queryClient.invalidateQueries({ queryKey: ["system"] }),
          queryClient.invalidateQueries({ queryKey: ["system-metrics"] }),
          queryClient.invalidateQueries({ queryKey: ["collection-policy"] }),
          queryClient.invalidateQueries({ queryKey: ["image-proxy"] }),
          queryClient.invalidateQueries({ queryKey: ["preview-settings"] }),
          queryClient.invalidateQueries({ queryKey: ["build-trace-settings"] }),
          queryClient.invalidateQueries({ queryKey: ["manual-settings"] }),
          queryClient.invalidateQueries({ queryKey: ["trash-summary"] }),
        ]);
      });
    },
    dataUpdatedAt: query.dataUpdatedAt,
  };

  return (
    <div className="mx-auto w-full max-w-5xl space-y-6">
      <Outlet context={context} />
    </div>
  );
}
