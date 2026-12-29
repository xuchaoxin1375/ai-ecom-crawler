import { Link } from "react-router-dom";
import {
  Activity,
  CircleAlert,
  Clock3,
  Database,
  Download,
  ExternalLink,
  FileText,
  Folder,
  FolderTree,
  Gauge,
  Globe2,
  Network,
  PackageCheck,
  Play,
  ShieldCheck,
  TestTube2,
} from "lucide-react";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import {
  taskExportUrl,
  type WorkbenchDefinition,
  type WorkbenchNode,
  type WorkbenchRecentItem,
} from "../../lib/api";
import { formatNumber, taskStatusLabel, taskStatusTone } from "../../lib/format";
import { isManualRunType, manualRunStats } from "../../lib/runCounts";
import { formatRate } from "../tasks/analysis/analysis";
import {
  compactTime,
  lastRequestLabel,
  type WorkbenchProgressCounts,
} from "./workbenchPageModel";
import { SummaryFact, SummaryGroup, SummaryMetric } from "./WorkbenchSummaryParts";

interface WorkbenchRunSummaryPanelProps {
  selectedTaskId: string | null;
  selectedNode: WorkbenchNode | null;
  selectedRecent: WorkbenchRecentItem | null;
  selectedStartedAt?: string | null;
  detachedError?: boolean;
  selectedLabel: string;
  selectedDefinition: WorkbenchDefinition | null;
  selectedState: string | null;
  selectedOutcome: string | null;
  selectedPath: string;
  selectedProgress: WorkbenchProgressCounts;
  selectedTaskType?: string | null;
  selectedCounts?: Record<string, number | undefined>;
  selectedValidity: { label: string; tone: "success" | "warning" | "neutral" };
  selectedRequestTotal: number | null;
  selectedRequestRate: number | null;
  selectedLive: boolean;
  selectedProxy: string;
  selectedTaskUrl: string | null;
  onExportTaskResult: (nodeId: string) => Promise<void>;
  onOpenRuleDrawer: (node: WorkbenchNode) => void;
}

interface WorkbenchRunFilesPanelProps {
  selectedNode: WorkbenchNode | null;
  selectedTaskId: string | null;
  selectedTaskType?: string | null;
  selectedTaskUrl: string | null;
  onExportTaskResult: (nodeId: string) => Promise<void>;
}

