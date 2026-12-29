import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowDown,
  ArrowUp,
  ArrowUpRight,
  ChevronDown,
  ExternalLink,
  FileCode2,
  GitBranch,
  Play,
  ShieldCheck,
  Trash2,
} from "lucide-react";
import {
  activateWorkbenchTaskRule,
  getWorkbenchTaskRules,
  switchWorkbenchTaskRule,
  type WorkbenchTaskRuleRecord,
  type WorkbenchTaskRulesResponse,
} from "../../lib/api";
import { formatTime } from "../../lib/format";
import { Badge } from "../../components/ui/Badge";
import { BulkActionBar } from "../../components/ui/BulkActionBar";
import { Button } from "../../components/ui/Button";
import { ConfirmActionDialog } from "../../components/ui/ConfirmActionDialog";
import { DataTable, type DataTableColumn } from "../../components/ui/DataTable";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { InlineNotice } from "../../components/ui/InlineNotice";
import { Select } from "../../components/ui/Input";
import {
  TableViewToggle,
  type TableViewOption,
} from "../../components/ui/TableViewToggle";
import { useRowSelection } from "../../components/ui/useRowSelection";
import {
  RowSelectionCheckbox,
  SelectionSelectAll,
  type TableSelection,
} from "../../components/ui/tableSelection";
import { cn } from "../../lib/cn";
import { RuleVersionBatchCleanupDialog } from "../rules/RuleVersionBatchCleanupDialog";
import { RuleVersionCleanupDialog } from "../rules/RuleVersionCleanupDialog";
import { RuleSourceDialog } from "../rules/RuleSourceDialog";
import { ManualDraftPanel } from "../manual/ManualDraftPanel";
import {
  switchBlockedReason,
  runBlockedReason,
  ruleValidationLabel,
  ruleValidationTone,
  validationLabel,
  validationTone,
  versionStatusLabel,
  versionStatusTone,
} from "./ruleVersions";

interface WorkbenchTaskRulesTabProps {
  nodeId: string;
  readOnly: boolean;
  focusVersion?: string | null;
  blockedReason?: string | null;
  onChanged: () => void;
  onRunVersion: (ruleVersion: string) => void;
}

type RuleView = "table" | "cards";
type RuleSortKey = "version" | "status" | "validation" | "activated";

const RULE_VIEW_KEY = "ecom.table.workbench-rule-versions.view.v1";
const RULE_VIEW_OPTIONS: readonly TableViewOption<RuleView>[] = [
  { value: "table", label: "表格", title: "表格视图：按列比较版本和验证状态" },
  { value: "cards", label: "卡片", title: "卡片视图：逐条查看版本和操作" },
];

const STATUS_ORDER: Record<string, number> = {
  active: 0,
  candidate: 1,
  superseded: 2,
  rejected: 3,
  retired: 4,
};

const VALIDATION_ORDER: Record<string, number> = {
  PASSED: 0,
  INCOMPLETE: 1,
  FAILED: 2,
};

function readRuleView(): RuleView {
  try {
    const stored = localStorage.getItem(RULE_VIEW_KEY);
    if (stored === "table" || stored === "cards") return stored;
  } catch {
    // Fall through to the responsive default.
  }
  if (
    typeof window !== "undefined" &&
    typeof window.matchMedia === "function" &&
    window.matchMedia("(max-width: 767px)").matches
  ) {
    return "cards";
  }
  return "table";
}

function sortValue(
  version: WorkbenchTaskRuleRecord,
  key: RuleSortKey,
): string | number {
  if (key === "version") return version.rule_version;
  if (key === "status") return STATUS_ORDER[version.status] ?? 9;
  if (key === "validation") {
    return VALIDATION_ORDER[version.validation_status ?? ""] ?? 9;
  }
  return version.activated_at ?? "";
}

