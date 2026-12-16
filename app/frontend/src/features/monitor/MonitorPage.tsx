import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, RefreshCw } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { Button } from "../../components/ui/Button";
import { ConfirmActionDialog } from "../../components/ui/ConfirmActionDialog";
import { InlineNotice } from "../../components/ui/InlineNotice";
import { PageHeader } from "../../components/ui/PageHeader";
import { Tabs, type TabItem } from "../../components/ui/Tabs";
import { useRowSelection } from "../../components/ui/useRowSelection";
import {
  cleanupOrphanProfiles,
  downloadDiagnostics,
  getOrphanProfilePreview,
  getSystemMonitor,
  getSystemStorageScan,
  startSystemStorageScan,
} from "../../lib/api";
import { formatBytes, formatNumber } from "../../lib/format";
import { SYSTEM_METRICS_INTERVAL_MS, useSystemMetrics } from "../../lib/systemMetrics";
import { useSystemInfo } from "../../lib/systemInfo";
import { MonitorCleanupTab } from "./MonitorCleanupTab";
import { buildProcessRows, errorText, orphanKey } from "./monitorModel";
import { MonitorOverviewTab } from "./MonitorOverviewTab";
import { MonitorStorageTab } from "./MonitorStorageTab";

type MonitorTab = "overview" | "storage" | "cleanup";

const MONITOR_TABS: readonly TabItem<MonitorTab>[] = [
  { key: "overview", label: "总览" },
  { key: "storage", label: "存储占用" },
  { key: "cleanup", label: "清理维护" },
];

