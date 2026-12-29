import { Link, useParams } from "react-router-dom";
import { useQuery } from "@tanstack/react-query";
import {
  ApiError,
  getManualDraft,
  getSystemInfo,
  getWorkbenchTaskDetail,
} from "../../lib/api";
import { Button } from "../../components/ui/Button";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { LoadingState } from "../../components/ui/LoadingState";
import { PageHeader } from "../../components/ui/PageHeader";
import { ManualEditor } from "./ManualEditor";

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

export function ManualEditorPage() {
  const { nodeId = "", draftId = "" } = useParams();
  const systemQuery = useQuery({
    queryKey: ["system-info"],
    queryFn: ({ signal }) => getSystemInfo(signal),
    staleTime: 30_000,
  });
  const taskQuery = useQuery({
    queryKey: ["workbench-task-detail", nodeId],
    queryFn: ({ signal }) => getWorkbenchTaskDetail(nodeId, signal),
    enabled: Boolean(nodeId),
  });
  const draftQuery = useQuery({
    queryKey: ["manual-draft", draftId],
    queryFn: ({ signal }) => getManualDraft(draftId, signal),
    enabled: Boolean(draftId),
    retry: false,
  });

  const backToTask = `/workbench/tasks/${encodeURIComponent(nodeId)}?view=rules`;
  const backButton = (
    <Button asChild variant="secondary">
      <Link to={backToTask}>返回任务规则</Link>
    </Button>
  );

  if (!nodeId || !draftId) {
    return (
      <ErrorNotice
        title="无法打开通用采集"
        message="链接缺少任务节点或草稿编号，请从任务详情「规则」页签重新进入。"
      />
    );
  }

  if (draftQuery.isError) {
    const error = draftQuery.error;
    const disabled =
      error instanceof ApiError &&
      (error.code === "MANUAL_DISABLED" || (error.status === 404 && !error.code));
    if (disabled) {
      return (
        <div className="space-y-4">
          <PageHeader
            eyebrow="通用采集"
            title="功能未启用"
            description="通用人工采集当前已关闭：任务详情不显示入口，草稿、样本、试跑与发布 API 也不可用。可在「设置 → 采集计划」开启，已发布候选与历史运行数据保持不变。"
            actions={backButton}
          />
        </div>
      );
    }
    return (
      <div className="space-y-4">
        <ErrorNotice
          title="无法读取通用采集草稿"
          message={errorText(error)}
          onRetry={() => void draftQuery.refetch()}
        />
        <div className="flex flex-wrap gap-2">
          <Button asChild variant="secondary">
            <Link to={backToTask}>返回任务规则</Link>
          </Button>
          <Button asChild variant="ghost">
            <Link to="/workbench">返回任务工作台</Link>
          </Button>
        </div>
      </div>
    );
  }

  if (draftQuery.isPending || taskQuery.isPending || systemQuery.isPending) {
    return (
      <LoadingState
        label="正在读取通用采集草稿…"
        description="加载草稿正文、任务入口与只读状态。"
      />
    );
  }

  if (taskQuery.isError || !taskQuery.data) {
    return (
      <div className="space-y-4">
        <ErrorNotice
          title="无法读取任务信息"
          message={errorText(taskQuery.error ?? "任务节点不存在")}
          onRetry={() => void taskQuery.refetch()}
        />
        {backButton}
      </div>
    );
  }

  if (systemQuery.isError || !systemQuery.data) {
    return (
      <div className="space-y-4">
        <ErrorNotice
          title="无法读取服务状态"
          message={errorText(systemQuery.error ?? "服务状态不可用")}
          onRetry={() => void systemQuery.refetch()}
        />
        {backButton}
      </div>
    );
  }

  const draft = draftQuery.data;
  if (!draft) {
    return (
      <div className="space-y-4">
        <ErrorNotice
          title="草稿不存在"
          message="草稿可能已被删除，请返回任务规则重新选择。"
        />
        {backButton}
      </div>
    );
  }

  if (draft.legacy) {
    return (
      <div className="space-y-4">
        <PageHeader
          eyebrow="通用采集"
          title="旧版草稿（只读）"
          description="该草稿使用旧 manual-v0 结构，仅只读保留，不会被静默改写为 manual-v1。请返回任务规则新建草稿，或删除旧草稿后重新配置。"
          actions={backButton}
        />
        <p className="text-xs text-ink-3">
          草稿编号 <code className="font-mono">{draft.draft_id}</code> · 修订 r
          {draft.revision}
        </p>
      </div>
    );
  }

  const detail = taskQuery.data;
  return (
    <ManualEditor
      key={draft.draft_id}
      nodeId={nodeId}
      taskName={detail.node.name}
      taskEntryUrl={detail.definition.input_url}
      initialDraft={draft}
      readOnly={Boolean(systemQuery.data.runtime.read_only)}
    />
  );
}
