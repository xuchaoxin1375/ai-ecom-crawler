import { useOutletContext } from "react-router-dom";
import type { SystemInfo } from "../../lib/api";

export interface SettingsOutletContext {
  system: SystemInfo;
  readOnly: boolean;
  autoRefreshPaused: boolean;
  setAutoRefreshPaused: (paused: boolean) => void;
  refreshing: boolean;
  refresh: () => void;
  dataUpdatedAt: number;
}

export function useSettingsOutlet(): SettingsOutletContext {
  return useOutletContext<SettingsOutletContext>();
}