export function MonitorPage() {
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const tabParam = searchParams.get("tab");
  const activeTab: MonitorTab =
    tabParam === "storage" || tabParam === "cleanup" ? tabParam : "overview";
  function changeTab(next: MonitorTab) {
    const params = new URLSearchParams(searchParams);
    if (next === "overview") params.delete("tab");
    else params.set("tab", next);
    setSearchParams(params, { replace: true });
  }
  const systemQuery = useSystemInfo(false);
  const readOnly = Boolean(systemQuery.data?.runtime?.read_only);
  const metricsQuery = useSystemMetrics(SYSTEM_METRICS_INTERVAL_MS);
  const monitorQuery = useQuery({
    queryKey: ["system-monitor"],
    queryFn: ({ signal }) => getSystemMonitor(signal),
    refetchInterval: SYSTEM_METRICS_INTERVAL_MS,
    staleTime: 3_000,
  });
  const storageQuery = useQuery({
    queryKey: ["system-monitor-storage"],
    queryFn: ({ signal }) => getSystemStorageScan(signal),
    refetchInterval: (query) =>
      query.state.data?.state === "scanning" ? 2_000 : false,
    staleTime: 1_000,
  });
  const orphanQuery = useQuery({
    queryKey: ["system-monitor-orphan-profiles"],
    queryFn: ({ signal }) => getOrphanProfilePreview(signal),
    enabled: false,
  });
  const candidates = orphanQuery.data?.candidates ?? [];
  const orphanSelection = useRowSelection(
    candidates,
    orphanKey,
    orphanQuery.dataUpdatedAt,
  );
  const selectedOrphanBytes = orphanSelection.selectedRows.reduce(
    (sum, row) => sum + row.bytes,
    0,
  );

  const [diagnosing, setDiagnosing] = useState(false);
  const [diagnosticError, setDiagnosticError] = useState("");
  const [confirmCleanupOpen, setConfirmCleanupOpen] = useState(false);
  const [cleanupNotice, setCleanupNotice] = useState("");
  const scanAutoStarted = useRef(false);

  const startScan = useMutation({
    mutationFn: startSystemStorageScan,
    onSuccess: (payload) => {
      queryClient.setQueryData(["system-monitor-storage"], payload);
    },
  });

  const cleanupOrphans = useMutation({
    mutationFn: cleanupOrphanProfiles,
    onSuccess: async (result) => {
      setConfirmCleanupOpen(false);
      setCleanupNotice(
        `已清理 ${formatNumber(result.removed.length)} 个目录，释放 ${formatBytes(result.bytes_freed)}。` +
          (result.skipped.length > 0
            ? `${formatNumber(result.skipped.length)} 个所选目录已不符合判据，未删除。`
            : "") +
          (result.failed.length > 0
            ? `${formatNumber(result.failed.length)} 个删除失败，见服务端日志。`
            : ""),
      );
      await orphanQuery.refetch();
      await storageQuery.refetch();
    },
    onError: () => {
      // Dialog stays open and shows the error via mutation state.
    },
  });

  useEffect(() => {
    if (
      scanAutoStarted.current ||
      !systemQuery.isSuccess ||
      readOnly ||
      storageQuery.data?.state !== "never"
    ) {
      return;
    }
    scanAutoStarted.current = true;
    startScan.mutate();
    // startScan is stable enough for this one-shot guard.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [readOnly, storageQuery.data?.state, systemQuery.isSuccess]);

  async function handleDiagnostics(): Promise<void> {
    setDiagnosing(true);
    setDiagnosticError("");
    try {
      const { blob, filename } = await downloadDiagnostics();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.append(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
    } catch (error) {
      setDiagnosticError(errorText(error));
    } finally {
      setDiagnosing(false);
    }
  }

  const monitor = monitorQuery.data;
  const storage = storageQuery.data;
  const processRows = monitor
    ? buildProcessRows(monitor, metricsQuery.data?.history.points ?? [])
    : [];
  const scanning = storage?.state === "scanning" || startScan.isPending;

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="运维"
        title="监视"
        description="回答本程序占多少、花在哪：主机资源近 5 分钟走势、进程组归属、工作负载与存储构成。管理动作只做安全清理；终止任务、调整槽位等控制回各自页面完成。"
        actions={
          <>
            <Button
              variant="secondary"
              onClick={() => startScan.mutate()}
              disabled={readOnly || scanning}
              title={readOnly ? "只读实例不能触发扫描" : undefined}
            >
              <RefreshCw
                size={14}
                aria-hidden="true"
                className={scanning ? "animate-spin" : undefined}
              />
              {scanning ? "扫描中…" : "重新扫描存储"}
            </Button>
            <Button
              variant="secondary"
              onClick={() => void handleDiagnostics()}
              disabled={diagnosing}
            >
              <Download size={14} aria-hidden="true" />
              {diagnosing ? "打包中…" : "下载诊断包"}
            </Button>
          </>
        }
      />
      {readOnly ? (
        <InlineNotice tone="warning" title="只读实例">
          存储扫描与孤儿清理不可用；监视数据仍可正常查看。
        </InlineNotice>
      ) : null}
      {diagnosticError ? (
        <InlineNotice
          tone="danger"
          title="诊断包下载失败"
          onDismiss={() => setDiagnosticError("")}
        >
          {diagnosticError}
        </InlineNotice>
      ) : null}
      {startScan.isError ? (
        <InlineNotice
          tone="danger"
          title="启动存储扫描失败"
          onDismiss={() => startScan.reset()}
        >
          {errorText(startScan.error)}
        </InlineNotice>
      ) : null}

      {monitor?.hints?.length ? (
        <div className="space-y-2" aria-label="异常提示">
          {monitor.hints.map((hint) => (
            <InlineNotice
              key={hint.key}
              tone={hint.level === "info" ? "info" : hint.level}
              title={hint.level === "danger" ? "需要处理" : "请留意"}
            >
              <span className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <span>{hint.message}</span>
                <Link
                  to={hint.target}
                  className="shrink-0 font-medium text-accent hover:underline"
                >
                  去处理
                </Link>
              </span>
            </InlineNotice>
          ))}
        </div>
      ) : null}

      <Tabs
        items={MONITOR_TABS}
        value={activeTab}
        onChange={changeTab}
        ariaLabel="监视分区"
      />

      {activeTab === "overview" ? (
        <MonitorOverviewTab
          monitorQuery={monitorQuery}
          metricsQuery={metricsQuery}
          processRows={processRows}
        />
      ) : null}

      {activeTab === "storage" ? (
        <MonitorStorageTab
          storageQuery={storageQuery}
          scanning={scanning}
          readOnly={readOnly}
        />
      ) : null}

      {activeTab === "cleanup" ? (
        <MonitorCleanupTab
          readOnly={readOnly}
          orphanQuery={orphanQuery}
          selection={orphanSelection}
          selectedBytes={selectedOrphanBytes}
          notice={cleanupNotice}
          onRequestCleanup={() => {
            setCleanupNotice("");
            setConfirmCleanupOpen(true);
          }}
        />
      ) : null}

      <ConfirmActionDialog
        open={confirmCleanupOpen}
        title="清理孤儿浏览器 profile？"
        description={`将删除所选的 ${formatNumber(orphanSelection.selectedCount)} 个目录（合计 ${formatBytes(selectedOrphanBytes)}）。删除前会再次核对判据：超过 24 小时未改动且无存活租约；已不符合判据的会跳过并报告。`}
        consequence="目录删除不可恢复；未选中的目录保留，所属任务的记录与结果文件不受影响。此操作写入清理审计。"
        confirmLabel="删除所选目录"
        tone="danger"
        busy={cleanupOrphans.isPending}
        error={cleanupOrphans.isError ? errorText(cleanupOrphans.error) : ""}
        onOpenChange={(open) => {
          setConfirmCleanupOpen(open);
          if (!open) cleanupOrphans.reset();
        }}
        onConfirm={() =>
          cleanupOrphans.mutate(
            orphanSelection.selectedRows.map((row) => ({
              task_id: row.task_id,
              dirname: row.dirname,
            })),
          )
        }
      />
    </div>
  );
}
