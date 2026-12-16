import type { UseQueryResult } from "@tanstack/react-query";
import { SearchCheck, Trash2 } from "lucide-react";

import { Button } from "../../components/ui/Button";
import { EmptyState } from "../../components/ui/EmptyState";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { ListTable } from "../../components/ui/ListTable";
import type { TableSelection } from "../../components/ui/tableSelection";
import type { RowSelection } from "../../components/ui/useRowSelection";
import type { OrphanProfileCandidate, OrphanProfilePreview } from "../../lib/api";
import { formatBytes, formatNumber } from "../../lib/format";
import { ORPHAN_COLUMNS } from "./monitorColumns";
import { errorText, orphanKey } from "./monitorModel";
import { MonitorSection } from "./MonitorSection";

interface MonitorCleanupTabProps {
  readOnly: boolean;
  orphanQuery: UseQueryResult<OrphanProfilePreview>;
  selection: RowSelection<OrphanProfileCandidate>;
  selectedBytes: number;
  notice: string;
  onRequestCleanup: () => void;
}

export function MonitorCleanupTab({
  readOnly,
  orphanQuery,
  selection,
  selectedBytes,
  notice,
  onRequestCleanup,
}: MonitorCleanupTabProps) {
  const candidates = orphanQuery.data?.candidates ?? [];
  const tableSelection: TableSelection<OrphanProfileCandidate> = {
    selection,
    selectAllLabel: "选择全部孤儿 profile",
    rowLabel: (row) => `选择 ${row.path}`,
  };
  const truncated = candidates.some((row) => row.truncated);

  return (
    <MonitorSection
      title="孤儿浏览器 profile"
      description="超过 24 小时未改动、无存活租约保护的浏览器 profile 残留（worker 强杀后可能留下）。先预览并勾选要清理的目录，清理会再次复核判据并写审计。"
      actions={
        <>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => void orphanQuery.refetch()}
            disabled={orphanQuery.isFetching}
          >
            <SearchCheck size={14} aria-hidden="true" />
            {orphanQuery.isFetching ? "查找中…" : "预览候选"}
          </Button>
          <Button
            variant="danger"
            size="sm"
            disabled={readOnly || selection.selectedCount === 0}
            title={
              readOnly
                ? "只读实例不能清理"
                : selection.selectedCount === 0
                  ? "先在表格中勾选要清理的目录"
                  : undefined
            }
            onClick={onRequestCleanup}
          >
            <Trash2 size={14} aria-hidden="true" />
            {selection.selectedCount > 0
              ? `清理所选 ${formatNumber(selection.selectedCount)} 个目录`
              : "清理所选"}
          </Button>
        </>
      }
    >
      {notice ? (
        <div className="border-b border-line px-4 py-3 sm:px-6">
          <p className="text-sm text-success" role="status">
            {notice}
          </p>
        </div>
      ) : null}
      {orphanQuery.isError ? (
        <div className="px-4 py-4 sm:px-6">
          <ErrorNotice
            title="查找孤儿 profile 失败"
            message={errorText(orphanQuery.error)}
            onRetry={() => void orphanQuery.refetch()}
          />
        </div>
      ) : orphanQuery.data === undefined ? (
        <div className="px-4 py-4 sm:px-6">
          <EmptyState
            title="尚未预览"
            description="点「预览候选」列出符合判据的残留目录与占用，不会删除任何文件。"
          />
        </div>
      ) : candidates.length === 0 ? (
        <div className="px-4 py-4 sm:px-6">
          <EmptyState
            title="没有可清理的残留"
            description={`已扫描 ${formatNumber(orphanQuery.data.scanned)} 个 profile 目录，${formatNumber(orphanQuery.data.kept)} 个因未过期或租约存活保留。`}
          />
        </div>
      ) : (
        <ListTable
          tableKey="monitor.orphan-profiles"
          caption="孤儿浏览器 profile 候选"
          columns={ORPHAN_COLUMNS}
          rows={candidates}
          rowKey={orphanKey}
          selection={tableSelection}
          mobileCards
        />
      )}
      {orphanQuery.data && candidates.length > 0 ? (
        <p className="border-t border-line px-4 py-3 text-xs leading-5 text-ink-3 sm:px-6">
          候选合计 {formatBytes(orphanQuery.data.total_bytes)}
          {truncated ? "（部分目录文件数超过扫描上限，占用为下界）" : ""}，已选{" "}
          {formatNumber(selection.selectedCount)} 个（
          {formatBytes(selectedBytes)}
          ）；清理时将按同一判据重新核对所选目录，期间获得活租约的不会被删，未选中的保留。
        </p>
      ) : null}
    </MonitorSection>
  );
}
