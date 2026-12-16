import type { UseQueryResult } from "@tanstack/react-query";
import { Link } from "react-router-dom";

import { Button } from "../../components/ui/Button";
import { EmptyState } from "../../components/ui/EmptyState";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { ListTable } from "../../components/ui/ListTable";
import { LoadingState } from "../../components/ui/LoadingState";
import { MetricStrip } from "../../components/ui/MetricStrip";
import type { SystemMetrics, SystemMonitor } from "../../lib/api";
import { formatNumber } from "../../lib/format";
import { ResourceGauges } from "../settings/ResourceGauges";
import { PROCESS_COLUMNS, PROCESS_DETAIL_COLUMNS } from "./monitorColumns";
import { errorText, type ProcessRow } from "./monitorModel";
import { MonitorSection } from "./MonitorSection";

interface MonitorOverviewTabProps {
  monitorQuery: UseQueryResult<SystemMonitor>;
  metricsQuery: UseQueryResult<SystemMetrics>;
  processRows: ProcessRow[];
}

export function MonitorOverviewTab({
  monitorQuery,
  metricsQuery,
  processRows,
}: MonitorOverviewTabProps) {
  const monitor = monitorQuery.data;

  return (
    <>
      <MonitorSection
        title="主机资源"
        description="服务所在主机的 CPU、内存、磁盘采样（每 5 秒，磁盘每 30 秒刷新）；进程内存只算服务自身，子进程看下面进程组。"
      >
        <ResourceGauges
          data={metricsQuery.data}
          isPending={metricsQuery.isPending}
          isError={metricsQuery.isError}
          onRetry={() => void metricsQuery.refetch()}
        />
      </MonitorSection>

      <MonitorSection
        title="进程占用"
        description="按服务进程树归组：CPU 为单核口径（100 = 单核满载，浏览器组可超过 100），RSS 为各进程驻留内存合计。"
      >
        {monitorQuery.isPending && !monitor ? (
          <LoadingState
            label="正在读取进程快照"
            description="读取服务进程与子进程组聚合"
          />
        ) : monitorQuery.isError && !monitor ? (
          <div className="px-4 py-4 sm:px-6">
            <ErrorNotice
              title="读取监视数据失败"
              message={errorText(monitorQuery.error)}
              onRetry={() => void monitorQuery.refetch()}
            />
          </div>
        ) : !monitor?.processes?.available ? (
          <div className="px-4 py-4 sm:px-6">
            <EmptyState
              title="进程采样不可用"
              description="psutil 不可用或进程树遍历失败时无法归组子进程占用；主机与存储数据不受影响。"
            />
          </div>
        ) : (
          <ListTable
            tableKey="monitor.processes"
            caption="进程组占用"
            columns={PROCESS_COLUMNS}
            rows={processRows}
            rowKey={(row) => row.key}
            empty={
              <EmptyState title="暂无进程数据" description="等待下一次 5 秒采样。" />
            }
          />
        )}
      </MonitorSection>

      <MonitorSection
        title="工作负载"
        description="任务与构建的活动、排队与槽位占用；陈旧租约指仍显示运行中但租约已过期的任务，等待 worker 接管。"
        actions={
          <>
            <Button asChild variant="secondary" size="sm">
              <Link to="/tasks">查看任务</Link>
            </Button>
            <Button asChild variant="secondary" size="sm">
              <Link to="/builds">查看构建</Link>
            </Button>
            <Button asChild variant="secondary" size="sm">
              <Link to="/settings/runtime">槽位设置</Link>
            </Button>
          </>
        }
      >
        {monitor?.work ? (
          <div className="space-y-4 px-4 py-4 sm:px-6">
            <MetricStrip
              label="工作负载摘要"
              items={[
                {
                  label: "活动任务",
                  value: formatNumber(monitor.work.tasks_active),
                  hint: `排队 ${formatNumber(monitor.work.tasks_queued)} · 暂停 ${formatNumber(monitor.work.tasks_paused)}`,
                },
                {
                  label: "活动构建",
                  value: formatNumber(monitor.work.builds_active),
                  hint: `排队 ${formatNumber(monitor.work.builds_queued)}`,
                },
                {
                  label: "浏览器槽位",
                  value:
                    monitor.work.browser_slots_max == null
                      ? formatNumber(monitor.work.browser_slots_used)
                      : `${formatNumber(monitor.work.browser_slots_used)} / ${formatNumber(monitor.work.browser_slots_max)}`,
                  hint:
                    monitor.work.browser_slots_max == null
                      ? "外部 worker 模式不设上限"
                      : "登记中的浏览器槽位",
                },
                {
                  label: "陈旧租约",
                  value: formatNumber(monitor.work.stale_leases),
                  hint: "运行中但租约过期",
                  tone: monitor.work.stale_leases > 0 ? "warning" : "neutral",
                },
              ]}
            />
            <p className="text-xs leading-5 text-ink-3">
              资源登记共 {formatNumber(monitor.registry.total)} 条
              {Object.entries(monitor.registry.by_kind).length
                ? `（${Object.entries(monitor.registry.by_kind)
                    .map(([kind, count]) => `${kind} ${formatNumber(count)}`)
                    .join(" · ")}）`
                : ""}
              ；采集并发下次启动值{" "}
              {monitor.work.collection_slots
                ? `${monitor.work.collection_slots.next_start} 个`
                : "未托管"}
              、构建并发{" "}
              {monitor.work.build_slots
                ? `${monitor.work.build_slots.next_start} 个`
                : "未启用"}
              。槽位修改回设置页，保存的是下次启动值。
            </p>
          </div>
        ) : monitorQuery.isPending ? (
          <LoadingState
            label="正在读取工作负载"
            description="统计任务、构建与租约状态"
          />
        ) : (
          <div className="px-4 py-4 sm:px-6">
            <EmptyState
              title="暂无工作负载数据"
              description="监视接口返回后会在此显示。"
            />
          </div>
        )}
      </MonitorSection>

      <MonitorSection
        title="逐进程明细"
        description="服务进程树内每个进程一行，并带登记表反查的归属任务；树外仍存活的登记进程也会列出。停止进程请走任务或构建的暂停/取消，不在此直接终止。"
      >
        {monitorQuery.isPending && !monitor ? (
          <LoadingState
            label="正在读取逐进程明细"
            description="读取服务进程树并与登记表核对归属"
          />
        ) : monitor?.process_detail?.available ? (
          <ListTable
            tableKey="monitor.process-detail"
            caption="逐进程明细"
            columns={PROCESS_DETAIL_COLUMNS}
            rows={monitor.process_detail.rows}
            rowKey={(row) => `${row.in_tree ? "in" : "out"}-${row.pid}`}
            mobileCards
            empty={
              <EmptyState title="暂无逐进程数据" description="等待下一次 5 秒采样。" />
            }
          />
        ) : (
          <div className="px-4 py-4 sm:px-6">
            <EmptyState
              title="进程采样不可用"
              description="psutil 不可用或进程树遍历失败时无法列出逐进程明细。"
            />
          </div>
        )}
      </MonitorSection>
    </>
  );
}
