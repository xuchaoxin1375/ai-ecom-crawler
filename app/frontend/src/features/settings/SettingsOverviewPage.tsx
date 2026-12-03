import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, ChevronRight, Trash2 } from "lucide-react";
import { Link } from "react-router-dom";
import { getTrashSummary } from "../../lib/api";
import { MetricStrip } from "../../components/ui/MetricStrip";
import { formatBytes, formatNumber } from "../../lib/format";
import { SYSTEM_METRICS_INTERVAL_MS, useSystemMetrics } from "../../lib/systemMetrics";
import { SettingsPageHeader } from "./SettingsPageHeader";
import { useSettingsOutlet } from "./settingsContext";
import { accessLabel } from "./settingsShared";
import { SETTINGS_WORKSPACES } from "./settingsWorkspaces";

function WorkspaceCard({
  to,
  title,
  description,
  summary,
}: {
  to: string;
  title: string;
  description: string;
  summary: string;
}) {
  return (
    <Link
      to={to}
      className="group flex min-w-0 items-start justify-between gap-3 rounded-panel border border-line bg-surface px-4 py-4 transition-colors hover:bg-surface-muted"
    >
      <span className="min-w-0">
        <span className="block text-sm font-semibold text-ink">{title}</span>
        <span className="mt-1 block text-xs leading-5 text-ink-3">{description}</span>
        <span className="mt-2 block text-sm leading-6 text-ink-2">{summary}</span>
      </span>
      <ChevronRight
        size={16}
        className="mt-0.5 shrink-0 text-ink-3 transition-transform group-hover:translate-x-0.5 group-hover:text-ink"
        aria-hidden="true"
      />
    </Link>
  );
}

export function SettingsOverviewPage() {
  const { system: data, readOnly, autoRefreshPaused } = useSettingsOutlet();
  const access = data.server;
  const metricsQuery = useSystemMetrics(
    autoRefreshPaused ? false : SYSTEM_METRICS_INTERVAL_MS,
  );
  const trashQuery = useQuery({
    queryKey: ["trash-summary"],
    queryFn: ({ signal }) => getTrashSummary(signal),
    refetchOnWindowFocus: false,
  });
  const resources = metricsQuery.data?.resources;
  const diskTotal = Number(data.storage.disk_total_bytes || 0);
  const diskUsed = Number(data.storage.disk_used_bytes || 0);
  const diskPercent = diskTotal > 0 ? Math.round((diskUsed / diskTotal) * 100) : 0;
  const cpu = resources?.available ? resources.cpu_percent : null;
  const memory = resources?.available ? resources.memory_percent : null;

  const summaries: Record<string, string> = {
    access: `${accessLabel(access)} · ${
      access.auth_required
        ? access.dev_no_auth_active
          ? "本机免登录"
          : "登录页已启用"
        : "未启用认证"
    }`,
    runtime:
      cpu != null && memory != null
        ? `CPU ${Math.round(cpu)}% · 内存 ${Math.round(memory)}% · ${formatNumber(
            data.work.tasks_active,
          )} 个活动任务`
        : `${formatNumber(data.work.tasks_active)} 个活动任务 · ${formatNumber(
            data.work.builds_active,
          )} 个活动构建`,
    collection: "正式采集默认上限与没有站点策略时的速率",
    display: "图片加载代理、列表缩略图与实时数据条数",
    data: `数据库 ${formatBytes(data.storage.db_bytes)} · 磁盘剩余 ${formatBytes(
      data.storage.disk_free_bytes,
    )}`,
  };

  const attention: Array<{ key: string; text: string; to: string }> = [];
  if (readOnly) {
    attention.push({
      key: "read-only",
      text: "当前是只读预览；访问、密钥和运行开关不可修改。",
      to: "/settings/access",
    });
  }
  if (access.dev_no_auth_active && access.auth_required) {
    attention.push({
      key: "dev-no-auth",
      text: "本机开发免登录已开启；局域网设备仍需访问密钥。",
      to: "/settings/access",
    });
  }
  if (!access.token_configured) {
    attention.push({
      key: "token",
      text: "尚未配置访问密钥；局域网访问在设置密钥前不可用。",
      to: "/settings/access",
    });
  }
  if (diskPercent >= 90) {
    attention.push({
      key: "disk",
      text: `磁盘已使用 ${diskPercent}%；请清理输出或回收站后继续采集。`,
      to: "/settings/data",
    });
  }

  return (
    <>
      <SettingsPageHeader
        title="设置总览"
        description="先看服务、访问和资源摘要，再进入具体设置工作区；每个工作区都有独立地址，可直接刷新或分享。"
      />

      <MetricStrip
        label="系统概览"
        items={[
          {
            label: "服务状态",
            value: readOnly ? "只读预览" : "正常",
            hint: `版本 ${data.version}`,
          },
          {
            label: "访问范围",
            value: accessLabel(access),
            hint: `${access.host}:${access.port}`,
          },
          {
            label: "认证",
            value: access.auth_required
              ? access.dev_no_auth_active
                ? "本机免登录"
                : "登录页已启用"
              : "未启用",
            hint:
              access.auth_required && access.dev_no_auth_active
                ? access.dev_no_auth_forced
                  ? "启动参数强制开启"
                  : "开发模式；局域网仍需密钥"
                : access.token_configured
                  ? "访问密钥已配置"
                  : "局域网需要访问密钥",
          },
          {
            label: "活跃负载",
            value: `${formatNumber(data.work.tasks_active)} 任务`,
            hint: `${formatNumber(data.work.builds_active)} 构建 · ${formatNumber(
              data.work.tasks_queued,
            )} 任务排队`,
          },
        ]}
      />

      {attention.length ? (
        <section
          className="rounded-panel border border-line bg-surface"
          aria-label="需要关注"
        >
          <header className="border-b border-line px-4 py-3 sm:px-6">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-ink">
              <AlertTriangle size={15} className="text-warning" aria-hidden="true" />
              需要关注
            </h2>
          </header>
          <ul className="divide-y divide-line">
            {attention.map((item) => (
              <li key={item.key}>
                <Link
                  to={item.to}
                  className="flex items-center justify-between gap-3 px-4 py-3 text-sm text-ink-2 transition-colors hover:bg-surface-muted hover:text-ink sm:px-6"
                >
                  <span>{item.text}</span>
                  <ChevronRight
                    size={15}
                    className="shrink-0 text-ink-3"
                    aria-hidden="true"
                  />
                </Link>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      <section aria-label="设置工作区入口">
        <div className="grid gap-3 sm:grid-cols-2">
          {SETTINGS_WORKSPACES.filter((workspace) => workspace.key !== "overview").map(
            (workspace) => (
              <WorkspaceCard
                key={workspace.key}
                to={workspace.path}
                title={workspace.label}
                description={workspace.description}
                summary={summaries[workspace.key] ?? workspace.summary}
              />
            ),
          )}
          <WorkspaceCard
            to="/settings/trash"
            title="回收站"
            description="查看已删除的运行、任务和规则版本，按保留期还原或彻底删除。"
            summary={
              trashQuery.data
                ? `${formatNumber(trashQuery.data.items)} 项 · ${formatBytes(
                    trashQuery.data.bytes,
                  )}`
                : trashQuery.isError
                  ? "回收站状态读取失败"
                  : "正在读取回收站…"
            }
          />
        </div>
      </section>

      <p className="flex items-center gap-1.5 text-xs leading-5 text-ink-3">
        <Trash2 size={13} aria-hidden="true" />
        删除内容会先进入回收站；彻底删除不可恢复。
      </p>
    </>
  );
}
