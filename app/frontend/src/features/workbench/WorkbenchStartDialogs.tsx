import * as Dialog from "@radix-ui/react-dialog";
import { useQuery } from "@tanstack/react-query";
import { AlertTriangle, Play, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router-dom";
import {
  getWorkbenchStartPreview,
  startProxyInstance,
  startWorkbenchTask,
  type WorkbenchStartBrowser,
  type WorkbenchStartPreview,
  type WorkbenchStartResponse,
} from "../../lib/api";
import { formatDuration, formatNumber } from "../../lib/format";
import { cn } from "../../lib/cn";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { Checkbox } from "../../components/ui/Input";
import { ErrorNotice } from "../../components/ui/ErrorNotice";

type AckMap = Record<string, boolean>;

function limitLabel(value: number | null, unit: "url" | "product" | "second") {
  if (value === null) return "不限";
  if (unit === "second") return formatDuration(value);
  return `${formatNumber(value)} ${unit === "url" ? "URL" : "件"}`;
}

function sourceLabel(source: string | undefined) {
  if (source === "task") return "任务设置";
  if (source === "sample") return "样本固定";
  if (source === "default") return "模式默认";
  return "";
}

function runRuleLabel(preview: WorkbenchStartPreview) {
  return preview.rule.task_version
    ? `${preview.definition.rule_id}@${preview.rule.task_version}`
    : "待接入";
}

function currentRuleVersion(preview: WorkbenchStartPreview) {
  const value = preview.rule.current_version ?? preview.rule.active_version;
  return value ? `${preview.definition.rule_id}@${value}` : "未绑定";
}

function kindTitle(preview: WorkbenchStartPreview) {
  if (preview.kind === "onboarding") return "接入并生成规则？";
  if (preview.kind === "sample") return "跑 1 件样本？";
  return "开始采集？";
}

function kindConfirm(preview: WorkbenchStartPreview) {
  if (preview.kind === "onboarding") return "启动接入";
  if (preview.kind === "sample") return "启动样本";
  return "开始采集";
}

function browserLabel(browser: WorkbenchStartBrowser) {
  if (!browser.required) return "不需要（静态获取）";
  return browser.headless ? "无头" : "有头（需要本机桌面；操作员可选协助）";
}

function warningLabel(code: string) {
  if (code === "HISTORICAL_RULE")
    return "我确认使用历史规则启动，结果会标记 STALE_RULE，且不替换任务当前数据。";
  if (code === "STALE_RULE")
    return "我确认使用任务绑定的旧规则启动，结果会标记 STALE_RULE。";
  if (code === "FORMAL_UNLIMITED") return "我确认在正式模式下使用未设置的上限启动。";
  return "我已了解这条启动提示。";
}

interface WorkbenchStartDialogProps {
  open: boolean;
  nodeId: string | null;
  sampleUrl?: string;
  ruleVersion?: string | null;
  requestId?: string;
  title?: string;
  confirmLabel?: string;
  readOnly?: boolean;
  onOpenChange: (open: boolean) => void;
  onStarted: (
    response: WorkbenchStartResponse,
    preview: WorkbenchStartPreview,
  ) => void | Promise<void>;
}

export function WorkbenchStartDialog({
  open,
  nodeId,
  sampleUrl,
  ruleVersion = null,
  requestId,
  title,
  confirmLabel,
  readOnly = false,
  onOpenChange,
  onStarted,
}: WorkbenchStartDialogProps) {
  const [acks, setAcks] = useState<AckMap>({});
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [proxyBusy, setProxyBusy] = useState(false);
  const [proxyError, setProxyError] = useState("");
  const initializedFor = useRef<string | null>(null);

  const previewQuery = useQuery<WorkbenchStartPreview>({
    queryKey: [
      "workbench-start-preview",
      nodeId ?? "",
      sampleUrl ?? "",
      ruleVersion ?? "",
    ],
    queryFn: ({ signal }) => {
      if (!nodeId) throw new Error("start target is missing");
      return getWorkbenchStartPreview(
        nodeId,
        {
          sample_url: sampleUrl || undefined,
          rule_version: ruleVersion || undefined,
        },
        signal,
      );
    },
    enabled: open && Boolean(nodeId),
    retry: false,
  });
  const preview = previewQuery.data ?? null;
  const requiredWarnings = useMemo(
    () => (preview?.warnings ?? []).filter((warning) => warning.requires_ack),
    [preview],
  );
  const historical = Boolean(preview?.rule.historical);

  useEffect(() => {
    const key = `${nodeId ?? ""}:${sampleUrl ?? ""}:${ruleVersion ?? ""}:${open ? "open" : "closed"}`;
    if (initializedFor.current === key) return;
    initializedFor.current = key;
    setAcks({});
    setError("");
    setProxyError("");
  }, [nodeId, sampleUrl, ruleVersion, open]);

  const allAcknowledged = requiredWarnings.every((warning) => acks[warning.code]);
  const canConfirm =
    !readOnly &&
    !busy &&
    Boolean(preview?.can_start) &&
    (!preview?.requires_confirmation || allAcknowledged);

  async function startMatchedProxy() {
    const instance = preview?.proxy?.instance;
    if (!instance?.startable || readOnly || proxyBusy) return;
    setProxyBusy(true);
    setProxyError("");
    try {
      await startProxyInstance(instance.id);
      await previewQuery.refetch();
    } catch (exc) {
      setProxyError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setProxyBusy(false);
    }
  }

  async function submit() {
    if (!nodeId || !preview || !canConfirm) return;
    setBusy(true);
    setError("");
    try {
      const response = await startWorkbenchTask(nodeId, {
        request_id: requestId,
        sample_url: sampleUrl || undefined,
        rule_version: historical ? (preview.rule.task_version ?? undefined) : undefined,
        acknowledge_stale: Boolean(acks.STALE_RULE),
        acknowledge_historical: Boolean(acks.HISTORICAL_RULE),
        acknowledge_unlimited: Boolean(acks.FORMAL_UNLIMITED),
      });
      await onStarted(response, preview);
      onOpenChange(false);
    } catch (exc) {
      setError(exc instanceof Error ? exc.message : String(exc));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog.Root open={open} onOpenChange={(next) => !busy && onOpenChange(next)}>
      <Dialog.Portal>
        <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-50 bg-ink/35" />
        <Dialog.Content
          className="animate-dialog-in fixed left-1/2 top-1/2 z-50 max-h-[92vh] w-[min(560px,calc(100vw-24px))] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-overlay border border-line bg-surface shadow-overlay focus:outline-none"
          tabIndex={-1}
          onOpenAutoFocus={(event) => {
            event.preventDefault();
            document.getElementById("workbench-start-cancel")?.focus();
          }}
        >
          <header className="flex items-start justify-between gap-4 border-b border-line px-4 py-4 sm:px-6">
            <div className="flex items-start gap-3">
              <span
                className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-accent-soft text-accent"
                aria-hidden="true"
              >
                <Play size={16} />
              </span>
              <div>
                <Dialog.Title className="text-[20px] leading-7 font-semibold tracking-[-0.01em] text-ink">
                  {title ?? (preview ? kindTitle(preview) : "启动前确认")}
                </Dialog.Title>
                <Dialog.Description className="mt-1 text-sm leading-6 text-ink-2">
                  {historical
                    ? "本次运行使用历史规则，不会修改任务当前规则；核对规则、市场规模和限额后再启动。"
                    : "启动前核对当前规则、市场、模式、限额和预计范围；不会修改历史运行。"}
                </Dialog.Description>
              </div>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control text-ink-3 hover:bg-surface-muted hover:text-ink"
                aria-label="关闭启动确认"
                disabled={busy}
              >
                <X size={17} aria-hidden="true" />
              </button>
            </Dialog.Close>
          </header>

          <div className="space-y-4 px-4 py-5 sm:px-6">
            {previewQuery.isPending ? (
              <p className="text-sm text-ink-3" role="status">
                正在读取启动预览…
              </p>
            ) : null}
            {previewQuery.isError ? (
              <ErrorNotice
                title="读取启动预览失败"
                message={
                  previewQuery.error instanceof Error
                    ? previewQuery.error.message
                    : "无法读取启动预览。"
                }
                compact
                onRetry={() => void previewQuery.refetch()}
              />
            ) : null}

            {preview ? (
              <>
                <dl className="grid gap-x-4 gap-y-3 rounded-panel border border-line bg-surface-muted px-3 py-3 text-xs sm:grid-cols-2">
                  <div>
                    <dt className="text-ink-3">任务</dt>
                    <dd className="mt-0.5 font-medium text-ink">{preview.name}</dd>
                  </div>
                  <div>
                    <dt className="text-ink-3">
                      {historical ? "本次运行规则" : "当前规则"}
                    </dt>
                    <dd className="mt-0.5 break-all font-mono text-ink">
                      {runRuleLabel(preview)}
                    </dd>
                  </div>
                  {historical ? (
                    <div>
                      <dt className="text-ink-3">任务当前规则</dt>
                      <dd className="mt-0.5 break-all font-mono text-ink-2">
                        {currentRuleVersion(preview)}
                      </dd>
                    </div>
                  ) : null}
                  <div>
                    <dt className="text-ink-3">国家 / 市场 / 语言</dt>
                    <dd className="mt-0.5 text-ink">
                      {[preview.definition?.country, preview.market, preview.language]
                        .filter(Boolean)
                        .join(" / ") || "按站点判断"}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-ink-3">模式</dt>
                    <dd className="mt-0.5 text-ink">
                      {preview.collection_mode === "formal" ? "正式采集" : "试采"}
                      {preview.kind === "sample" ? " · 样本" : ""}
                    </dd>
                  </div>
                  <div>
                    <dt className="text-ink-3">类型</dt>
                    <dd className="mt-0.5 text-ink">
                      {preview.task_type === "manual"
                        ? "通用采集"
                        : preview.task_type === "discovery"
                          ? "发现"
                          : "商品"}
                    </dd>
                  </div>
                  {preview.rule.manual && preview.rule.columns?.length ? (
                    <div className="sm:col-span-2">
                      <dt className="text-ink-3">锁定输出列</dt>
                      <dd className="mt-0.5 break-words text-ink">
                        {preview.rule.columns.join("、")}
                      </dd>
                    </div>
                  ) : null}
                </dl>

                <div className="rounded-panel border border-line px-3 py-3">
                  <p className="text-xs font-medium text-ink">限额与预计范围</p>
                  {preview.kind === "onboarding" ? (
                    <p className="mt-1 text-xs leading-5 text-ink-2">
                      将创建接入构建，最多验证 {preview.onboarding?.max_products ?? 6}{" "}
                      件样本； 不自动开始正式采集。
                    </p>
                  ) : (
                    <ul className="mt-1 space-y-1 text-xs leading-5 text-ink-2">
                      <li>
                        商品：{limitLabel(preview.limits.max_products, "product")}
                        <span className="text-ink-3">
                          （{sourceLabel(preview.limits_source.max_products)}）
                        </span>
                      </li>
                      <li>
                        URL：{limitLabel(preview.limits.max_urls, "url")}
                        <span className="text-ink-3">
                          （{sourceLabel(preview.limits_source.max_urls)}）
                        </span>
                      </li>
                      <li>
                        时长：{limitLabel(preview.limits.max_seconds, "second")}
                        <span className="text-ink-3">
                          （{sourceLabel(preview.limits_source.max_seconds)}）
                        </span>
                      </li>
                      <li className="break-all text-ink-3">
                        入口：{preview.scope.target_entry || preview.scope.entry_url}
                      </li>
                    </ul>
                  )}
                </div>

                {preview.kind === "onboarding" ? (
                  <div className="rounded-panel border border-line px-3 py-3 text-xs leading-5">
                    <p className="font-medium text-ink">有头浏览器</p>
                    <p className="mt-1 text-ink-2">
                      {preview.browser_assist
                        ? "任务允许有头浏览器：接入构建可使用可见窗口，操作员可在场协助。"
                        : "任务禁止有头浏览器：接入构建只能使用无头浏览器。"}
                    </p>
                  </div>
                ) : null}

                {preview.browser ? (
                  <div className="rounded-panel border border-line px-3 py-3 text-xs leading-5">
                    <p className="font-medium text-ink">浏览器</p>
                    <p className="mt-1 text-ink-2">{browserLabel(preview.browser)}</p>
                  </div>
                ) : null}

                {preview.proxy ? (
                  <div className="rounded-panel border border-line px-3 py-3 text-xs leading-5">
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <p className="font-medium text-ink">代理</p>
                      <Badge tone={preview.proxy.ok ? "success" : "danger"} dot>
                        {preview.proxy.ok ? "可连接" : "不可达"}
                      </Badge>
                    </div>
                    <p className="mt-1 break-all font-mono text-ink-2">
                      {preview.proxy.url || "未配置"}
                    </p>
                    {!preview.proxy.ok ? (
                      <p className="mt-1 text-danger">
                        {preview.proxy.error || "无法连接"}
                        {preview.proxy.instance
                          ? ` · 匹配实例 ${preview.proxy.instance.label}`
                          : ""}
                      </p>
                    ) : null}
                    {!preview.proxy.ok && preview.proxy.instance?.startable ? (
                      <div className="mt-2 flex flex-wrap items-center gap-2">
                        {!readOnly ? (
                          <Button
                            variant="secondary"
                            size="sm"
                            onClick={() => void startMatchedProxy()}
                            disabled={proxyBusy || busy}
                          >
                            <Play size={14} aria-hidden="true" />
                            {proxyBusy ? "启动中…" : "启动 mihomo"}
                          </Button>
                        ) : null}
                        <Link
                          to={`/proxies?instance=${encodeURIComponent(preview.proxy.instance.id)}`}
                          className="text-xs font-medium text-accent underline-offset-2 hover:underline"
                        >
                          打开代理监控
                        </Link>
                      </div>
                    ) : !preview.proxy.ok ? (
                      <p className="mt-2 text-ink-3">
                        请到{" "}
                        <Link
                          to="/proxies"
                          className="font-medium text-accent underline-offset-2 hover:underline"
                        >
                          代理监控
                        </Link>{" "}
                        检查或启动代理后重试。
                      </p>
                    ) : null}
                    {proxyError ? (
                      <p className="mt-2 text-danger">{proxyError}</p>
                    ) : null}
                  </div>
                ) : null}

                {preview.blockers.length > 0 ? (
                  <div className="rounded-panel border border-danger/30 bg-danger-soft px-3 py-3 text-xs leading-5 text-danger">
                    <p className="font-medium">当前不能启动：</p>
                    <ul className="mt-1 list-disc space-y-1 pl-4">
                      {preview.blockers.map((blocker) => (
                        <li key={blocker.code}>{blocker.message}</li>
                      ))}
                    </ul>
                  </div>
                ) : null}

                {preview.warnings.length > 0 ? (
                  <div className="space-y-2">
                    {preview.warnings.map((warning) => (
                      <div
                        key={warning.code}
                        className={cn(
                          "rounded-panel border px-3 py-3 text-xs leading-5",
                          warning.requires_ack
                            ? "border-warning/30 bg-warning-soft text-warning"
                            : "border-line bg-surface-muted text-ink-2",
                        )}
                      >
                        <div className="flex items-start gap-2">
                          <AlertTriangle
                            size={14}
                            className="mt-0.5 shrink-0"
                            aria-hidden="true"
                          />
                          <p>{warning.message}</p>
                        </div>
                        {warning.requires_ack ? (
                          <label className="mt-2 flex items-start gap-2 text-ink">
                            <Checkbox
                              className="mt-0.5"
                              checked={Boolean(acks[warning.code])}
                              onChange={(event) =>
                                setAcks((current) => ({
                                  ...current,
                                  [warning.code]: event.target.checked,
                                }))
                              }
                              disabled={busy}
                            />
                            <span>{warningLabel(warning.code)}</span>
                          </label>
                        ) : null}
                      </div>
                    ))}
                  </div>
                ) : null}

                {readOnly ? (
                  <p className="rounded-panel border border-line bg-surface-muted px-3 py-2 text-xs leading-5 text-ink-2">
                    当前是只读服务，不能启动采集。
                  </p>
                ) : null}
                {error ? (
                  <ErrorNotice title="启动失败" message={error} compact />
                ) : null}
              </>
            ) : null}
          </div>

          <footer className="flex flex-wrap items-center justify-end gap-2 border-t border-line px-4 py-4 sm:px-6">
            <Button
              id="workbench-start-cancel"
              variant="ghost"
              onClick={() => onOpenChange(false)}
              disabled={busy}
            >
              取消
            </Button>
            <Button
              variant="primary"
              onClick={() => void submit()}
              disabled={!canConfirm}
            >
              {busy
                ? "启动中…"
                : (confirmLabel ?? (preview ? kindConfirm(preview) : "开始采集"))}
            </Button>
          </footer>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

interface WorkbenchBulkStartDialogProps {
  open: boolean;
  previews: WorkbenchStartPreview[];
  busy?: boolean;
  error?: string;
  onOpenChange: (open: boolean) => void;
  onConfirm: (acks: {
    acknowledge_stale: boolean;
    acknowledge_unlimited: boolean;
  }) => void;
}

export function WorkbenchBulkStartDialog({
  open,
  previews,
  busy = false,
  error = "",
  onOpenChange,
  onConfirm,
}: WorkbenchBulkStartDialogProps) {
  const [ackStale, setAckStale] = useState(false);
  const [ackUnlimited, setAckUnlimited] = useState(false);
  const startable = previews.filter((preview) => preview.can_start);
  const proxyBlocked = previews.filter(
    (preview) =>
      !preview.can_start &&
      preview.blockers.some((blocker) => blocker.code === "PROXY_UNHEALTHY"),
  ).length;
  const needsStale = startable.some((preview) => preview.acknowledge.stale_rule);
  const needsUnlimited = startable.some(
    (preview) => preview.acknowledge.unlimited_limits,
  );
  const canConfirm =
    !busy &&
    startable.length > 0 &&
    (!needsStale || ackStale) &&
    (!needsUnlimited || ackUnlimited);

  function handleOpenChange(next: boolean) {
    if (!busy) {
      if (!next) {
        setAckStale(false);
        setAckUnlimited(false);
      }
      onOpenChange(next);
    }
  }

  return (
    <Dialog.Root open={open} onOpenChange={handleOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-50 bg-ink/35" />
        <Dialog.Content className="animate-dialog-in fixed left-1/2 top-1/2 z-50 max-h-[92vh] w-[min(620px,calc(100vw-24px))] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-overlay border border-line bg-surface shadow-overlay">
          <header className="flex items-start justify-between gap-4 border-b border-line px-4 py-4 sm:px-6">
            <div className="flex items-start gap-3">
              <span
                className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-accent-soft text-accent"
                aria-hidden="true"
              >
                <Play size={16} />
              </span>
              <div>
                <Dialog.Title className="text-[20px] leading-7 font-semibold tracking-[-0.01em] text-ink">
                  批量启动前确认
                </Dialog.Title>
                <Dialog.Description className="mt-1 text-sm leading-6 text-ink-2">
                  将启动 {startable.length} 个任务；下面列出需要确认的旧规则和无限额。
                </Dialog.Description>
              </div>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control text-ink-3 hover:bg-surface-muted hover:text-ink"
                aria-label="关闭批量启动确认"
                disabled={busy}
              >
                <X size={17} aria-hidden="true" />
              </button>
            </Dialog.Close>
          </header>

          <div className="space-y-3 px-4 py-5 sm:px-6">
            <ul
              className="max-h-64 overflow-y-auto rounded-panel border border-line"
              aria-label="待启动任务"
            >
              {startable.map((preview) => (
                <li
                  key={preview.node_id}
                  className="border-t border-line px-3 py-2 first:border-t-0"
                >
                  <div className="flex items-start justify-between gap-3">
                    <span
                      className="min-w-0 truncate text-xs font-medium text-ink"
                      title={preview.name}
                    >
                      {preview.name}
                    </span>
                    <span className="shrink-0 font-mono text-[11px] text-ink-3">
                      {preview.rule.task_version ?? "待接入"}
                    </span>
                  </div>
                  <div className="mt-1 flex flex-wrap gap-x-3 gap-y-1 text-[11px] text-ink-2">
                    {preview.kind === "onboarding" ? (
                      <span>接入构建</span>
                    ) : (
                      <>
                        <span>
                          商品 {limitLabel(preview.limits.max_products, "product")}
                        </span>
                        <span>
                          时长 {limitLabel(preview.limits.max_seconds, "second")}
                        </span>
                      </>
                    )}
                    {preview.acknowledge.stale_rule ? (
                      <span className="text-warning">旧规则</span>
                    ) : null}
                    {preview.acknowledge.unlimited_limits ? (
                      <span className="text-warning">无限额</span>
                    ) : null}
                  </div>
                </li>
              ))}
            </ul>

            {previews.length > startable.length ? (
              <p className="rounded-control bg-surface-muted px-3 py-2 text-xs leading-5 text-ink-2">
                {previews.length - startable.length} 个任务暂不可启动，已跳过。
                {proxyBlocked > 0
                  ? `其中 ${proxyBlocked} 个因代理入口不可达被阻断；请到代理监控页启动后重试。`
                  : ""}
              </p>
            ) : null}

            {needsStale ? (
              <label
                htmlFor="bulk-start-ack-stale"
                className="flex items-start gap-2 rounded-panel border border-warning/30 bg-warning-soft px-3 py-2 text-xs leading-5 text-warning"
              >
                <Checkbox
                  id="bulk-start-ack-stale"
                  className="mt-0.5"
                  checked={ackStale}
                  onChange={(event) => setAckStale(event.target.checked)}
                  disabled={busy}
                />
                <span>确认使用任务绑定的旧规则启动，结果会标记 STALE_RULE。</span>
              </label>
            ) : null}
            {needsUnlimited ? (
              <label
                htmlFor="bulk-start-ack-unlimited"
                className="flex items-start gap-2 rounded-panel border border-warning/30 bg-warning-soft px-3 py-2 text-xs leading-5 text-warning"
              >
                <Checkbox
                  id="bulk-start-ack-unlimited"
                  className="mt-0.5"
                  checked={ackUnlimited}
                  onChange={(event) => setAckUnlimited(event.target.checked)}
                  disabled={busy}
                />
                <span>确认在正式模式下使用未设置的上限启动。</span>
              </label>
            ) : null}

            {error ? (
              <ErrorNotice title="批量启动失败" message={error} compact />
            ) : null}
          </div>

          <footer className="flex flex-wrap items-center justify-end gap-2 border-t border-line px-4 py-4 sm:px-6">
            <Button variant="ghost" onClick={() => onOpenChange(false)} disabled={busy}>
              取消
            </Button>
            <Button
              variant="primary"
              onClick={() =>
                onConfirm({
                  acknowledge_stale: ackStale,
                  acknowledge_unlimited: ackUnlimited,
                })
              }
              disabled={!canConfirm}
            >
              {busy ? "启动中…" : `启动 ${startable.length} 个任务`}
            </Button>
          </footer>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
