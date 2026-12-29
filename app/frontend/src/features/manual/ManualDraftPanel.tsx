import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  createManualDraft,
  getManualSettings,
  listManualDrafts,
  type ManualDraftSummary,
  type WorkbenchTaskRuleRecord,
} from "../../lib/api";
import { ApiError } from "../../lib/apiCore";
import { formatTime } from "../../lib/format";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { DataTable, type DataTableColumn } from "../../components/ui/DataTable";
import { EmptyState } from "../../components/ui/EmptyState";
import { ErrorNotice } from "../../components/ui/ErrorNotice";

interface ManualDraftPanelProps {
  nodeId: string;
  readOnly: boolean;
  versions: WorkbenchTaskRuleRecord[];
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

function candidateVersionForDraft(
  draftId: string,
  versions: WorkbenchTaskRuleRecord[],
): WorkbenchTaskRuleRecord | null {
  const needle = `manual draft ${draftId}`;
  const matches = versions.filter((version) =>
    String(version.notes || "").includes(needle),
  );
  if (!matches.length) return null;
  return [...matches].sort((a, b) =>
    String(b.created_at || "").localeCompare(String(a.created_at || "")),
  )[0];
}

/**
 * Task-detail rules tab entry for the optional manual collector. Rendered only
 * when the server-side feature switch is on; the empty state offers the only
 * primary action (create a blank draft bound to the task's current rule id).
 */
export function ManualDraftPanel({
  nodeId,
  readOnly,
  versions,
}: ManualDraftPanelProps) {
  const navigate = useNavigate();
  const queryClient = useQueryClient();
  const [createError, setCreateError] = useState("");

  const settingsQuery = useQuery({
    queryKey: ["manual-settings"],
    queryFn: ({ signal }) => getManualSettings(signal),
  });
  const enabled = Boolean(settingsQuery.data?.enabled);
  const draftsQuery = useQuery({
    queryKey: ["manual-drafts", nodeId],
    queryFn: ({ signal }) => listManualDrafts(nodeId, signal),
    enabled,
  });
  const createMutation = useMutation({
    mutationFn: () => createManualDraft(nodeId),
    onSuccess: async (draft) => {
      await queryClient.invalidateQueries({ queryKey: ["manual-drafts", nodeId] });
      navigate(
        `/tasks/${encodeURIComponent(nodeId)}/manual/${encodeURIComponent(draft.draft_id)}`,
      );
    },
    onError: (error) => {
      setCreateError(errorText(error));
    },
  });

  if (settingsQuery.isPending || !enabled) return null;

  const drafts = draftsQuery.data?.items ?? [];
  const createDisabled = readOnly || createMutation.isPending;
  const createButton = (
    <Button
      size="sm"
      variant={drafts.length ? "secondary" : "primary"}
      disabled={createDisabled}
      title={readOnly ? "只读服务不能新建草稿" : "新建通用采集草稿"}
      onClick={() => {
        setCreateError("");
        createMutation.mutate();
      }}
    >
      {createMutation.isPending ? "正在新建…" : "新建草稿"}
    </Button>
  );

  const columns: DataTableColumn<ManualDraftSummary>[] = [
    {
      key: "draft",
      header: "草稿",
      width: 190,
      minWidth: 150,
      cell: (draft) => (
        <div className="min-w-0">
          <span
            className="block truncate font-mono text-xs text-ink"
            title={draft.draft_id}
          >
            {draft.draft_id}
          </span>
          {draft.legacy ? (
            <Badge tone="warning" dot={false} className="mt-1">
              旧版草稿 · 只读
            </Badge>
          ) : null}
        </div>
      ),
    },
    {
      key: "revision",
      header: "修订",
      width: 80,
      minWidth: 70,
      cell: (draft) => (
        <span className="font-mono text-xs tabular text-ink-2">r{draft.revision}</span>
      ),
    },
    {
      key: "updated",
      header: "更新时间",
      width: 150,
      minWidth: 130,
      cell: (draft) => (
        <span className="tabular text-ink-2">{formatTime(draft.updated_at)}</span>
      ),
    },
    {
      key: "candidate",
      header: "候选状态",
      width: 170,
      minWidth: 130,
      cell: (draft) => {
        const candidate = candidateVersionForDraft(draft.draft_id, versions);
        return candidate ? (
          <Badge
            tone={candidate.status === "candidate" ? "warning" : "success"}
            dot={false}
          >
            候选 {candidate.rule_version}
          </Badge>
        ) : (
          <span className="text-ink-3">未发布候选</span>
        );
      },
    },
    {
      key: "actions",
      header: "操作",
      width: 120,
      minWidth: 100,
      align: "right",
      resizable: false,
      cell: (draft) => (
        <Button asChild size="sm" variant="secondary">
          <Link
            to={`/tasks/${encodeURIComponent(nodeId)}/manual/${encodeURIComponent(draft.draft_id)}`}
            title={`打开草稿 ${draft.draft_id}`}
          >
            {draft.legacy ? "查看旧草稿" : "继续编辑"}
          </Link>
        </Button>
      ),
    },
  ];

  return (
    <section
      aria-labelledby="manual-draft-panel-title"
      className="rounded-panel border border-line bg-surface"
    >
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-line px-4 py-3">
        <div>
          <h2 id="manual-draft-panel-title" className="text-sm font-semibold text-ink">
            通用采集
          </h2>
          <p className="mt-0.5 text-[11px] leading-5 text-ink-3">
            在静态样本页上定义行与字段、试跑并发布候选版本；发布不会自动激活或启动运行，仍需在规则版本中确认。
          </p>
        </div>
        {drafts.length > 0 ? createButton : null}
      </header>
      {draftsQuery.isPending ? (
        <p className="px-4 py-5 text-xs text-ink-3" role="status">
          正在读取通用采集草稿…
        </p>
      ) : draftsQuery.isError ? (
        <div className="px-4 py-4">
          <ErrorNotice
            compact
            title="读取通用采集草稿失败"
            message={
              draftsQuery.error instanceof ApiError &&
              draftsQuery.error.code === "MANUAL_DISABLED"
                ? "通用人工采集未启用"
                : errorText(draftsQuery.error)
            }
            onRetry={() => void draftsQuery.refetch()}
          />
        </div>
      ) : drafts.length === 0 ? (
        <EmptyState
          title="还没有通用采集草稿"
          description="新建草稿后先抓取一张公开列表或表格样本页，再在样本上选出代表行与字段；配置会绑定当前任务的规则身份。"
          action={createButton}
        />
      ) : (
        <DataTable
          caption="通用采集草稿"
          columns={columns}
          rows={drafts}
          rowKey={(draft) => draft.draft_id}
          resizeKey="manual-draft-list"
          mobileCards
          cellPaddingClassName="py-2"
        />
      )}
      {createError ? (
        <div className="px-4 pb-4">
          <ErrorNotice title="新建草稿失败" message={createError} compact />
        </div>
      ) : null}
      {readOnly ? (
        <p className="border-t border-line px-4 py-2 text-[11px] leading-5 text-ink-3">
          当前是只读服务：可以打开查看草稿与源码，不能新建草稿、抓取样本或发布候选。
        </p>
      ) : null}
    </section>
  );
}
