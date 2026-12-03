import { useState } from "react";
import { Link } from "react-router-dom";
import {
  ArrowRight,
  ClipboardCopy,
  ExternalLink,
  ListChecks,
  MessageSquareWarning,
  Play,
  ScrollText,
} from "lucide-react";
import type { TaskSummary } from "../../lib/api";
import { taskResultsUnavailable } from "./taskResults";
import { formatNumber, stopDetailCodeLabel, stopReasonLabel } from "../../lib/format";
import { Button } from "../../components/ui/Button";
import { PagePreviewLink } from "../preview/PagePreviewProvider";

type NextActionKind =
  "continue" | "failed-items" | "feedback" | "suggested" | "copy-suggested" | "logs";

export interface TaskNextStep {
  tone: "warning" | "danger";
  title: string;
  description: string;
  actions: NextActionKind[];
  feedbackLabel?: string;
}

function languageMismatch(task: TaskSummary): boolean {
  return (
    task.stop_detail_code === "language_mismatch" ||
    task.language_check?.status === "mismatch"
  );
}

export function taskNextStep(task: TaskSummary): TaskNextStep | null {
  const failed = task.counts.failed_products ?? 0;
  const valid = task.counts.valid_products ?? 0;

  if (taskResultsUnavailable(task)) return null;

  if (languageMismatch(task)) {
    const check = task.language_check;
    const expected = check?.expected || "未配置";
    const actual = check?.actual || "未知";
    const actions: NextActionKind[] = [];
    if (check?.suggested_url) {
      actions.push("suggested", "copy-suggested");
    }
    actions.push("feedback", "logs");
    return {
      tone: "warning",
      title: "页面语言与目标不一致，采集已停止",
      description: `预期 ${expected}，页面实际 ${actual}。${
        check?.suggested_url
          ? "可先打开建议入口核对内容，或记录语言／市场问题后再调整任务。"
          : "可直接记录语言／市场问题，或查看运行日志确认停止位置。"
      }`,
      actions,
      feedbackLabel: "记录语言或市场问题",
    };
  }

  if (
    task.cross_mode &&
    task.continue_hint &&
    (task.state === "FINISHED" || task.state === "CANCELLED")
  ) {
    const actions: NextActionKind[] = [];
    if (failed > 0) actions.push("failed-items");
    actions.push("feedback", "logs");
    return {
      tone: "warning",
      title: "采集模式已切换，旧运行不能续采",
      description: task.continue_hint,
      actions,
    };
  }

  if (task.can_continue) {
    const actions: NextActionKind[] = ["continue"];
    if (failed > 0) actions.push("failed-items");
    actions.push("feedback");
    return {
      tone: "warning",
      title: "还有未采完的目标",
      description: `当前已保留 ${formatNumber(valid)} 件有效商品。续采会沿用当前运行和已采数据，不会新建运行。`,
      actions,
    };
  }

  if (task.outcome === "PARTIAL" && failed > 0) {
    return {
      tone: "warning",
      title: "结果不完整，仍有失败项",
      description: `运行已结束，但有 ${formatNumber(failed)} 个失败项。先看失败类型，再决定重试、修复规则或记录结果问题。`,
      actions: ["failed-items", "feedback", "logs"],
    };
  }

  if (task.outcome === "FAILED") {
    return {
      tone: "danger",
      title: `运行失败：${stopReasonLabel(task.stop_reason)}`,
      description: `没有产出可用商品。先查看运行日志和停止证据，再决定新建运行、修复规则或记录结果问题。`,
      actions: ["feedback", "logs"],
    };
  }

  if (
    task.recovery_state === "RESULT_INCOMPLETE" ||
    task.recovery_state === "EXPORT_PENDING"
  ) {
    return {
      tone: "warning",
      title: "结果正在恢复或需要重建",
      description:
        task.recovery_state === "EXPORT_PENDING"
          ? "运行已结束，但导出仍在处理；先查看运行日志，必要时重新导出。"
          : "商品明细不完整，系统已保留可用结果；先查看运行日志，再决定是否新建运行。",
      actions: ["logs", "feedback"],
    };
  }

  if (
    task.state === "FINISHED" &&
    task.outcome === "COMPLETED" &&
    task.task_type === "product" &&
    valid === 0
  ) {
    return {
      tone: "warning",
      title: "运行完成，但没有有效商品",
      description:
        "先核对入口、范围和市场是否符合预期；如果页面本应有商品，记录结果问题并附上样本。",
      actions: ["feedback", "logs"],
    };
  }

  return null;
}

