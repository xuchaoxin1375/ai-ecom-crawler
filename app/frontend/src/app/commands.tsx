export type CommandGroup = "页面" | "操作";

export interface AppCommand {
  id: string;
  label: string;
  group: CommandGroup;
  keywords: string;
  tone?: "danger";
  run: () => void;
}

interface AppCommandOptions {
  navigate: (path: string) => void;
  onCopyLink: () => void;
  onReload: () => void;
  onRequestLogout: () => void;
  readOnly: boolean;
  canLogout: boolean;
}

function pageCommand(
  id: string,
  label: string,
  path: string,
  keywords: string,
  navigate: (path: string) => void,
): AppCommand {
  return {
    id,
    label,
    group: "页面",
    keywords: `${keywords} ${path}`,
    run: () => navigate(path),
  };
}

export function createAppCommands({
  navigate,
  onCopyLink,
  onReload,
  onRequestLogout,
  readOnly,
  canLogout,
}: AppCommandOptions): AppCommand[] {
  const commands: AppCommand[] = [
    pageCommand(
      "page-workbench",
      "任务工作台",
      "/workbench",
      "工作台 任务树 首页 workbench task tree",
      navigate,
    ),
    pageCommand(
      "page-tasks",
      "Agent 运行记录",
      "/tasks",
      "运行 记录 agent runs tasks",
      navigate,
    ),
    pageCommand(
      "page-builds",
      "构建记录",
      "/builds",
      "构建 规则 记录 builds build",
      navigate,
    ),
    pageCommand(
      "page-models",
      "模型配置",
      "/models",
      "模型 供应商 配置 models provider",
      navigate,
    ),
    pageCommand(
      "page-subscriptions",
      "订阅用量",
      "/models/subscriptions",
      "订阅 用量 额度 go opencode commandcode quota usage",
      navigate,
    ),
    pageCommand(
      "page-proxies",
      "代理监控",
      "/proxies",
      "代理 监控 出口 节点 订阅 proxy mihomo webshare",
      navigate,
    ),
    pageCommand(
      "page-codec",
      "编解码工作台",
      "/tools/codec",
      "编解码 工具 codec bench unicode base64 url hex 解码 编码 哈希 hash",
      navigate,
    ),
    pageCommand(
      "page-monitor",
      "监视",
      "/monitor",
      "监视 占用 开销 资源 存储 进程 cpu 内存 磁盘 monitor usage storage process",
      navigate,
    ),
    pageCommand(
      "settings-overview",
      "设置总览",
      "/settings",
      "设置 总览 settings overview",
      navigate,
    ),
    pageCommand(
      "settings-access",
      "访问与认证",
      "/settings/access",
      "访问 认证 登录 密钥 access auth token",
      navigate,
    ),
    pageCommand(
      "settings-runtime",
      "资源与运行",
      "/settings/runtime",
      "资源 运行 队列 并发 runtime cpu 内存 磁盘",
      navigate,
    ),
    pageCommand(
      "settings-collection",
      "采集计划",
      "/settings/collection",
      "采集 计划 限额 速率 collection limits",
      navigate,
    ),
    pageCommand(
      "settings-display",
      "图片与预览",
      "/settings/display",
      "图片 预览 显示 代理 display preview image",
      navigate,
    ),
    pageCommand(
      "settings-data",
      "数据与环境",
      "/settings/data",
      "数据 环境 路径 trace data environment",
      navigate,
    ),
    pageCommand(
      "settings-trash",
      "回收站",
      "/settings/trash",
      "回收站 删除 恢复 trash",
      navigate,
    ),
  ];

  if (!readOnly) {
    commands.push(
      {
        id: "action-new-task",
        label: "新建任务",
        group: "操作",
        keywords: "新建 创建 任务 create new task",
        run: () => navigate("/workbench?new=task"),
      },
      {
        id: "action-new-group",
        label: "新建目录",
        group: "操作",
        keywords: "新建 创建 目录 分组 文件夹 group folder",
        run: () => navigate("/workbench?new=group"),
      },
      {
        id: "action-bulk-create",
        label: "批量创建任务",
        group: "操作",
        keywords: "批量 创建 导入 任务 bulk import create task",
        run: () => navigate("/workbench?new=bulk"),
      },
    );
  }

  commands.push(
    {
      id: "action-copy-link",
      label: "复制当前页链接",
      group: "操作",
      keywords: "复制 链接 地址 copy link url",
      run: onCopyLink,
    },
    {
      id: "action-reload",
      label: "刷新当前页",
      group: "操作",
      keywords: "刷新 重载 reload refresh",
      run: onReload,
    },
  );

  if (canLogout) {
    commands.push({
      id: "action-logout",
      label: "退出登录",
      group: "操作",
      keywords: "退出 登录 登出 logout signout",
      tone: "danger",
      run: onRequestLogout,
    });
  }

  return commands;
}

export function filterCommands(commands: AppCommand[], query: string): AppCommand[] {
  const tokens = query.trim().toLowerCase().split(/\s+/).filter(Boolean);
  if (!tokens.length) return commands;
  return commands.filter((command) => {
    const haystack = `${command.label} ${command.keywords}`.toLowerCase();
    return tokens.every((token) => haystack.includes(token));
  });
}
