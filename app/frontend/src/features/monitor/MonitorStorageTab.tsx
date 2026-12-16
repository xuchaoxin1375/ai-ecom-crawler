import type { UseQueryResult } from "@tanstack/react-query";

import { Badge } from "../../components/ui/Badge";
import { EmptyState } from "../../components/ui/EmptyState";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { InlineNotice } from "../../components/ui/InlineNotice";
import { ListTable } from "../../components/ui/ListTable";
import type { SystemStorageScan } from "../../lib/api";
import { formatNumber, formatTime } from "../../lib/format";
import { storageCategoryColumns, TOP_DIR_COLUMNS } from "./monitorColumns";
import { errorText } from "./monitorModel";
import { MonitorSection } from "./MonitorSection";

interface MonitorStorageTabProps {
  storageQuery: UseQueryResult<SystemStorageScan>;
  scanning: boolean;
  readOnly: boolean;
}

export function MonitorStorageTab({
  storageQuery,
  scanning,
  readOnly,
}: MonitorStorageTabProps) {
  const storage = storageQuery.data;
  const description = storage?.scanned_at
    ? `上次扫描 ${formatTime(storage.scanned_at, true)} · 耗时 ${formatNumber(storage.duration_ms ?? 0)} 毫秒 · 已遍历 ${formatNumber(storage.files_scanned)} 个文件${storage.truncated ? " · 已达上限截断（下界）" : ""}${storage.failed_files ? ` · ${formatNumber(storage.failed_files)} 项读取失败` : ""}`
    : "点「重新扫描存储」按品类统计账本、运行目录、构建工作区等占用；扫描在后台执行，不阻塞页面。";

  return (
    <MonitorSection
      title="存储占用"
      description={description}
      actions={
        storage?.state === "failed" ? (
          <Badge tone="danger">扫描失败</Badge>
        ) : scanning ? (
          <Badge tone="info">扫描中</Badge>
        ) : storage?.state === "done" ? (
          <Badge tone="success">已扫描</Badge>
        ) : readOnly ? (
          <Badge tone="neutral">只读</Badge>
        ) : null
      }
    >
      {storageQuery.isError && !storage ? (
        <div className="px-4 py-4 sm:px-6">
          <ErrorNotice
            title="读取存储扫描失败"
            message={errorText(storageQuery.error)}
            onRetry={() => void storageQuery.refetch()}
          />
        </div>
      ) : !storage || storage.state === "never" ? (
        <div className="px-4 py-4 sm:px-6">
          <EmptyState
            title={readOnly ? "只读实例不自动扫描" : "尚未扫描"}
            description={
              readOnly
                ? "只读实例不能触发扫描，存储构成不可用。"
                : "首次扫描正在启动；大输出根可能需要数秒，可继续查看其他区域。"
            }
          />
        </div>
      ) : (
        <>
          {storage.state === "failed" ? (
            <div className="border-b border-line px-4 py-3 sm:px-6">
              <InlineNotice tone="danger" title="存储扫描失败">
                {storage.error ?? "未知错误"}。
                {storage.categories.length > 0
                  ? "下方保留上次成功扫描的结果，可点「重新扫描存储」重试。"
                  : "可点「重新扫描存储」重试。"}
              </InlineNotice>
            </div>
          ) : null}
          {storage.categories.length === 0 ? (
            storage.state === "scanning" ? (
              <div className="px-4 py-4 sm:px-6">
                <p className="text-sm text-ink-3" role="status">
                  正在扫描存储构成…
                </p>
              </div>
            ) : (
              <div className="px-4 py-4 sm:px-6">
                <EmptyState
                  title="暂无存储构成"
                  description="上次扫描没有可用结果，可点「重新扫描存储」再试。"
                />
              </div>
            )
          ) : (
            <div className="space-y-6 px-0 py-0">
              <ListTable
                tableKey="monitor.storage-categories"
                caption="存储构成"
                columns={storageCategoryColumns(storage.total_bytes)}
                rows={[...storage.categories].sort((a, b) => b.bytes - a.bytes)}
                rowKey={(row) => row.key}
                mobileCards
                empty={
                  <EmptyState title="暂无数据" description="扫描完成后在此显示。" />
                }
              />
              <div className="border-t border-line px-4 py-4 sm:px-6">
                <h3 className="text-sm font-semibold text-ink">最大的目录</h3>
                <p className="mt-1 text-xs leading-5 text-ink-3">
                  运行目录与构建工作区各取占用最大的条目；点目录名进入对应详情。
                </p>
              </div>
              <ListTable
                tableKey="monitor.storage-top-dirs"
                caption="最大的运行与构建目录"
                columns={TOP_DIR_COLUMNS}
                rows={storage.top_dirs}
                rowKey={(row) => row.path}
                mobileCards
                empty={
                  <EmptyState title="暂无目录数据" description="扫描完成后在此显示。" />
                }
              />
            </div>
          )}
        </>
      )}
    </MonitorSection>
  );
}
