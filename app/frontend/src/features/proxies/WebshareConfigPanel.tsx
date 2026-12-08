import { useState } from "react";
import { DownloadCloud, RefreshCw, RotateCcw, ShieldCheck } from "lucide-react";

import type {
  ProxyWebshareConfigGroup,
  ProxyWebshareConfigPreview,
  ProxyWebshareConfigView,
} from "../../lib/api";
import { formatTimestamp } from "./proxyFormat";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { ConfirmActionDialog } from "../../components/ui/ConfirmActionDialog";
import type { DataTableColumn } from "../../components/ui/DataTable";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { InlineNotice } from "../../components/ui/InlineNotice";
import { ListTable } from "../../components/ui/ListTable";
import { LoadingState } from "../../components/ui/LoadingState";
import { MetricStrip } from "../../components/ui/MetricStrip";

interface WebshareConfigPanelProps {
  view: ProxyWebshareConfigView | undefined;
  loading: boolean;
  loadError: string;
  onRetry: () => void;
  busy: boolean;
  readOnly: boolean;
  preview: ProxyWebshareConfigPreview | null;
  previewPending: boolean;
  error: string;
  onPreview: () => void;
  onApply: () => void;
  onRollback: () => void;
  onRefreshProvider: () => void;
}

function groupColumns(): DataTableColumn<ProxyWebshareConfigGroup>[] {
  return [
    {
      key: "label",
      header: "国家/地区",
      width: 110,
      sortable: true,
      sortValue: (group) => group.label,
      cell: (group) => (
        <span className="text-sm text-ink">
          {group.label}
          {group.countries.length ? (
            <span className="ml-1 text-[11px] text-ink-3">
              {group.countries.join("/")}
            </span>
          ) : null}
        </span>
      ),
    },
    {
      key: "name",
      header: "mihomo 组",
      width: 150,
      sortable: true,
      sortValue: (group) => group.name,
      cell: (group) => (
        <span className="font-mono text-xs text-ink-2">{group.name}</span>
      ),
    },
    {
      key: "filter",
      header: "节点过滤",
      width: 190,
      hideable: true,
      sortable: true,
      sortValue: (group) => group.filter,
      cell: (group) => (
        <span className="font-mono text-[11px] text-ink-3">
          {group.filter || "全部节点"}
        </span>
      ),
    },
    {
      key: "port",
      header: "监听端口",
      width: 95,
      sortable: true,
      sortValue: (group) => group.port,
      cell: (group) => <span className="font-mono text-xs text-ink">{group.port}</span>,
    },
    {
      key: "nodes",
      header: "节点",
      width: 70,
      sortable: true,
      sortValue: (group) => group.nodes,
      cell: (group) => <span className="text-sm text-ink-2">{group.nodes}</span>,
    },
  ];
}

function configStatus(view: ProxyWebshareConfigView | undefined) {
  if (!view) return { label: "读取中", tone: "neutral" as const };
  if (!view.target) return { label: "未发现实例", tone: "warning" as const };
  if (view.applied) return { label: "已应用", tone: "success" as const };
  if (view.rolled_back) return { label: "已回滚", tone: "warning" as const };
  if (view.generated) return { label: "已生成", tone: "warning" as const };
  return { label: "未生成", tone: "neutral" as const };
}