export function WorkbenchRunSummaryPanel({
  selectedTaskId,
  selectedNode,
  selectedRecent,
  selectedStartedAt,
  detachedError,
  selectedLabel,
  selectedDefinition,
  selectedState,
  selectedOutcome,
  selectedPath,
  selectedProgress,
  selectedTaskType,
  selectedCounts,
  selectedValidity,
  selectedRequestTotal,
  selectedRequestRate,
  selectedLive,
  selectedProxy,
  selectedTaskUrl,
  onExportTaskResult,
  onOpenRuleDrawer,
}: WorkbenchRunSummaryPanelProps) {
  return (
    <div
      role="tabpanel"
      aria-label="运行摘要"
      className="min-h-0 flex-1 overflow-y-auto"
    >
      {!selectedTaskId && !selectedNode ? (
        <p className="px-2.5 py-4 text-xs text-ink-3">
          选择一个任务或运行查看任务配置、路径和计数。
        </p>
      ) : selectedTaskId && !selectedState ? (
        <p role="status" className="px-2.5 py-4 text-xs text-ink-3">
          {detachedError ? "无法读取所选运行，请刷新或重新选择。" : "正在读取所选运行…"}
        </p>
      ) : (
        <div className="space-y-2 px-2.5 py-2">
          <div className="grid gap-2 lg:grid-cols-2 xl:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)_minmax(0,1fr)]">
            <SummaryGroup icon={<Play size={13} />} title="运行">
              <dl className="grid grid-cols-2 gap-x-4 gap-y-2 px-3 py-2.5 sm:grid-cols-3 xl:grid-cols-2">
                <SummaryFact
                  label="任务"
                  icon={<Folder size={11} />}
                  value={selectedLabel || selectedDefinition?.site_key || "—"}
                />
                <SummaryFact
                  label="状态"
                  icon={<Activity size={11} />}
                  value={
                    selectedState ? (
                      <Badge tone={taskStatusTone(selectedState, selectedOutcome)}>
                        {taskStatusLabel(selectedState, selectedOutcome)}
                      </Badge>
                    ) : (
                      <span className="text-ink-3">未开始采集</span>
                    )
                  }
                />
                <SummaryFact
                  label="运行编号"
                  icon={<FileText size={11} />}
                  value={
                    <span className="font-mono text-[11px]">
                      {selectedTaskId || "—"}
                    </span>
                  }
                />
                <SummaryFact
                  label="开始"
                  icon={<Clock3 size={11} />}
                  value={compactTime(
                    selectedRecent?.started_at ||
                      selectedRecent?.created_at ||
                      selectedStartedAt,
                  )}
                />
                <SummaryFact
                  label="位置"
                  icon={<FolderTree size={11} />}
                  value={selectedPath}
                />
                <SummaryFact
                  label="规则"
                  icon={<ShieldCheck size={11} />}
                  value={
                    selectedDefinition
                      ? selectedDefinition.rule_version
                        ? `${selectedDefinition.rule_id} · 已就绪`
                        : `${selectedDefinition.rule_id}（待接入）`
                      : "—"
                  }
                />
              </dl>
            </SummaryGroup>

            <SummaryGroup icon={<Database size={13} />} title="采集结果">
              {isManualRunType(selectedTaskType) ? (
                <>
                  <div className="grid grid-cols-2 gap-2 px-3 pt-2.5">
                    <SummaryMetric
                      label="通用记录"
                      value={formatNumber(manualRunStats(selectedCounts).records)}
                      unit="条"
                      tone="success"
                      icon={<PackageCheck size={11} />}
                    />
                    <SummaryMetric
                      label="已扫描页"
                      value={formatNumber(manualRunStats(selectedCounts).pages)}
                      unit="页"
                      tone="info"
                      icon={<FileText size={11} />}
                    />
                  </div>
                  <dl className="grid grid-cols-2 gap-x-4 gap-y-2 px-3 py-2.5">
                    <SummaryFact
                      label="匹配"
                      value={`${formatNumber(manualRunStats(selectedCounts).matched)} 条`}
                    />
                    <SummaryFact
                      label="重复 / 冲突"
                      value={`${formatNumber(
                        manualRunStats(selectedCounts).duplicates,
                      )} / ${formatNumber(manualRunStats(selectedCounts).conflicts)}`}
                    />
                    <SummaryFact
                      label="失败"
                      value={`${formatNumber(manualRunStats(selectedCounts).failed)} 条`}
                    />
                    <SummaryFact
                      label="数据状态"
                      value={
                        <Badge tone={selectedValidity.tone} dot={false}>
                          {selectedValidity.label}
                        </Badge>
                      }
                    />
                    <SummaryFact
                      label="当前数据"
                      icon={<Database size={11} />}
                      value={`${formatNumber(Number(selectedNode?.data_count ?? 0))} 条`}
                    />
                    <SummaryFact
                      label="模式"
                      value={
                        selectedDefinition
                          ? selectedDefinition.collection_mode === "sample"
                            ? "试采"
                            : "正式"
                          : "—"
                      }
                    />
                    <SummaryFact
                      label="市场 / 品类"
                      value={
                        selectedDefinition
                          ? `${selectedDefinition.market || "—"} · ${selectedDefinition.category || "—"}`
                          : "—"
                      }
                    />
                    <SummaryFact
                      label="最近样本"
                      icon={<TestTube2 size={11} />}
                      value={selectedNode?.latest_sample_run?.task_id ?? "—"}
                      className="col-span-2"
                    />
                  </dl>
                </>
              ) : (
                <>
                  <div className="grid grid-cols-2 gap-2 px-3 pt-2.5">
                    <SummaryMetric
                      label="有效"
                      value={formatNumber(selectedProgress.valid)}
                      unit="件"
                      tone="success"
                      icon={<PackageCheck size={11} />}
                    />
                    <SummaryMetric
                      label="失败"
                      value={formatNumber(selectedProgress.failed)}
                      unit="件"
                      tone={selectedProgress.failed ? "warning" : "neutral"}
                      icon={<CircleAlert size={11} />}
                    />
                  </div>
                  <dl className="grid grid-cols-2 gap-x-4 gap-y-2 px-3 py-2.5">
                    <SummaryFact
                      label="进度"
                      value={
                        selectedProgress.total > 0
                          ? `${formatNumber(selectedProgress.processed)} / ${formatNumber(selectedProgress.total)} · ${selectedProgress.percent}%`
                          : `${formatNumber(selectedProgress.processed)} / —`
                      }
                    />
                    <SummaryFact
                      label="已排除"
                      value={`${formatNumber(selectedProgress.excluded)} 件`}
                    />
                    <SummaryFact
                      label="当前数据"
                      icon={<Database size={11} />}
                      value={`${formatNumber(Number(selectedNode?.data_count ?? 0))} 条`}
                    />
                    <SummaryFact
                      label="数据状态"
                      value={
                        <Badge tone={selectedValidity.tone} dot={false}>
                          {selectedValidity.label}
                        </Badge>
                      }
                    />
                    <SummaryFact
                      label="模式"
                      value={
                        selectedDefinition
                          ? selectedDefinition.collection_mode === "sample"
                            ? "试采"
                            : "正式"
                          : "—"
                      }
                    />
                    <SummaryFact
                      label="市场 / 品类"
                      value={
                        selectedDefinition
                          ? `${selectedDefinition.market || "—"} · ${selectedDefinition.category || "—"}`
                          : "—"
                      }
                    />
                    <SummaryFact
                      label="最近样本"
                      icon={<TestTube2 size={11} />}
                      value={selectedNode?.latest_sample_run?.task_id ?? "—"}
                      className="col-span-2"
                    />
                  </dl>
                </>
              )}
            </SummaryGroup>

            <SummaryGroup icon={<Network size={13} />} title="请求与出口">
              <div className="grid grid-cols-2 gap-2 px-3 pt-2.5">
                <SummaryMetric
                  label="请求"
                  value={
                    selectedRequestTotal == null
                      ? "—"
                      : formatNumber(selectedRequestTotal)
                  }
                  unit="次"
                  tone="info"
                  icon={<Activity size={11} />}
                />
                <SummaryMetric
                  label={selectedLive ? "当前速度" : "请求速度"}
                  value={
                    selectedRequestRate == null ? "—" : formatRate(selectedRequestRate)
                  }
                  unit={selectedLive ? "请求/分钟" : undefined}
                  tone="neutral"
                  icon={<Gauge size={11} />}
                />
              </div>
              <dl className="grid grid-cols-1 gap-y-2 px-3 py-2.5">
                <SummaryFact
                  label="出口"
                  icon={<Globe2 size={11} />}
                  value={selectedProxy}
                  title={selectedProxy}
                />
                <SummaryFact
                  label="最后请求"
                  icon={<Clock3 size={11} />}
                  value={lastRequestLabel(selectedRecent)}
                />
              </dl>
            </SummaryGroup>
          </div>
          {selectedTaskUrl || selectedNode?.node_type === "task" ? (
            <div className="mt-3 flex flex-wrap gap-2">
              {selectedNode?.node_type === "task" ? (
                <>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => {
                      void onExportTaskResult(selectedNode.node_id);
                    }}
                  >
                    <Download size={14} aria-hidden="true" />
                    导出任务结果
                  </Button>
                  <Button
                    size="sm"
                    variant="secondary"
                    onClick={() => onOpenRuleDrawer(selectedNode)}
                  >
                    <ShieldCheck size={14} aria-hidden="true" />
                    规则与修复
                  </Button>
                  <Button asChild size="sm" variant="secondary">
                    <Link
                      to={`/workbench/tasks/${encodeURIComponent(
                        selectedNode.node_id,
                      )}`}
                    >
                      <ExternalLink size={14} aria-hidden="true" />
                      任务详情
                    </Link>
                  </Button>
                </>
              ) : null}
              {selectedTaskUrl ? (
                <Button asChild size="sm" variant="secondary">
                  <Link to={selectedTaskUrl}>
                    <ExternalLink size={14} aria-hidden="true" />
                    打开完整运行详情
                  </Link>
                </Button>
              ) : null}
            </div>
          ) : null}
        </div>
      )}
    </div>
  );
}

