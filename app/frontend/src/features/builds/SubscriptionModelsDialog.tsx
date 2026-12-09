import * as Dialog from "@radix-ui/react-dialog";
import { useMutation } from "@tanstack/react-query";
import { ChevronDown, ChevronUp, RefreshCw, X } from "lucide-react";
import { useMemo, useState } from "react";
import {
  checkSubscriptionModel,
  type SubscriptionModel,
  type SubscriptionModelCheckResponse,
} from "../../lib/api";
import { formatNumber, formatTime } from "../../lib/format";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { EmptyState } from "../../components/ui/EmptyState";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { SearchInput } from "../../components/ui/SearchInput";
import { Select } from "../../components/ui/Input";
import { ModelHealthDetails } from "./ModelHealthDetails";
import { probeCodeLabel } from "./modelHealth";

const USAGE_LABELS: Record<string, string> = {
  go: "Go",
  "go-plus": "Go Plus",
  "go-teams": "Go Teams",
};

function modelText(model: SubscriptionModel): string {
  return [model.name, model.id, model.description].join(" ").toLowerCase();
}

function usageText(usage: Record<string, number>): string {
  return Object.entries(usage)
    .map(([key, value]) => `${USAGE_LABELS[key] ?? key} $${formatNumber(value)}`)
    .join(" · ");
}

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