export function WebshareConfigPanel({
  view,
  loading,
  loadError,
  onRetry,
  busy,
  readOnly,
  preview,
  previewPending,
  error,
  onPreview,
  onApply,
  onRollback,
  onRefreshProvider,
}: WebshareConfigPanelProps) {
  const [applyOpen, setApplyOpen] = useState(false);
  const [rollbackOpen, setRollbackOpen] = useState(false);
  const status = configStatus(view);
  const target = view?.target;
  const applied = Boolean(view?.applied);
  const canApply =
    Boolean(preview) &&
    preview?.conflicts.length === 0 &&
    preview?.target.status === "online";
  const canRollback = Boolean(view?.backups.some((backup) => backup.rollback_eligible));

  return (
    <section className="space-y-4 border-t border-line p-4 sm:p-5">
      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="max-w-3xl text-sm text-ink-2">
            按国家/地区生成 load-balance 组和独立监听端口，欧洲国家聚合为一个 EU
            组；节点来自文件 provider，刷新节点不需要重写主配置。
          </p>
        </div>
        <Badge tone={status.tone} dot>
          {status.label}
        </Badge>
      </header>

      {readOnly ? (
        <InlineNotice tone="info" title="只读预览">
          只读模式下不会生成、应用或回滚 mihomo 配置。
        </InlineNotice>
      ) : null}

      {error ? (
        <InlineNotice tone="danger" title="mihomo 配置操作失败">
          {error}
        </InlineNotice>
      ) : null}

      {loading ? (
        <LoadingState
          label="正在读取 Webshare mihomo 配置"
          description="检查目标实例、provider、监听端口和备份"
        />
      ) : loadError ? (
        <ErrorNotice
          compact
          title="无法读取 mihomo 配置"
          message={loadError}
          onRetry={onRetry}
        />
      ) : null}
      {view ? (
        <>
          <MetricStrip
            label="mihomo 配置概览"
            items={[
              {
                label: "目标实例",
                value: (
                  <span
                    className="block truncate text-sm leading-6 sm:text-base"
                    title={target?.label}
                  >
                    <span className="sm:hidden">
                      {target?.label?.split("/").at(-1) ?? "未发现"}
                    </span>
                    <span className="hidden sm:inline">
                      {target?.label ?? "未发现"}
                    </span>
                  </span>
                ),
                hint: target
                  ? `${target.status} · mixed ${target.mixed_port ?? "—"}`
                  : "需要运行中的 webshare 实例",
              },
              {
                label: "provider 节点",
                value: view.provider_nodes,
                hint: view.provider_path ? "文件 provider" : "尚未生成",
              },
              {
                label: "分组 / 端口",
                value: `${view.state?.groups.length ?? 0} / ${
                  view.state?.listeners.length ?? 0
                }`,
                hint: view.state?.applied_at
                  ? `应用 ${formatTimestamp(view.state.applied_at)}`
                  : "尚未应用",
              },
              {
                label: "备份",
                value: view.backups.length,
                hint: canRollback ? "可回滚上一份" : "暂无可回滚备份",
              },
            ]}
          />

          {!target ? (
            <InlineNotice tone="warning" title="未发现 webshare 实例">
              应用配置需要一个带配置路径的 mihomo 实例。请先启动 webshare
              实例，或在「Webshare 与手动实例配置」里登记 controller 和配置路径。
            </InlineNotice>
          ) : null}

          {view.provider_stale ? (
            <InlineNotice tone="warning" title="provider 节点落后于池">
              最近一次 Webshare 节点拉取晚于 provider 刷新。点「刷新
              provider」把新节点同步到 mihomo，不需要重写主配置。
            </InlineNotice>
          ) : null}

          <div className="grid gap-3 text-xs sm:grid-cols-3">
            <div className="min-w-0 rounded-control border border-line bg-surface-muted px-3 py-2">
              <p className="text-ink-3">运行配置（-d 目录内）</p>
              <p
                className="mt-0.5 truncate font-mono text-[11px] text-ink-2"
                title={view.runtime_config_path}
              >
                {view.runtime_config_path || "—"}
              </p>
            </div>
            <div className="min-w-0 rounded-control border border-line bg-surface-muted px-3 py-2">
              <p className="text-ink-3">-f 启动配置</p>
              <p
                className="mt-0.5 truncate font-mono text-[11px] text-ink-2"
                title={view.live_config_path}
              >
                {view.live_config_path || "—"}
              </p>
            </div>
            <div className="min-w-0 rounded-control border border-line bg-surface-muted px-3 py-2">
              <p className="text-ink-3">provider 文件</p>
              <p
                className="mt-0.5 truncate font-mono text-[11px] text-ink-2"
                title={view.provider_path}
              >
                {view.provider_path || "—"}
              </p>
            </div>
          </div>

          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant="secondary"
              disabled={readOnly || busy || previewPending || !target}
              onClick={onPreview}
            >
              <ShieldCheck size={14} aria-hidden="true" />
              {previewPending ? "生成预览中…" : "预览配置"}
            </Button>
            <Button
              variant="primary"
              disabled={readOnly || busy || !canApply}
              onClick={() => setApplyOpen(true)}
            >
              <DownloadCloud size={14} aria-hidden="true" />
              应用并重载
            </Button>
            <Button
              variant="ghost"
              disabled={readOnly || busy || !applied}
              onClick={onRefreshProvider}
            >
              <RefreshCw size={14} aria-hidden="true" />
              刷新 provider
            </Button>
            <Button
              variant="ghost"
              disabled={readOnly || busy || !canRollback}
              onClick={() => setRollbackOpen(true)}
            >
              <RotateCcw size={14} aria-hidden="true" />
              回滚上一份
            </Button>
          </div>

          {preview ? (
            <div className="space-y-3 rounded-control border border-line bg-surface-muted p-3 sm:p-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <h4 className="text-sm font-semibold text-ink">配置预览</h4>
                <span className="text-xs text-ink-3">
                  {preview.summary.provider_nodes} 节点 · mixed{" "}
                  {preview.summary.mixed_port} · {preview.summary.listeners.length}{" "}
                  个端口
                </span>
              </div>
              {preview.conflicts.length ? (
                <InlineNotice tone="danger" title="端口冲突，不能应用">
                  {preview.conflicts
                    .map((item) => `${item.port} (pid ${item.pid ?? "未知"})`)
                    .join("、")}
                </InlineNotice>
              ) : null}
              {preview.validation.ok === true ? (
                <InlineNotice tone="success" title="mihomo 校验通过">
                  本地 `mihomo -t` 已通过，可以应用并热重载。
                </InlineNotice>
              ) : preview.validation.ok === false ? (
                <InlineNotice tone="danger" title="mihomo 校验失败">
                  <pre className="mt-1 max-h-40 overflow-auto whitespace-pre-wrap break-all text-[11px]">
                    {preview.validation.output}
                  </pre>
                </InlineNotice>
              ) : (
                <InlineNotice tone="warning" title="本地校验已跳过">
                  {preview.validation.output ||
                    "未找到 mihomo 可执行文件，应用时由 controller 校验。"}
                </InlineNotice>
              )}
              {preview.summary.warnings.length ? (
                <InlineNotice tone="warning" title="生成提示">
                  <ul className="list-disc space-y-1 pl-4">
                    {preview.summary.warnings.map((warning) => (
                      <li key={warning}>{warning}</li>
                    ))}
                  </ul>
                </InlineNotice>
              ) : null}
              <ListTable
                tableKey="proxy-webshare-config"
                caption="Webshare mihomo 国家分组"
                rows={preview.summary.groups}
                rowKey={(group) => group.key}
                columns={groupColumns()}
              />
              <div className="grid gap-1 text-[11px] text-ink-3 sm:grid-cols-2">
                <span>
                  监听：
                  {preview.summary.listeners
                    .map((listener) => `${listener.port} ${listener.name}`)
                    .join(" · ")}
                </span>
                <span className="truncate font-mono">
                  provider：{preview.summary.provider_path}
                </span>
              </div>
            </div>
          ) : null}

          {view.backups.length ? (
            <details className="rounded-control border border-line bg-surface-muted px-3 py-2">
              <summary className="cursor-pointer text-xs font-medium text-ink-2">
                最近备份（{view.backups.length}）
              </summary>
              <ul className="mt-2 space-y-1 text-[11px] text-ink-3">
                {view.backups.slice(0, 5).map((backup) => (
                  <li key={backup.name} className="flex flex-wrap gap-x-2">
                    <span className="font-mono">{backup.name}</span>
                    <span>{backup.reason || "—"}</span>
                    <span>{backup.provider_nodes} 节点</span>
                    <span>
                      {backup.has_live_config ? "含 live 配置" : "无 live 配置"}
                    </span>
                  </li>
                ))}
              </ul>
            </details>
          ) : null}
        </>
      ) : null}

      <ConfirmActionDialog
        open={applyOpen}
        title="应用 Webshare mihomo 配置？"
        description={`将覆盖 ${target?.label ?? "目标实例"} 的运行配置和 -f 启动配置，写入 provider 并热重载。`}
        consequence="旧配置会先备份。正在使用 17397 或 174xx 端口的任务会有短暂中断；失败会恢复旧配置并尝试重载。"
        confirmLabel="应用并重载"
        busy={busy}
        onOpenChange={setApplyOpen}
        onConfirm={() => {
          setApplyOpen(false);
          onApply();
        }}
      />
      <ConfirmActionDialog
        open={rollbackOpen}
        title="回滚上一份 mihomo 配置？"
        description="恢复最近一份带 live 配置的备份，并热重载目标实例。"
        consequence="当前配置会先备份，然后恢复上一份；任务使用中的端口可能短暂中断。"
        confirmLabel="回滚并重载"
        tone="warning"
        busy={busy}
        onOpenChange={setRollbackOpen}
        onConfirm={() => {
          setRollbackOpen(false);
          onRollback();
        }}
      />
    </section>
  );
}
