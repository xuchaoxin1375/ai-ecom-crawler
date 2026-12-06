import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import {
  getTask,
  getTaskItems,
  startWorkbenchTask,
  type WorkbenchRunBrief,
} from "../../lib/api";
import { Button } from "../../components/ui/Button";
import {
  previewAttributes,
  previewImage,
  previewName,
  previewPrice,
} from "../sites/site";

interface WorkbenchRuleSampleSectionProps {
  nodeId: string;
  currentRun: WorkbenchRunBrief | null;
  taskVersion: string | null;
  readOnly: boolean;
  defaultSampleUrl?: string;
  onChanged: () => void;
}

function requestId(prefix: string): string {
  if (typeof crypto !== "undefined" && "randomUUID" in crypto) {
    return `${prefix}-${crypto.randomUUID()}`;
  }
  return `${prefix}-${Date.now()}-${Math.random().toString(16).slice(2)}`;
}

/**
 * One-product sample run and same-URL comparison. Shared by the workbench
 * rule drawer and the task detail rules tab so both entry points use the same
 * request, polling and comparison logic.
 */
export function WorkbenchRuleSampleSection({
  nodeId,
  currentRun,
  taskVersion,
  readOnly,
  defaultSampleUrl = "",
  onChanged,
}: WorkbenchRuleSampleSectionProps) {
  const queryClient = useQueryClient();
  const restoredSample = currentRun?.sample_url ? currentRun : null;
  const [sampleUrl, setSampleUrl] = useState(restoredSample?.sample_url ?? "");
  const [sampleTaskId, setSampleTaskId] = useState<string | null>(
    restoredSample?.task_id ?? null,
  );
  const [baselineTaskId, setBaselineTaskId] = useState<string | null>(
    restoredSample?.sample_baseline_task_id ?? null,
  );
  const [sampleBusy, setSampleBusy] = useState(false);
  const [sampleError, setSampleError] = useState("");
  const [sampleNotice, setSampleNotice] = useState("");

  const effectiveSampleUrl = sampleUrl || defaultSampleUrl;
  const sampleTaskQuery = useQuery({
    queryKey: ["task", sampleTaskId],
    queryFn: ({ signal }) => getTask(sampleTaskId ?? "", signal),
    enabled: Boolean(sampleTaskId),
    refetchInterval: (query) => {
      const state = query.state.data?.state;
      return state && ["FINISHED", "CANCELLED", "FAILED"].includes(state)
        ? false
        : 5_000;
    },
  });
  const sampleItemQuery = useQuery({
    queryKey: ["sample-item", sampleTaskId, effectiveSampleUrl],
    queryFn: ({ signal }) =>
      getTaskItems(
        sampleTaskId ?? "",
        "product",
        5,
        0,
        undefined,
        "asc",
        signal,
        true,
        effectiveSampleUrl,
      ),
    enabled: Boolean(sampleTaskId && effectiveSampleUrl),
    retry: false,
    refetchInterval: (query) =>
      query.state.data?.items.some((item) => item.state === "DONE") ? false : 5_000,
  });
  const baselineItemQuery = useQuery({
    queryKey: ["baseline-item", baselineTaskId, effectiveSampleUrl],
    queryFn: ({ signal }) =>
      getTaskItems(
        baselineTaskId ?? "",
        "product",
        5,
        0,
        undefined,
        "asc",
        signal,
        true,
        effectiveSampleUrl,
      ),
    enabled: Boolean(baselineTaskId && effectiveSampleUrl),
    retry: false,
  });

  const sampleItem = useMemo(
    () => sampleItemQuery.data?.items[0] ?? null,
    [sampleItemQuery.data],
  );
  const baselineItem = useMemo(
    () => baselineItemQuery.data?.items[0] ?? null,
    [baselineItemQuery.data],
  );

  async function startSample() {
    if (!effectiveSampleUrl.trim()) return;
    setSampleBusy(true);
    setSampleError("");
    setSampleNotice("");
    try {
      const baseline = currentRun?.task_id ?? null;
      const response = await startWorkbenchTask(nodeId, {
        request_id: requestId("rule-sample"),
        sample_url: effectiveSampleUrl.trim(),
      });
      if (!response.task) {
        throw new Error(
          response.build?.error || "样本运行未创建；请检查规则和站点状态。",
        );
      }
      setBaselineTaskId(baseline);
      setSampleTaskId(response.task.task_id);
      setSampleNotice(
        `样本运行 ${response.task.task_id} 已入队；完成后会在下方与旧任务同 URL 对比。`,
      );
      await queryClient.invalidateQueries({ queryKey: ["workbench-tree"] });
      onChanged();
    } catch (exc) {
      setSampleError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setSampleBusy(false);
    }
  }

  return (
    <section className="mt-4 rounded-panel border border-line p-4">
      <h2 className="text-sm font-semibold text-ink">样本验证</h2>
      <p className="mt-1 text-xs leading-5 text-ink-3">
        用任务当前规则定向跑 1 件商品，并与旧任务同 URL 对比。
      </p>
      {!taskVersion ? (
        <p className="mt-2 rounded-control bg-warning-soft px-3 py-2 text-xs leading-5 text-warning">
          任务还没有当前规则；完成接入并激活后再运行样本。
        </p>
      ) : null}
      <div className="mt-2 flex flex-col gap-2 sm:flex-row">
        <input
          type="url"
          className="h-10 min-w-0 flex-1 rounded-control border border-line bg-surface px-3 text-xs text-ink outline-none focus:border-accent focus:ring-2 focus:ring-accent/20"
          value={effectiveSampleUrl}
          onChange={(event) => setSampleUrl(event.target.value)}
          placeholder="https://example.com/product.html"
          aria-label="样本商品 URL"
          disabled={sampleBusy}
        />
        <Button
          size="sm"
          variant="primary"
          disabled={
            readOnly || sampleBusy || !effectiveSampleUrl.trim() || !taskVersion
          }
          onClick={() => void startSample()}
        >
          {sampleBusy ? "启动中…" : "跑 1 件样本"}
        </Button>
      </div>
      {sampleError ? (
        <p className="mt-2 rounded-control bg-danger-soft px-3 py-2 text-xs leading-5 text-danger">
          {sampleError}
        </p>
      ) : null}
      {sampleNotice ? (
        <p className="mt-2 rounded-control bg-success-soft px-3 py-2 text-xs leading-5 text-success">
          {sampleNotice}
        </p>
      ) : null}
      {sampleTaskId ? (
        <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-ink-3">
          <Link
            className="font-medium text-accent hover:underline"
            to={`/tasks/${encodeURIComponent(sampleTaskId)}`}
          >
            查看样本运行 {sampleTaskId}
          </Link>
          <span>状态：{sampleTaskQuery.data?.state ?? "QUEUED"}</span>
        </div>
      ) : null}
      {sampleItem?.state === "DONE" ? (
        <div className="mt-3 overflow-x-auto">
          <table className="w-full min-w-[420px] text-left text-xs">
            <thead className="text-[11px] text-ink-3">
              <tr>
                <th className="w-16 pb-1 font-medium">字段</th>
                <th className="pb-1 font-medium">旧任务</th>
                <th className="pb-1 font-medium">样本运行</th>
              </tr>
            </thead>
            <tbody className="align-top text-ink-2">
              {[
                [
                  "名称",
                  baselineItem ? previewName(baselineItem) : "旧运行无此 URL",
                  previewName(sampleItem),
                ],
                [
                  "价格",
                  baselineItem ? previewPrice(baselineItem) : "—",
                  previewPrice(sampleItem),
                ],
                [
                  "属性",
                  baselineItem ? previewAttributes(baselineItem) || "—" : "—",
                  previewAttributes(sampleItem) || "—",
                ],
                [
                  "主图",
                  baselineItem ? previewImage(baselineItem) || "—" : "—",
                  previewImage(sampleItem) || "—",
                ],
              ].map(([label, before, after]) => (
                <tr key={label} className="border-t border-line">
                  <th className="py-1.5 pr-2 font-medium text-ink-3">{label}</th>
                  <td className="max-w-[180px] break-words py-1.5 pr-2">{before}</td>
                  <td className="max-w-[180px] break-words py-1.5">{after}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : sampleTaskId ? (
        <p className="mt-2 text-xs text-ink-3">样本运行中，完成后自动显示新旧对比。</p>
      ) : null}
    </section>
  );
}