function requestId(prefix: string): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return `${prefix}-${crypto.randomUUID()}`;
  }
  return `${prefix}-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

/**
 * Task rule tab: current rule, pending update and the full revision table in a
 * compact full-width layout. Source YAML opens in a dialog per version.
 */
export function WorkbenchTaskRulesTab({
  nodeId,
  readOnly,
  focusVersion = null,
  blockedReason = null,
  onChanged,
  onRunVersion,
}: WorkbenchTaskRulesTabProps) {
  const queryClient = useQueryClient();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [sourceVersion, setSourceVersion] = useState<string | null>(null);
  const [switchTarget, setSwitchTarget] = useState<WorkbenchTaskRuleRecord | null>(
    null,
  );
  const [deleteTarget, setDeleteTarget] = useState<WorkbenchTaskRuleRecord | null>(
    null,
  );
  const [batchOpen, setBatchOpen] = useState(false);
  const [batchVersions, setBatchVersions] = useState<string[]>([]);
  const [activatedManualVersion, setActivatedManualVersion] = useState<string | null>(
    null,
  );
  const pendingSectionRef = useRef<HTMLElement | null>(null);
  const [view, setView] = useState<RuleView>(readRuleView);
  const [sortKey, setSortKey] = useState<RuleSortKey>("version");
  const [sortDirection, setSortDirection] = useState<"asc" | "desc">("desc");

  const rulesQuery = useQuery({
    queryKey: ["workbench-task-rules", nodeId],
    queryFn: ({ signal }) => getWorkbenchTaskRules(nodeId, signal),
    enabled: Boolean(nodeId),
  });
  const rules: WorkbenchTaskRulesResponse | null = rulesQuery.data ?? null;
  const currentVersion = rules?.current?.rule_version ?? null;
  const manualCandidate = useMemo(
    () =>
      (rules?.candidates ?? []).find(
        (item) => !item.source_build_id && !item.validation_status,
      ) ?? null,
    [rules?.candidates],
  );
  const pendingUpdate = useMemo(
    () =>
      rules?.pending_update ??
      (rules?.candidates ?? []).find((item) => item.validation_status === "PASSED") ??
      manualCandidate,
    [rules?.pending_update, rules?.candidates, manualCandidate],
  );
  const pendingIsManual = Boolean(
    pendingUpdate && !pendingUpdate.source_build_id && !pendingUpdate.validation_status,
  );
  const focusMatchesPending = Boolean(
    focusVersion && pendingUpdate?.rule_version === focusVersion,
  );
  const versions = useMemo(() => rules?.versions ?? [], [rules?.versions]);
  const activated = versions.filter(
    (item) => item.status === "active" || item.status === "superseded",
  ).length;
  const sortedVersions = useMemo(() => {
    const direction = sortDirection === "asc" ? 1 : -1;
    return [...versions].sort((left, right) => {
      const a = sortValue(left, sortKey);
      const b = sortValue(right, sortKey);
      if (a === b) return left.rule_version.localeCompare(right.rule_version);
      return (a < b ? -1 : 1) * direction;
    });
  }, [versions, sortKey, sortDirection]);
  const selection = useRowSelection(
    versions,
    (version) => version.rule_version,
    nodeId,
  );
  const selectableVersions = useMemo(
    () => sortedVersions.filter((version) => !version.is_current),
    [sortedVersions],
  );
  const selectedDeletable = useMemo(
    () =>
      selection.selectedRows
        .filter((version) => !version.is_current)
        .map((version) => version.rule_version),
    [selection.selectedRows],
  );
  const showSelection = !readOnly && selectableVersions.length > 0;
  const tableSelection: TableSelection<WorkbenchTaskRuleRecord> = {
    selection,
    selectAllLabel: "选择当前列表全部可删除版本",
    selectableRows: selectableVersions,
    rowLabel: (version) => `选择规则版本 ${version.rule_version}`,
    disabledReason: (version) =>
      version.is_current ? "当前规则不能删除；先切换到其他版本" : null,
  };

  function changeView(next: RuleView) {
    setView(next);
    try {
      localStorage.setItem(RULE_VIEW_KEY, next);
    } catch {
      // View persistence is a convenience; private mode must not block toggling.
    }
  }

  useEffect(() => {
    if (!focusMatchesPending) return;
    pendingSectionRef.current?.scrollIntoView?.({ block: "nearest" });
  }, [focusMatchesPending]);

  function toggleSort(key: RuleSortKey) {
    if (sortKey === key) {
      setSortDirection((current) => (current === "asc" ? "desc" : "asc"));
    } else {
      setSortKey(key);
      setSortDirection(key === "version" || key === "activated" ? "desc" : "asc");
    }
  }

  async function refresh() {
    await Promise.all([
      rulesQuery.refetch(),
      queryClient.invalidateQueries({ queryKey: ["workbench-tree"] }),
      queryClient.invalidateQueries({ queryKey: ["task-feedback"] }),
      queryClient.invalidateQueries({ queryKey: ["site-feedback"] }),
    ]);
    onChanged();
  }

  async function applyPendingUpdate() {
    if (!rules || !pendingUpdate) return;
    setBusy(true);
    setError("");
    setNotice("");
    try {
      await activateWorkbenchTaskRule(nodeId, {
        request_id: requestId("task-rule-activate"),
        rule_version: pendingUpdate.rule_version,
        expected_current_version: currentVersion,
        expected_current_sha256: rules.current?.sha256 ?? null,
        reason: "从任务详情规则页签更新任务规则",
      });
      await refresh();
      setActivatedManualVersion(pendingIsManual ? pendingUpdate.rule_version : null);
      setNotice(
        pendingIsManual
          ? `通用采集候选 ${pendingUpdate.rule_version} 已激活；历史运行和结果保留。`
          : `任务规则已更新为 ${pendingUpdate.rule_version}；历史运行和结果保留。`,
      );
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy(false);
    }
  }

  async function switchCurrent() {
    if (!rules || !switchTarget) return;
    setBusy(true);
    setError("");
    setNotice("");
    setActivatedManualVersion(null);
    try {
      await switchWorkbenchTaskRule(nodeId, {
        request_id: requestId("task-rule-switch"),
        rule_version: switchTarget.rule_version,
        expected_current_version: currentVersion,
        expected_current_sha256: rules.current?.sha256 ?? null,
        reason: `从任务详情切换到规则 ${switchTarget.rule_version}`,
      });
      await refresh();
      setNotice(
        `任务当前规则已切换为 ${switchTarget.rule_version}；历史运行和结果不改写。`,
      );
      setSwitchTarget(null);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy(false);
    }
  }

  if (rulesQuery.isPending) {
    return (
      <p className="rounded-panel border border-line bg-surface px-4 py-5 text-xs text-ink-3">
        正在读取任务规则…
      </p>
    );
  }
  if (rulesQuery.isError || !rules) {
    return (
      <ErrorNotice
        title="任务规则暂时不可读"
        message={
          rulesQuery.error instanceof Error
            ? rulesQuery.error.message
            : "刷新页面后重试。"
        }
        onRetry={() => void rulesQuery.refetch()}
      />
    );
  }

  const columns: DataTableColumn<WorkbenchTaskRuleRecord>[] = [
    {
      key: "version",
      header: "版本",
      label: "版本",
      width: 140,
      minWidth: 120,
      maxWidth: 200,
      sortable: true,
      cell: (version) => (
        <span className="font-mono text-xs font-medium text-ink">
          {version.rule_version}
        </span>
      ),
    },
    {
      key: "status",
      header: "状态",
      label: "状态",
      width: 92,
      minWidth: 80,
      maxWidth: 120,
      sortable: true,
      cell: (version) => (
        <Badge tone={versionStatusTone(version.status)} dot={false}>
          {versionStatusLabel(version.status)}
        </Badge>
      ),
    },
    {
      key: "validation",
      header: "验证",
      label: "验证",
      width: 108,
      minWidth: 92,
      maxWidth: 140,
      sortable: true,
      cell: (version) => (
        <Badge tone={ruleValidationTone(version)} dot={false}>
          {ruleValidationLabel(version)}
        </Badge>
      ),
    },
    {
      key: "activated",
      header: "生效时间",
      label: "生效时间",
      width: 150,
      minWidth: 130,
      maxWidth: 200,
      sortable: true,
      cell: (version) => (
        <span className="text-ink-2" title={`创建 ${formatTime(version.created_at)}`}>
          {version.activated_at ? formatTime(version.activated_at) : "未生效"}
        </span>
      ),
    },
    {
      key: "source",
      header: "来源构建",
      label: "来源构建",
      width: 230,
      minWidth: 160,
      maxWidth: 320,
      cell: (version) =>
        version.source_build_id ? (
          <Link
            className="inline-flex max-w-full items-center gap-1 truncate font-mono text-[11px] text-accent hover:underline"
            to={`/builds/${encodeURIComponent(version.source_build_id)}`}
            title={version.source_build_id}
          >
            <span className="truncate">{version.source_build_id}</span>
            <ArrowUpRight size={11} aria-hidden="true" className="shrink-0" />
          </Link>
        ) : (
          <span className="text-ink-3">—</span>
        ),
    },
    {
      key: "actions",
      header: "操作",
      label: "操作",
      width: 300,
      minWidth: 270,
      maxWidth: 360,
      align: "right",
      resizable: false,
      sticky: "right",
      skeleton: false,
      cell: (version) => {
        const blocked = switchBlockedReason(version, currentVersion);
        const runBlocked = runBlockedReason(version, currentVersion);
        return (
          <div className="flex items-center justify-end gap-1.5">
            <Button
              size="sm"
              variant="secondary"
              title={`查看 ${version.rule_version} 的规则源码`}
              onClick={() => setSourceVersion(version.rule_version)}
            >
              <FileCode2 size={13} aria-hidden="true" />
              查看源码
            </Button>
            {!version.is_current ? (
              <Button
                size="sm"
                variant="secondary"
                disabled={readOnly || busy || Boolean(runBlocked)}
                title={runBlocked ?? `用规则 ${version.rule_version} 新建一次运行`}
                onClick={() => onRunVersion(version.rule_version)}
              >
                <Play size={13} aria-hidden="true" />
                用此版本运行
              </Button>
            ) : null}
            {!version.is_current ? (
              <Button
                size="sm"
                variant="secondary"
                disabled={readOnly || busy || Boolean(blocked)}
                title={blocked ?? `把任务当前规则切换为 ${version.rule_version}`}
                onClick={() => setSwitchTarget(version)}
              >
                设为当前
              </Button>
            ) : null}
            {!version.is_current ? (
              <Button
                size="sm"
                variant="secondary"
                className="text-danger hover:bg-danger-soft hover:text-danger"
                disabled={readOnly || busy}
                aria-label={`删除规则版本 ${version.rule_version}`}
                title={`删除规则版本 ${version.rule_version}`}
                onClick={() => setDeleteTarget(version)}
              >
                <Trash2 size={13} aria-hidden="true" />
                删除
              </Button>
            ) : null}
          </div>
        );
      },
    },
  ];

  return (
    <div className={cn("space-y-4", selection.selectedCount > 0 && "pb-40 lg:pb-24")}>
      {blockedReason ? (
        <p className="rounded-panel border border-warning/30 bg-warning-soft px-4 py-3 text-xs leading-5 text-warning">
          {blockedReason}
        </p>
      ) : null}

      <section className="rounded-panel border border-line bg-surface">
        <header className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-4 py-3">
          <div>
            <h2 className="text-sm font-semibold text-ink">当前规则</h2>
            <p className="mt-0.5 text-[11px] leading-5 text-ink-3">
              普通运行自动使用这条规则；历史版本可切换或用它运行一次，都不影响已有运行。
            </p>
          </div>
          {pendingUpdate ? (
            <Badge tone="warning">规则更新待确认</Badge>
          ) : (
            <Badge tone="success" dot={false}>
              已就绪
            </Badge>
          )}
        </header>

        {rules.current ? (
          <dl className="grid gap-x-6 gap-y-3 px-4 py-4 text-xs sm:grid-cols-2 lg:grid-cols-4">
            <div className="min-w-0">
              <dt className="text-[11px] text-ink-3">规则身份</dt>
              <dd className="mt-0.5 break-all font-mono text-ink">{rules.rule_id}</dd>
            </div>
            <div>
              <dt className="text-[11px] text-ink-3">当前版本</dt>
              <dd className="mt-0.5 font-mono text-ink">
                {rules.current.rule_version}
              </dd>
            </div>
            <div>
              <dt className="text-[11px] text-ink-3">生效时间</dt>
              <dd className="mt-0.5 text-ink">
                {rules.current.activated_at
                  ? formatTime(rules.current.activated_at)
                  : "—"}
              </dd>
            </div>
            <div className="min-w-0">
              <dt className="text-[11px] text-ink-3">来源构建</dt>
              <dd className="mt-0.5 truncate">
                {rules.current.source_build_id ? (
                  <Link
                    className="text-accent hover:underline"
                    to={`/builds/${encodeURIComponent(rules.current.source_build_id)}`}
                  >
                    {rules.current.source_build_id}
                  </Link>
                ) : (
                  "—"
                )}
              </dd>
            </div>
          </dl>
        ) : (
          <div className="px-4 py-5 text-xs leading-5 text-ink-3">
            任务还没有当前规则。可完成接入构建，或发布并激活通用采集候选版本；激活后会在这里出现。
          </div>
        )}
      </section>

      {focusMatchesPending ? (
        <p className="rounded-control border border-accent/25 bg-accent-soft px-4 py-2 text-xs leading-5 text-accent">
          已从发布页定位候选版本 <code className="font-mono">{focusVersion}</code>
          ：核对下方试跑证据后点击「
          {pendingIsManual && !currentVersion ? "激活规则" : "更新任务规则"}
          」激活；激活不会自动启动运行。
        </p>
      ) : null}

      {pendingUpdate ? (
        <section
          ref={pendingSectionRef}
          className={cn(
            "rounded-control border border-warning/25 bg-warning-soft px-4 py-3 text-xs leading-5",
            focusMatchesPending && "ring-2 ring-accent/40",
          )}
        >
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-mono text-ink">{pendingUpdate.rule_version}</span>
            {pendingIsManual ? (
              <Badge tone="warning" dot={false}>
                通用采集候选
              </Badge>
            ) : (
              <Badge tone={validationTone(pendingUpdate.validation_status)} dot={false}>
                {validationLabel(pendingUpdate.validation_status)}
              </Badge>
            )}
            {pendingUpdate.created_at ? (
              <span className="text-ink-3">
                {pendingIsManual ? "发布于" : "构建于"}{" "}
                {formatTime(pendingUpdate.created_at)}
              </span>
            ) : null}
          </div>
          <p className="mt-1 text-ink-3">
            {pendingIsManual
              ? "来自通用采集发布的候选版本；激活前会再次校验试跑证据、规则哈希与任务目标是否仍一致，失败会返回可操作原因。"
              : "确认后替换当前规则；旧当前规则保留为历史版本，历史运行不会改写。"}
          </p>
          <div className="mt-2 flex flex-wrap items-center gap-2">
            <Button
              size="sm"
              variant="primary"
              disabled={
                readOnly ||
                busy ||
                (!pendingIsManual && pendingUpdate.validation_status !== "PASSED")
              }
              onClick={() => void applyPendingUpdate()}
            >
              {pendingIsManual && !currentVersion ? "激活规则" : "更新任务规则"}
            </Button>
            {pendingUpdate.source_build_id ? (
              <Link
                className="inline-flex items-center gap-1 text-xs font-medium text-accent hover:underline"
                to={`/builds/${encodeURIComponent(pendingUpdate.source_build_id)}`}
              >
                查看构建
                <ArrowUpRight size={12} aria-hidden="true" />
              </Link>
            ) : (
              <Button
                size="sm"
                variant="secondary"
                onClick={() => setSourceVersion(pendingUpdate.rule_version)}
              >
                查看候选源码
              </Button>
            )}
          </div>
        </section>
      ) : null}

      <ManualDraftPanel nodeId={nodeId} readOnly={readOnly} versions={rules.versions} />

      <section className="rounded-panel border border-line bg-surface">
        <header className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-4 py-3">
          <div>
            <h2 className="text-sm font-semibold text-ink">规则版本</h2>
            <p className="mt-0.5 text-[11px] leading-5 text-ink-3">
              共 {rules.version_total} 个版本，其中 {activated}{" "}
              个曾生效；切换只改任务当前规则，不改写历史运行。
            </p>
          </div>
          <TableViewToggle
            value={view}
            options={RULE_VIEW_OPTIONS}
            onChange={changeView}
          />
        </header>
        {versions.length === 0 ? (
          <p className="px-4 py-5 text-xs text-ink-3">还没有可列出的规则版本。</p>
        ) : view === "table" ? (
          <DataTable
            caption="任务规则版本"
            columns={columns}
            rows={sortedVersions}
            rowKey={(version) => `${version.rule_id}@${version.rule_version}`}
            selection={showSelection ? tableSelection : undefined}
            rowClassName={(version) =>
              cn(
                version.is_current && "bg-accent-soft/25",
                focusVersion === version.rule_version && "bg-accent-soft/60",
              )
            }
            sort={{ key: sortKey, direction: sortDirection }}
            onSort={(key) => toggleSort(key as RuleSortKey)}
            resizeKey="workbench-rule-versions"
            cellPaddingClassName="py-2"
          />
        ) : (
          <div>
            <div className="flex flex-wrap items-center justify-start gap-2 border-b border-line px-4 py-2.5 sm:justify-end">
              {showSelection ? (
                <div className="mr-auto flex min-h-10 items-center gap-2 text-[11px] text-ink-3 lg:min-h-8">
                  <SelectionSelectAll config={tableSelection} rows={sortedVersions} />
                  <span>全选可删除版本</span>
                </div>
              ) : null}
              <div className="inline-flex items-center gap-2 text-[11px] text-ink-3">
                <label htmlFor="rule-version-sort">排序</label>
                <div
                  role="group"
                  aria-label="规则版本排序"
                  className="inline-flex h-10 items-stretch overflow-hidden rounded-control border border-line-strong bg-surface lg:h-8"
                >
                  <span className="relative flex w-[112px] min-w-0 items-center">
                    <Select
                      id="rule-version-sort"
                      className="h-full w-full appearance-none rounded-none border-0 bg-transparent py-0 pl-2.5 pr-7 text-xs text-ink focus-visible:outline-offset-[-2px]"
                      value={sortKey}
                      onChange={(event) =>
                        setSortKey(event.target.value as RuleSortKey)
                      }
                      aria-label="规则版本排序字段"
                    >
                      <option value="version">版本</option>
                      <option value="status">状态</option>
                      <option value="validation">验证</option>
                      <option value="activated">生效时间</option>
                    </Select>
                    <ChevronDown
                      size={13}
                      aria-hidden="true"
                      className="pointer-events-none absolute right-2 text-ink-3"
                    />
                  </span>
                  <button
                    type="button"
                    className="inline-flex h-full shrink-0 items-center gap-1 border-l border-line-strong px-2.5 text-xs font-medium text-ink-2 transition-colors hover:bg-surface-muted hover:text-ink focus-visible:outline-offset-[-2px]"
                    onClick={() =>
                      setSortDirection((current) =>
                        current === "asc" ? "desc" : "asc",
                      )
                    }
                    title={
                      sortDirection === "asc"
                        ? "当前升序，改为降序"
                        : "当前降序，改为升序"
                    }
                  >
                    {sortDirection === "asc" ? (
                      <ArrowUp size={13} aria-hidden="true" />
                    ) : (
                      <ArrowDown size={13} aria-hidden="true" />
                    )}
                    {sortDirection === "asc" ? "升序" : "降序"}
                  </button>
                </div>
              </div>
            </div>
            <ul className="grid gap-3 p-4 sm:grid-cols-2 xl:grid-cols-3">
              {sortedVersions.map((version) => {
                const blocked = switchBlockedReason(version, currentVersion);
                const runBlocked = runBlockedReason(version, currentVersion);
                return (
                  <li
                    key={`${version.rule_id}@${version.rule_version}`}
                    className={cn(
                      "min-w-0 rounded-panel border border-line px-4 py-3",
                      version.is_current ? "border-accent/30 bg-accent-soft/25" : "",
                      focusVersion === version.rule_version && "ring-2 ring-accent/40",
                    )}
                  >
                    <div className="flex flex-wrap items-center gap-2">
                      {showSelection ? (
                        <RowSelectionCheckbox config={tableSelection} row={version} />
                      ) : null}
                      <span className="font-mono text-xs font-medium text-ink">
                        {version.rule_version}
                      </span>
                      <Badge tone={versionStatusTone(version.status)} dot={false}>
                        {versionStatusLabel(version.status)}
                      </Badge>
                      <Badge tone={ruleValidationTone(version)} dot={false}>
                        {ruleValidationLabel(version)}
                      </Badge>
                    </div>
                    <dl className="mt-2 grid grid-cols-2 gap-x-4 gap-y-1 text-[11px]">
                      <div>
                        <dt className="text-ink-3">生效时间</dt>
                        <dd className="mt-0.5 text-ink-2">
                          {version.activated_at
                            ? formatTime(version.activated_at)
                            : "未生效"}
                        </dd>
                      </div>
                      <div className="min-w-0">
                        <dt className="text-ink-3">来源构建</dt>
                        <dd className="mt-0.5 truncate">
                          {version.source_build_id ? (
                            <Link
                              className="font-mono text-accent hover:underline"
                              to={`/builds/${encodeURIComponent(version.source_build_id)}`}
                              title={version.source_build_id}
                            >
                              {version.source_build_id}
                            </Link>
                          ) : (
                            <span className="text-ink-3">—</span>
                          )}
                        </dd>
                      </div>
                    </dl>
                    <div className="mt-3 flex flex-wrap items-center gap-2 border-t border-line pt-3">
                      <Button
                        size="sm"
                        variant="secondary"
                        title={`查看 ${version.rule_version} 的规则源码`}
                        onClick={() => setSourceVersion(version.rule_version)}
                      >
                        <FileCode2 size={13} aria-hidden="true" />
                        查看源码
                      </Button>
                      {!version.is_current ? (
                        <Button
                          size="sm"
                          variant="secondary"
                          disabled={readOnly || busy || Boolean(runBlocked)}
                          title={runBlocked ?? "用这个版本新建一次运行"}
                          onClick={() => onRunVersion(version.rule_version)}
                        >
                          <Play size={13} aria-hidden="true" />
                          用此版本运行
                        </Button>
                      ) : null}
                      {!version.is_current ? (
                        <Button
                          size="sm"
                          variant="secondary"
                          disabled={readOnly || busy || Boolean(blocked)}
                          title={blocked ?? "切换任务当前规则"}
                          onClick={() => setSwitchTarget(version)}
                        >
                          设为当前
                        </Button>
                      ) : null}
                      {!version.is_current ? (
                        <Button
                          size="sm"
                          variant="secondary"
                          className="text-danger hover:bg-danger-soft hover:text-danger"
                          disabled={readOnly || busy}
                          title={`删除规则版本 ${version.rule_version}`}
                          onClick={() => setDeleteTarget(version)}
                        >
                          <Trash2 size={13} aria-hidden="true" />
                          删除
                        </Button>
                      ) : null}
                    </div>
                    {blocked && !version.is_current ? (
                      <p className="mt-1.5 text-[11px] leading-4 text-ink-3">
                        设为当前：{blocked}
                        {runBlocked ? `；用此版本运行：${runBlocked}` : ""}
                      </p>
                    ) : runBlocked && !version.is_current ? (
                      <p className="mt-1.5 text-[11px] leading-4 text-ink-3">
                        用此版本运行：{runBlocked}
                      </p>
                    ) : null}
                  </li>
                );
              })}
            </ul>
          </div>
        )}
        <p className="flex flex-wrap items-center gap-x-4 gap-y-1 border-t border-line px-4 py-2 text-[11px] text-ink-3">
          <span className="inline-flex items-center gap-1.5">
            <ShieldCheck size={12} aria-hidden="true" />
            切换时校验规则文件哈希和版本归属。
          </span>
          <span className="inline-flex items-center gap-1.5">
            <GitBranch size={12} aria-hidden="true" />
            每个版本都能回到来源构建查看验证证据。
          </span>
          <span className="inline-flex items-center gap-1.5">
            <ExternalLink size={12} aria-hidden="true" />
            视图和排序为同一份数据；灰显按钮表示该版本不可切换或不可用于运行。
          </span>
        </p>
      </section>

      <BulkActionBar
        count={selection.selectedCount}
        noun="个规则版本"
        actions={[
          {
            key: "delete",
            label: `删除所选（${selectedDeletable.length}）`,
            icon: <Trash2 size={13} aria-hidden="true" />,
            danger: true,
            disabled: selectedDeletable.length === 0 || busy,
            hint:
              selectedDeletable.length === 0
                ? "所选版本都不可删除；当前规则不能删除。"
                : "打开批量删除预检",
            onClick: () => {
              setBatchVersions(selectedDeletable);
              setBatchOpen(true);
            },
          },
        ]}
        onClear={selection.clear}
        busy={busy}
      />

      {readOnly ? (
        <p className="text-xs text-ink-3">
          当前是只读服务：可以查看版本和源码，不能切换规则或删除版本。
        </p>
      ) : null}
      {error ? <ErrorNotice title="规则操作失败" message={error} compact /> : null}
      {notice ? (
        <InlineNotice tone="success" title="已完成">
          <p>{notice}</p>
          {activatedManualVersion ? (
            <div className="mt-2">
              <Button asChild size="sm" variant="secondary">
                <Link to={`/workbench/tasks/${encodeURIComponent(nodeId)}?start=1`}>
                  返回任务启动
                </Link>
              </Button>
            </div>
          ) : null}
        </InlineNotice>
      ) : null}

      <ConfirmActionDialog
        open={Boolean(switchTarget)}
        title={`切换到规则 ${switchTarget?.rule_version ?? ""}？`}
        description="任务当前规则会改变；下一次普通运行使用新规则。"
        consequence={`任务当前规则将从 ${currentVersion ?? "未绑定"} 切换为 ${
          switchTarget?.rule_version ?? ""
        }；历史运行、结果和审计不改写。`}
        confirmLabel="切换当前规则"
        busy={busy}
        error={error}
        onOpenChange={(open) => {
          if (!busy) {
            setSwitchTarget(open ? switchTarget : null);
            if (!open) setError("");
          }
        }}
        onConfirm={() => void switchCurrent()}
      />

      <RuleSourceDialog
        open={Boolean(sourceVersion)}
        onOpenChange={(open) => {
          if (!open) setSourceVersion(null);
        }}
        ruleId={rules.rule_id}
        ruleVersion={sourceVersion}
        title={`规则源码 ${sourceVersion ?? ""}`}
      />

      <RuleVersionCleanupDialog
        open={Boolean(deleteTarget)}
        ruleId={rules.rule_id}
        ruleVersion={deleteTarget?.rule_version ?? ""}
        allowRunPurge
        onOpenChange={(open) => {
          if (!open) setDeleteTarget(null);
        }}
        onCompleted={(result) => {
          selection.remove([deleteTarget?.rule_version ?? ""]);
          setDeleteTarget(null);
          void refresh();
          const runCount = result.run_cleanup?.run_ids.length ?? 0;
          setNotice(
            `已删除规则版本 ${result.rule_version}${
              runCount ? `，并彻底删除 ${runCount} 个关联运行` : ""
            }${result.moved_to_trash ? "（移入回收站）" : ""}。`,
          );
        }}
      />

      <RuleVersionBatchCleanupDialog
        open={batchOpen}
        ruleId={rules.rule_id}
        versions={batchVersions}
        onOpenChange={setBatchOpen}
        onCompleted={(result) => {
          selection.remove(result.versions);
          setBatchOpen(false);
          void refresh();
          setNotice(
            `已清理 ${result.versions.length} 个规则版本${
              result.run_cleanup?.run_ids.length
                ? `，并彻底删除 ${result.run_cleanup.run_ids.length} 个关联运行`
                : ""
            }。`,
          );
        }}
      />
    </div>
  );
}