export function WorkbenchRunFilesPanel({
  selectedNode,
  selectedTaskId,
  selectedTaskType,
  selectedTaskUrl,
  onExportTaskResult,
}: WorkbenchRunFilesPanelProps) {
  const manual = isManualRunType(selectedTaskType);
  return (
    <div
      role="tabpanel"
      aria-label="文件与导出"
      className="min-h-0 flex-1 overflow-y-auto px-2.5 py-2"
    >
      {selectedNode?.node_type === "task" ? (
        <div className="mb-2 flex flex-col gap-1 text-xs text-ink-2">
          <button
            type="button"
            className="inline-flex w-fit items-center gap-1.5 font-medium text-accent hover:underline"
            onClick={() => {
              void onExportTaskResult(selectedNode.node_id);
            }}
          >
            <Download size={13} aria-hidden="true" />
            下载任务结果（当前交付／最近生产）
          </button>
          <p className="text-[11px] leading-5 text-ink-3">
            任务导出自动选择当前交付运行；没有交付时使用最近一次终态生产运行。
          </p>
        </div>
      ) : null}
      {selectedTaskId ? (
        <div className="flex flex-col gap-2 text-xs text-ink-2">
          <a
            className="inline-flex w-fit items-center gap-1.5 font-medium text-accent hover:underline"
            href={taskExportUrl(selectedTaskId)}
          >
            <Download size={13} aria-hidden="true" />
            下载当前运行导出包
          </a>
          <p className="text-[11px] leading-5 text-ink-3">
            {manual
              ? "导出包包含 records.csv、records.json、task-result.json 和 export.json；列由运行开始时的输出列快照锁定。"
              : "导出包包含 products.csv、task-result.json、records.jsonl 和 diagnostics；旧版批量 ZIP 导出已随对应页面退役。"}
          </p>
          {selectedTaskUrl ? (
            <Link
              className="inline-flex w-fit items-center gap-1 text-xs font-medium text-accent hover:underline"
              to={selectedTaskUrl}
            >
              <ExternalLink size={12} aria-hidden="true" />
              打开运行详情查看文件记录
            </Link>
          ) : null}
        </div>
      ) : (
        <p className="text-xs text-ink-3">选择一个运行后可下载运行导出包。</p>
      )}
    </div>
  );
}
