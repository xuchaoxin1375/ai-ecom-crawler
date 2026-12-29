import { SETTINGS_WORKSPACES } from "../features/settings/settingsWorkspaces";

/** Document title for a pathname, shared by the app shell. */
export function resolvePageTitle(pathname: string): string {
  if (/^\/tasks\/[^/]+\/manual\/[^/]+/.test(pathname)) return "通用采集";
  if (/^\/tasks\/[^/]+/.test(pathname)) return "运行详情";
  if (/^\/workbench\/tasks\/[^/]+/.test(pathname)) return "任务详情";
  if (/^\/builds\/[^/]+/.test(pathname)) return "构建详情";
  if (pathname.startsWith("/models/subscriptions")) return "订阅用量";
  if (pathname.startsWith("/models")) return "模型配置";
  if (pathname.startsWith("/proxies")) return "代理监控";
  if (pathname.startsWith("/monitor")) return "监视";
  if (pathname.startsWith("/settings/trash")) return "回收站";
  if (pathname.startsWith("/settings")) {
    return (
      SETTINGS_WORKSPACES.find((workspace) => workspace.path === pathname)?.label ??
      "系统设置"
    );
  }
  if (pathname.startsWith("/workbench")) return "任务工作台";
  if (pathname.startsWith("/tasks")) return "Agent 运行记录";
  if (pathname.startsWith("/builds")) return "构建记录";
  return "任务工作台";
}
