import { RefreshCw } from "lucide-react";
import { Button } from "../../components/ui/Button";
import { PageHeader } from "../../components/ui/PageHeader";
import { formatTime } from "../../lib/format";
import { SettingsWorkspaceNav } from "./SettingsWorkspaceNav";
import { useSettingsOutlet } from "./settingsContext";

export function SettingsPageHeader({
  title,
  description,
}: {
  title: string;
  description: string;
}) {
  const { autoRefreshPaused, refreshing, refresh, dataUpdatedAt } = useSettingsOutlet();

  return (
    <div className="space-y-4">
      <PageHeader
        eyebrow="系统设置"
        title={title}
        description={description}
        actions={
          <div className="flex flex-col items-stretch gap-1 sm:items-end">
            <Button
              onClick={refresh}
              disabled={refreshing || autoRefreshPaused}
              title={autoRefreshPaused ? "请先重新加载页面" : undefined}
            >
              <RefreshCw
                size={14}
                aria-hidden="true"
                className={refreshing ? "animate-spin" : undefined}
              />
              刷新
            </Button>
            <p className="text-xs text-ink-3">
              {autoRefreshPaused
                ? "自动刷新已暂停"
                : `更新于 ${formatTime(new Date(dataUpdatedAt).toISOString())}`}
            </p>
          </div>
        }
      />
      <SettingsWorkspaceNav />
    </div>
  );
}