async function copyText(value: string): Promise<void> {
  if (navigator.clipboard?.writeText) {
    await navigator.clipboard.writeText(value);
    return;
  }
  const textarea = document.createElement("textarea");
  textarea.value = value;
  textarea.setAttribute("readonly", "");
  textarea.style.position = "fixed";
  textarea.style.opacity = "0";
  document.body.appendChild(textarea);
  textarea.select();
  const copied = document.execCommand("copy");
  textarea.remove();
  if (!copied) throw new Error("浏览器拒绝了复制操作");
}

interface TaskNextActionsProps {
  task: TaskSummary;
  onRecordIssue: () => void;
}

export function TaskNextActions({ task, onRecordIssue }: TaskNextActionsProps) {
  const step = taskNextStep(task);
  const [copyState, setCopyState] = useState<"idle" | "copied" | "error">("idle");

  if (!step) return null;

  const suggestedUrl = task.language_check?.suggested_url ?? "";
  const danger = step.tone === "danger";

  async function copySuggested() {
    if (!suggestedUrl) return;
    try {
      await copyText(suggestedUrl);
      setCopyState("copied");
    } catch {
      setCopyState("error");
    }
  }

  return (
    <section
      aria-label="下一步"
      className={
        danger
          ? "rounded-panel border border-danger/25 bg-danger-soft px-4 py-4 sm:px-5"
          : "rounded-panel border border-warning/25 bg-warning-soft px-4 py-4 sm:px-5"
      }
    >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2
            className={
              danger
                ? "text-[17px] leading-6 font-semibold text-danger"
                : "text-[17px] leading-6 font-semibold text-warning"
            }
          >
            {step.title}
          </h2>
          <p className="mt-1 max-w-3xl text-sm leading-6 text-ink-2">
            {step.description}
          </p>
          {task.stop_detail_code && !languageMismatch(task) ? (
            <p className="mt-1 text-xs leading-5 text-ink-3">
              停止代码：{stopDetailCodeLabel(task.stop_detail_code)}
            </p>
          ) : null}
        </div>
      </div>

      <div className="mt-3 flex flex-wrap items-center gap-2">
        {step.actions.includes("continue") ? (
          <Button asChild size="sm" variant="secondary">
            <Link to={`/workbench?continue=${encodeURIComponent(task.task_id)}`}>
              <Play size={13} aria-hidden="true" />
              续采此运行
            </Link>
          </Button>
        ) : null}
        {step.actions.includes("failed-items") ? (
          <Button asChild size="sm" variant="secondary">
            <Link to="?items=failed">
              <ListChecks size={13} aria-hidden="true" />
              查看失败项
            </Link>
          </Button>
        ) : null}
        {step.actions.includes("suggested") && suggestedUrl ? (
          <Button asChild size="sm" variant="secondary">
            <PagePreviewLink href={suggestedUrl} taskId={task.task_id}>
              <ExternalLink size={13} aria-hidden="true" />
              打开建议入口
            </PagePreviewLink>
          </Button>
        ) : null}
        {step.actions.includes("copy-suggested") && suggestedUrl ? (
          <Button size="sm" onClick={() => void copySuggested()}>
            <ClipboardCopy size={13} aria-hidden="true" />
            {copyState === "copied" ? "已复制" : "复制建议入口"}
          </Button>
        ) : null}
        {step.actions.includes("feedback") ? (
          <Button size="sm" onClick={onRecordIssue}>
            <MessageSquareWarning size={13} aria-hidden="true" />
            {step.feedbackLabel ?? "记录结果问题"}
            <ArrowRight size={13} aria-hidden="true" />
          </Button>
        ) : null}
        {step.actions.includes("logs") ? (
          <Button asChild size="sm">
            <Link to={`/workbench?task=${encodeURIComponent(task.task_id)}`}>
              <ScrollText size={13} aria-hidden="true" />
              查看运行日志
            </Link>
          </Button>
        ) : null}
      </div>

      {copyState === "copied" ? (
        <p className="mt-2 text-xs leading-5 text-ink-2" role="status">
          建议入口已复制。
        </p>
      ) : null}
      {copyState === "error" ? (
        <p className="mt-2 text-xs leading-5 text-danger" role="alert">
          复制失败，请手动选择建议入口。
        </p>
      ) : null}
    </section>
  );
}
