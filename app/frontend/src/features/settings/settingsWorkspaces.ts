export interface SettingsWorkspace {
  key: string;
  path: string;
  label: string;
  description: string;
  summary: string;
}

export const SETTINGS_WORKSPACES: SettingsWorkspace[] = [
  {
    key: "overview",
    path: "/settings",
    label: "设置总览",
    description: "先看服务、访问和资源摘要，再进入具体设置工作区。",
    summary: "系统概况与需要关注的状态",
  },
  {
    key: "access",
    path: "/settings/access",
    label: "访问与认证",
    description: "管理局域网访问、本机开发免登录和访问密钥。",
    summary: "局域网、登录与访问密钥",
  },
  {
    key: "runtime",
    path: "/settings/runtime",
    label: "资源与运行",
    description: "查看 CPU、内存、磁盘与队列状态；并发槽位保存的是下次启动值。",
    summary: "实时资源、任务与构建槽位",
  },
  {
    key: "collection",
    path: "/settings/collection",
    label: "采集计划",
    description: "设置正式采集默认上限，以及没有站点级覆盖时的默认速率。",
    summary: "正式采集上限与站点速率",
  },
  {
    key: "display",
    path: "/settings/display",
    label: "图片与预览",
    description: "管理图片加载出口、列表缩略图和实时数据预览行为。",
    summary: "图片代理、缩略图与预览条数",
  },
  {
    key: "data",
    path: "/settings/data",
    label: "数据与环境",
    description:
      "查看数据库、输出和规则路径、回收站与运行环境，并调整构建 trace 保留上限。",
    summary: "路径、回收站、Trace 限制与环境",
  },
];

export function isSettingsWorkspacePath(pathname: string): boolean {
  return SETTINGS_WORKSPACES.some((workspace) => workspace.path === pathname);
}
