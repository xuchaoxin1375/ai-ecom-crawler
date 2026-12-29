import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { getManualSettings, setManualSettings } from "../../lib/api";
import { Switch } from "../../components/ui/Switch";

interface ManualCollectorSettingsCardProps {
  readOnly: boolean;
}

export function ManualCollectorSettingsCard({
  readOnly,
}: ManualCollectorSettingsCardProps) {
  const queryClient = useQueryClient();
  const settingsQuery = useQuery({
    queryKey: ["manual-settings"],
    queryFn: ({ signal }) => getManualSettings(signal),
  });
  const mutation = useMutation({
    mutationFn: (enabled: boolean) => setManualSettings(enabled),
    onSuccess: (data) => {
      queryClient.setQueryData(["manual-settings"], data);
    },
  });
  const enabled = Boolean(settingsQuery.data?.enabled);
  const busy = mutation.isPending;

  return (
    <section
      aria-labelledby="manual-collector-settings-title"
      className="rounded-panel border border-line bg-surface"
    >
      <header className="border-b border-line px-4 py-4 sm:px-6">
        <h2
          id="manual-collector-settings-title"
          className="text-[17px] leading-6 font-semibold text-ink"
        >
          通用人工采集
        </h2>
        <p className="mt-1 text-sm leading-6 text-ink-2">
          面向技术运营／维护者的可选确定性入口。开启后任务详情「规则」页签会出现“通用采集”，可在静态样本上选行、定义字段、试跑并发布候选版本。
        </p>
      </header>
      <div className="flex flex-col gap-3 px-4 py-4 sm:flex-row sm:items-start sm:justify-between sm:px-6">
        <div className="min-w-0">
          <label
            htmlFor="manual-collector-enabled"
            className="text-sm font-medium text-ink"
          >
            启用通用人工采集
          </label>
          <p
            id="manual-collector-enabled-hint"
            className="mt-1 max-w-2xl text-xs leading-5 text-ink-3"
          >
            默认关闭；关闭时入口隐藏，草稿、样本、试跑与发布 API
            不可用，不会自动切换任务当前规则，也不会删除已发布候选与历史运行数据。开启后不需要重启。
          </p>
        </div>
        <Switch
          checked={enabled}
          disabled={readOnly || busy || settingsQuery.isPending}
          label="启用通用人工采集"
          describedBy="manual-collector-enabled-hint"
          onChange={(next) => mutation.mutate(next)}
        />
      </div>
      <div className="border-t border-line px-4 py-3 sm:px-6">
        {settingsQuery.isPending ? (
          <p className="text-xs text-ink-3" role="status">
            正在读取通用人工采集开关…
          </p>
        ) : settingsQuery.isError ? (
          <p className="text-sm text-danger" role="alert">
            读取通用人工采集开关失败：
            {settingsQuery.error instanceof Error
              ? settingsQuery.error.message
              : "刷新页面后重试。"}
          </p>
        ) : (
          <p className="text-xs leading-5 text-ink-3" role="status">
            {enabled
              ? "通用人工采集已开启：任务详情「规则」页签显示入口，候选激活仍走现有规则门禁。"
              : "通用人工采集未开启：任务详情不显示入口，草稿、样本、试跑与发布 API 返回 404。"}
          </p>
        )}
        {readOnly ? (
          <p className="mt-2 text-xs leading-5 text-warning">
            当前是只读服务：可以查看状态，不能修改开关。
          </p>
        ) : null}
        {mutation.isError ? (
          <p className="mt-2 text-sm text-danger" role="alert">
            保存开关失败：
            {mutation.error instanceof Error
              ? mutation.error.message
              : String(mutation.error)}
          </p>
        ) : null}
      </div>
    </section>
  );
}