export function SubscriptionModelsDialog({
  open,
  accountId,
  providerLabel,
  models,
  loading,
  error,
  onOpenChange,
  onRetry,
  onHealth,
}: {
  open: boolean;
  accountId: string;
  providerLabel: string;
  models: SubscriptionModel[];
  loading: boolean;
  error?: string;
  onOpenChange: (open: boolean) => void;
  onRetry: () => void;
  onHealth: (payload: SubscriptionModelCheckResponse) => void;
}) {
  const [query, setQuery] = useState("");
  const [showDisabled, setShowDisabled] = useState(false);
  const [variants, setVariants] = useState<Record<string, string>>({});
  const [expanded, setExpanded] = useState<Record<string, boolean>>({});
  const [checkErrors, setCheckErrors] = useState<Record<string, string>>({});

  const checkMutation = useMutation({
    mutationFn: ({ modelId, variant }: { modelId: string; variant: string }) =>
      checkSubscriptionModel(accountId, modelId, variant),
    onSuccess: (payload) => {
      setCheckErrors((current) => ({ ...current, [payload.model_id]: "" }));
      onHealth(payload);
    },
    onError: (cause, variables) => {
      setCheckErrors((current) => ({
        ...current,
        [variables.modelId]: errorText(cause),
      }));
    },
  });

  const checkingId = checkMutation.isPending
    ? (checkMutation.variables?.modelId ?? null)
    : null;

  function handleOpenChange(next: boolean) {
    if (!next) setCheckErrors({});
    onOpenChange(next);
  }

  const disabledCount = models.filter(
    (model) => model.subscription_enabled === false,
  ).length;
  const enabledCount = models.length - disabledCount;

  const filtered = useMemo(() => {
    const text = query.trim().toLowerCase();
    return models.filter((model) => {
      if (!showDisabled && model.subscription_enabled === false) return false;
      return !text || modelText(model).includes(text);
    });
  }, [models, query, showDisabled]);

  return (
    <Dialog.Root open={open} onOpenChange={handleOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-50 bg-ink/35" />
        <Dialog.Content className="animate-dialog-in fixed left-1/2 top-1/2 z-50 flex max-h-[88vh] w-[min(840px,calc(100vw-24px))] -translate-x-1/2 -translate-y-1/2 flex-col overflow-hidden rounded-overlay border border-line bg-surface shadow-overlay">
          <header className="flex items-start justify-between gap-4 border-b border-line px-4 py-4 sm:px-6">
            <div className="min-w-0">
              <Dialog.Title className="text-[20px] leading-7 font-semibold tracking-[-0.01em] text-ink">
                {providerLabel} 模型目录
              </Dialog.Title>
              <Dialog.Description className="mt-1 text-sm leading-6 text-ink-2">
                来自供应商目录；可以按模型测试当前账号的调用权限。未订阅启用的模型默认隐藏。测试会发送一次最小请求，但不校验全部端点，也不会加入构建模型池。
              </Dialog.Description>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control text-ink-3 hover:bg-surface-muted hover:text-ink"
                aria-label="关闭模型目录"
              >
                <X size={17} aria-hidden="true" />
              </button>
            </Dialog.Close>
          </header>

          <div className="flex flex-wrap items-center gap-3 border-b border-line px-4 py-3 sm:px-6">
            <SearchInput
              aria-label="搜索模型"
              className="min-w-48 flex-1"
              value={query}
              placeholder="搜索模型名称、ID 或说明"
              onChange={(event) => setQuery(event.target.value)}
              onClear={() => setQuery("")}
              clearLabel="清除模型搜索"
            />
            {disabledCount > 0 ? (
              <Button
                size="sm"
                variant={showDisabled ? "secondary" : "ghost"}
                aria-pressed={showDisabled}
                onClick={() => setShowDisabled((value) => !value)}
              >
                {showDisabled ? "隐藏未启用" : `显示未启用 (${disabledCount})`}
              </Button>
            ) : null}
            <span className="text-xs text-ink-3">
              {loading && models.length === 0
                ? "正在读取…"
                : disabledCount > 0
                  ? `${filtered.length} / ${models.length} 个模型 · 已启用 ${enabledCount}`
                  : `${filtered.length} / ${models.length} 个模型`}
            </span>
            <Button size="sm" variant="ghost" onClick={onRetry} disabled={loading}>
              <RefreshCw
                size={13}
                aria-hidden="true"
                className={loading ? "animate-spin" : undefined}
              />
              {loading ? "读取中…" : "刷新目录"}
            </Button>
          </div>

          <div className="min-h-0 flex-1 overflow-y-auto px-4 py-4 sm:px-6">
            {error ? (
              <ErrorNotice
                title="读取模型目录失败"
                message={error}
                compact
                onRetry={onRetry}
              />
            ) : loading && models.length === 0 ? (
              <p className="text-sm text-ink-3" role="status">
                正在读取模型目录…
              </p>
            ) : filtered.length === 0 ? (
              <EmptyState
                title={models.length ? "没有匹配的模型" : "目录为空"}
                description={
                  models.length
                    ? "换个关键词，或清除搜索后查看全部模型。"
                    : "供应商没有返回模型，稍后可刷新目录重试。"
                }
              />
            ) : (
              <ul className="divide-y divide-line">
                {filtered.map((model) => {
                  const usage = usageText(model.monthly_usage);
                  const selectedVariant = variants[model.id] ?? "";
                  const healthKey = selectedVariant || "default";
                  const health = model.health?.[healthKey];
                  const testedVariants = Object.keys(model.health ?? {}).filter(
                    (key) => key !== "default" && model.health?.[key],
                  );
                  const checking = checkingId === model.id;
                  const checkError = checkErrors[model.id];
                  const disabled = model.subscription_enabled === false;
                  const testable = model.testable === true && !disabled;
                  const detailId = `subscription-model-detail-${model.id}`;
                  const openDetail = expanded[model.id] === true;
                  return (
                    <li key={model.id} className="py-3">
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="min-w-0">
                          <p className="text-sm font-semibold text-ink">{model.name}</p>
                          <code className="mt-0.5 block break-all font-mono text-[11px] text-ink-3">
                            {model.id}
                          </code>
                        </div>
                        <div className="flex shrink-0 flex-wrap gap-1.5">
                          {disabled ? (
                            <Badge tone="warning" dot={false}>
                              订阅未启用
                            </Badge>
                          ) : !testable ? (
                            <Badge tone="neutral" dot={false}>
                              不可测试
                            </Badge>
                          ) : null}
                          {model.context ? (
                            <Badge tone="neutral" dot={false}>
                              上下文 {formatNumber(model.context)}
                            </Badge>
                          ) : null}
                          {model.output ? (
                            <Badge tone="neutral" dot={false}>
                              输出 {formatNumber(model.output)}
                            </Badge>
                          ) : null}
                        </div>
                      </div>
                      {model.description ? (
                        <p className="mt-1 text-xs leading-5 text-ink-2">
                          {model.description}
                        </p>
                      ) : null}
                      <div className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-xs text-ink-3">
                        {model.variants.length ? (
                          <span>思考档位：{model.variants.join(" / ")}</span>
                        ) : null}
                        {usage ? <span>{usage}</span> : null}
                        {model.supported_endpoints.length ? (
                          <span>端点：{model.supported_endpoints.join(" / ")}</span>
                        ) : null}
                      </div>

                      <div className="mt-2 flex flex-wrap items-center gap-2">
                        {health ? (
                          <span className="inline-flex flex-wrap items-center gap-2 text-xs text-ink-3">
                            <Badge
                              tone={health.status === "ok" ? "success" : "danger"}
                              dot={false}
                            >
                              {health.status === "ok" ? "可用" : "失败"}
                            </Badge>
                            <span>{formatTime(health.checked_at)}</span>
                            <span>{formatNumber(health.latency_ms)} ms</span>
                            {health.status === "failed" && health.code ? (
                              <span>{probeCodeLabel(health.code)}</span>
                            ) : null}
                          </span>
                        ) : (
                          <span className="text-xs text-ink-3">尚未测试</span>
                        )}
                        {selectedVariant === "" && testedVariants.length ? (
                          <span className="text-xs text-ink-3">
                            已测试档位：{testedVariants.join(" / ")}
                          </span>
                        ) : null}
                        {disabled ? (
                          <span className="text-xs text-ink-3">
                            在当前订阅中未启用，测试不可用。
                          </span>
                        ) : !testable && model.test_reason ? (
                          <span className="text-xs text-ink-3">
                            {model.test_reason}
                          </span>
                        ) : null}
                      </div>

                      {checkError ? (
                        <p className="mt-1 text-xs leading-5 text-danger" role="alert">
                          测试失败：{checkError}
                        </p>
                      ) : null}

                      {testable ? (
                        <div className="mt-2 flex flex-wrap items-center gap-2">
                          {model.variants.length ? (
                            <label className="flex items-center gap-2 text-xs text-ink-3">
                              <span>测试档位</span>
                              <Select
                                aria-label={`${model.name} 测试档位`}
                                className="h-8 w-32"
                                value={selectedVariant}
                                disabled={checking}
                                onChange={(event) =>
                                  setVariants((current) => ({
                                    ...current,
                                    [model.id]: event.target.value,
                                  }))
                                }
                              >
                                <option value="">供应商默认</option>
                                {model.variants.map((variant) => (
                                  <option key={variant} value={variant}>
                                    {variant}
                                  </option>
                                ))}
                              </Select>
                            </label>
                          ) : null}
                          <Button
                            size="sm"
                            variant="secondary"
                            disabled={checking}
                            onClick={() =>
                              checkMutation.mutate({
                                modelId: model.id,
                                variant: selectedVariant,
                              })
                            }
                          >
                            {checking ? "测试中…" : health ? "重测" : "测试可用性"}
                          </Button>
                          {health ? (
                            <Button
                              size="sm"
                              variant="ghost"
                              aria-expanded={openDetail}
                              aria-controls={detailId}
                              onClick={() =>
                                setExpanded((current) => ({
                                  ...current,
                                  [model.id]: !openDetail,
                                }))
                              }
                            >
                              {openDetail ? (
                                <ChevronUp size={13} aria-hidden="true" />
                              ) : (
                                <ChevronDown size={13} aria-hidden="true" />
                              )}
                              {openDetail ? "收起详情" : "详情"}
                            </Button>
                          ) : null}
                        </div>
                      ) : null}

                      {health && openDetail ? (
                        <div id={detailId} className="mt-2">
                          <ModelHealthDetails result={health} />
                        </div>
                      ) : null}
                    </li>
                  );
                })}
              </ul>
            )}
          </div>

          <footer className="border-t border-line px-4 py-3 text-xs leading-5 text-ink-3 sm:px-6">
            目录是供应商信息，可能随套餐或时间变化；未启用模型默认隐藏。只有点击“测试可用性”或“重测”才会发送一次最小请求，不会自动测试或巡检，测试可能消耗少量额度或
            credits；只读 key 可以查看目录，但不能执行测试。
          </footer>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
