import { useEffect, useMemo, useRef, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, RefreshCw, RotateCw } from "lucide-react";

import {
  getProxyInstance,
  getProxyInstances,
  getProxyOverview,
  getProxyWebshareNodes,
  getProxyWebshareUsage,
  getProxyWebshareConfig,
  getProxyWebshareSettings,
  checkProxyWebshareHealth,
  refreshProxyWebshare,
  refreshProxyWebshareProvider,
  applyProxyWebshareConfig,
  previewProxyWebshareConfig,
  rollbackProxyWebshareConfig,
  runProxyAction,
  startProxyInstance,
  testProxyWebshare,
  updateProxyManualInstances,
  updateProxyWebshareSettings,
  testProxyWebshareNode,
  testProxyWebshareNodes,
  type ProxyActionRequest,
  type ProxyManualInstanceInput,
  type ProxyOverview,
  type ProxyProvider,
  type ProxyWebshareConfigPreview,
  type ProxyWebshareNodeTest,
  type ProxyWebshareSettingsUpdate,
} from "../../lib/api";
import { useSystemInfo } from "../../lib/systemInfo";
import { formatRate } from "./proxyFormat";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { ConfirmActionDialog } from "../../components/ui/ConfirmActionDialog";
import { EmptyState } from "../../components/ui/EmptyState";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { InlineNotice } from "../../components/ui/InlineNotice";
import { LoadingState } from "../../components/ui/LoadingState";
import { MetricStrip } from "../../components/ui/MetricStrip";
import { PageHeader } from "../../components/ui/PageHeader";
import { Select } from "../../components/ui/Input";
import { SplitPane } from "../../components/ui/SplitPane";
import { Tabs } from "../../components/ui/Tabs";
import { Toast, useToast } from "../../components/ui/Toast";
import { ProxyInstanceDetail } from "./ProxyInstanceDetail";
import { ProxyPanelDialog } from "./ProxyPanelDialog";
import { NodeTestResultsDialog, type NodeTestRun } from "./NodeTestResultsDialog";
import { WebshareActivityDialog } from "./WebshareActivityDialog";
import { WebshareConfigPanel } from "./WebshareConfigPanel";
import {
  WebsharePanel,
  parseWebsharePage,
  parseWebsharePageSize,
} from "./WebsharePanel";
import { instanceStatusLabel, instanceStatusTone } from "./proxyFormat";

const PAGE_TABS = [
  { key: "instances", label: "mihomo 实例" },
  { key: "pools", label: "代理池" },
] as const;

type PageTab = (typeof PAGE_TABS)[number]["key"];

/**
 * Provider registry for the pools tab. New providers register here and use
 * the same page tab + `provider` URL parameter instead of adding another
 * top-level tab.
 */
const POOL_PROVIDERS = [{ id: "webshare", label: "Webshare" }] as const;

function errorText(error: unknown): string {
  return error instanceof Error ? error.message : String(error);
}

function actionLabel(action: ProxyActionRequest["action"]): string {
  return {
    select: "切换节点",
    delay: "测速",
    refresh_provider: "刷新订阅",
    close_connection: "关闭连接",
    close_all_connections: "关闭全部连接",
    set_mode: "切换模式",
    apply_config: "应用配置",
  }[action];
}

function startBlockedLabel(code: string | undefined): string {
  switch (code) {
    case "CONFIG_MISSING":
      return "缺少可读的配置文件；请在「代理池 → 手动补充实例」登记配置路径";
    case "HOME_MISSING":
      return "工作目录不存在；请在手动实例登记工作目录";
    case "BINARY_NOT_FOUND":
      return "未找到 mihomo 可执行文件；可设置 MIHOMO_BIN 或为手动实例登记二进制路径";
    case "ALREADY_ONLINE":
      return "实例已在线";
    default:
      return code ? `无法自动启动（${code}）` : "无法自动启动";
  }
}

export function ProxiesPage() {
  const [searchParams, setSearchParams] = useSearchParams();
  const queryClient = useQueryClient();
  const system = useSystemInfo();
  const readOnly = system.data?.runtime.read_only ?? false;
  const instanceParam = searchParams.get("instance") ?? "";
  const view = searchParams.get("view") ?? "overview";
  const poolGroup = searchParams.get("pool") ?? "all";
  const tab: PageTab = searchParams.get("tab") === "pools" ? "pools" : "instances";
  const providerParam = searchParams.get("provider") ?? "";
  const activeProvider =
    POOL_PROVIDERS.find((item) => item.id === providerParam) ?? POOL_PROVIDERS[0];
  const { toast, showToast, dismissToast } = useToast();
  const [actionError, setActionError] = useState("");
  const [pendingProvider, setPendingProvider] = useState<ProxyProvider | null>(null);
  const [closeAllOpen, setCloseAllOpen] = useState(false);
  const [testingNodeId, setTestingNodeId] = useState<string | null>(null);
  const [nodeTests, setNodeTests] = useState<Record<string, ProxyWebshareNodeTest>>({});
  const [nodeTestRun, setNodeTestRun] = useState<NodeTestRun | null>(null);
  const [nodeTestDialogOpen, setNodeTestDialogOpen] = useState(false);
  const nodeTestDialogOpenRef = useRef(false);
  const detailRef = useRef<HTMLElement | null>(null);

  useEffect(() => {
    nodeTestDialogOpenRef.current = nodeTestDialogOpen;
  }, [nodeTestDialogOpen]);
  const [configPreview, setConfigPreview] = useState<ProxyWebshareConfigPreview | null>(
    null,
  );
  const [configError, setConfigError] = useState("");
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [activityOpen, setActivityOpen] = useState(false);
  const [webshareConfigOpen, setWebshareConfigOpen] = useState(false);
  const nodePage = parseWebsharePage(searchParams.get("node_page"));
  const nodePageSize = parseWebsharePageSize(searchParams.get("node_size"));

  const overview = useQuery({
    queryKey: ["proxies", "overview"],
    queryFn: ({ signal }) => getProxyOverview(signal),
    enabled: tab === "instances",
    refetchInterval: 5_000,
    refetchIntervalInBackground: false,
  });
  const instances = useMemo(
    () => overview.data?.instances ?? [],
    [overview.data?.instances],
  );
  const onlineInstances = useMemo(
    () => instances.filter((item) => item.status === "online"),
    [instances],
  );
  const offlineInstances = useMemo(
    () => instances.filter((item) => item.status !== "online"),
    [instances],
  );
  const activeId = useMemo(() => {
    // Start the detail request from the URL immediately; the overview below
    // only validates/normalizes the selection once discovery finishes. This
    // lets the instance snapshot load in parallel with discovery instead of
    // waiting for the full overview round-trip.  Offline discoveries stay out
    // of the switcher, so a stale URL falls through to the first online one.
    if (instanceParam) {
      const known = instances.find((item) => item.id === instanceParam);
      if (known?.status === "online") return instanceParam;
      if (!known && instances.length === 0) return instanceParam;
    }
    return onlineInstances[0]?.id ?? "";
  }, [instanceParam, instances, onlineInstances]);

  useEffect(() => {
    if (tab !== "instances" || !activeId || activeId === instanceParam) return;
    const next = new URLSearchParams(searchParams);
    next.set("instance", activeId);
    setSearchParams(next, { replace: true });
  }, [activeId, instanceParam, searchParams, setSearchParams, tab]);

  const snapshot = useQuery({
    queryKey: ["proxies", "instance", activeId],
    queryFn: ({ signal }) => getProxyInstance(activeId, signal),
    enabled: tab === "instances" && Boolean(activeId),
    refetchInterval: 5_000,
    refetchIntervalInBackground: false,
  });
  const refreshWebshareMutation = useMutation({
    mutationFn: refreshProxyWebshare,
    onSuccess: (data) => {
      queryClient.setQueryData(["proxies", "webshare"], data);
      queryClient.invalidateQueries({ queryKey: ["proxies", "webshare", "config"] });
      if (data.error) showToast("error", data.error.message);
      else showToast("success", "Webshare 池已刷新");
    },
    onError: (error) => showToast("error", errorText(error)),
  });
  const webshare = useQuery({
    queryKey: ["proxies", "webshare"],
    queryFn: ({ signal }) => getProxyWebshareNodes(signal),
    enabled: tab === "pools",
    staleTime: Infinity,
  });
  const webshareUsage = useQuery({
    queryKey: ["proxies", "webshare-usage"],
    queryFn: ({ signal }) => getProxyWebshareUsage(false, signal),
    enabled: tab === "pools",
    staleTime: 60_000,
    refetchInterval: (query) => (query.state.data?.mode === "api" ? 60_000 : false),
    refetchIntervalInBackground: false,
  });
  const refreshUsageMutation = useMutation({
    mutationFn: () => getProxyWebshareUsage(true),
    onSuccess: (data) => queryClient.setQueryData(["proxies", "webshare-usage"], data),
    onError: (error) => showToast("error", errorText(error)),
  });
  const settings = useQuery({
    queryKey: ["proxies", "settings"],
    queryFn: ({ signal }) => getProxyWebshareSettings(signal),
    enabled: tab === "pools" && settingsOpen,
    staleTime: 60_000,
  });
  const webshareConfig = useQuery({
    queryKey: ["proxies", "webshare", "config"],
    queryFn: ({ signal }) => getProxyWebshareConfig(signal),
    enabled: tab === "pools" && webshareConfigOpen,
    staleTime: 60_000,
    refetchInterval: 60_000,
    refetchIntervalInBackground: false,
  });

  const discoverMutation = useMutation({
    mutationFn: () => getProxyInstances(true),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["proxies", "overview"] });
      showToast("success", "已重新发现本机实例");
    },
    onError: (error) => showToast("error", errorText(error)),
  });

  const actionMutation = useMutation({
    mutationFn: (input: { id: string; payload: ProxyActionRequest }) =>
      runProxyAction(input.id, input.payload),
    onSuccess: (_data, variables) => {
      setActionError("");
      showToast("success", `${actionLabel(variables.payload.action)}已提交`);
      queryClient.invalidateQueries({
        queryKey: ["proxies", "instance", variables.id],
      });
      queryClient.invalidateQueries({ queryKey: ["proxies", "overview"] });
    },
    onError: (error) => {
      const message = errorText(error);
      setActionError(message);
      showToast("error", message);
    },
  });

  const startInstanceMutation = useMutation({
    mutationFn: (instanceId: string) => startProxyInstance(instanceId),
    onSuccess: (data) => {
      setActionError("");
      showToast("success", `已启动 ${data.instance.label}，控制口已就绪`);
      queryClient.setQueryData<ProxyOverview>(["proxies", "overview"], (current) => {
        if (!current) return current;
        const wasOnline = current.instances.some(
          (item) => item.id === data.instance.id && item.status === "online",
        );
        return {
          ...current,
          instances: current.instances.map((item) =>
            item.id === data.instance.id
              ? {
                  ...item,
                  ...data.instance,
                  download_rate: item.download_rate,
                  upload_rate: item.upload_rate,
                  active_connections: item.active_connections,
                }
              : item,
          ),
          totals: {
            ...current.totals,
            online: current.totals.online + (wasOnline ? 0 : 1),
          },
        };
      });
      const next = new URLSearchParams(searchParams);
      next.set("instance", data.instance.id);
      next.delete("view");
      setSearchParams(next, { replace: true });
      queryClient.invalidateQueries({ queryKey: ["proxies"] });
    },
    onError: (error) => {
      const message = errorText(error);
      setActionError(message);
      showToast("error", `启动失败：${message}`);
    },
  });

  const previewConfigMutation = useMutation({
    mutationFn: previewProxyWebshareConfig,
    onMutate: () => {
      setConfigError("");
      setConfigPreview(null);
    },
    onSuccess: (data) => {
      setConfigPreview(data);
      showToast("success", "已生成 mihomo 配置预览");
    },
    onError: (error) => {
      const message = errorText(error);
      setConfigError(message);
      showToast("error", message);
    },
  });

  const applyConfigMutation = useMutation({
    mutationFn: applyProxyWebshareConfig,
    onMutate: () => setConfigError(""),
    onSuccess: (data) => {
      setConfigPreview(null);
      queryClient.invalidateQueries({ queryKey: ["proxies", "webshare", "config"] });
      queryClient.invalidateQueries({ queryKey: ["proxies", "webshare"] });
      queryClient.invalidateQueries({ queryKey: ["proxies", "overview"] });
      showToast(
        "success",
        data.validation?.skipped
          ? "配置已应用并重载；本地 mihomo 校验已跳过"
          : "配置已应用并重载",
      );
    },
    onError: (error) => {
      const message = errorText(error);
      setConfigError(message);
      showToast("error", message);
    },
  });

  const rollbackConfigMutation = useMutation({
    mutationFn: rollbackProxyWebshareConfig,
    onMutate: () => setConfigError(""),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["proxies", "webshare", "config"] });
      queryClient.invalidateQueries({ queryKey: ["proxies", "overview"] });
      showToast("success", "已回滚上一份 mihomo 配置");
    },
    onError: (error) => {
      const message = errorText(error);
      setConfigError(message);
      showToast("error", message);
    },
  });

  const refreshProviderMutation = useMutation({
    mutationFn: refreshProxyWebshareProvider,
    onMutate: () => setConfigError(""),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ["proxies", "webshare", "config"] });
      showToast("success", `provider 已刷新 · ${data.provider_nodes ?? 0} 节点`);
    },
    onError: (error) => {
      const message = errorText(error);
      setConfigError(message);
      showToast("error", message);
    },
  });

  const saveSettingsMutation = useMutation({
    mutationFn: updateProxyWebshareSettings,
    onSuccess: (data) => {
      queryClient.setQueryData(["proxies", "settings"], data);
      queryClient.invalidateQueries({ queryKey: ["proxies", "webshare"] });
      refreshUsageMutation.reset();
      queryClient.resetQueries({ queryKey: ["proxies", "webshare-usage"] });
      showToast("success", "Webshare 设置已保存");
    },
    onError: (error) => showToast("error", errorText(error)),
  });

  const testMutation = useMutation({
    mutationFn: testProxyWebshare,
    onSuccess: (data) => {
      const plan = (data.test?.plan ?? {}) as { status?: string };
      showToast(
        "success",
        `Webshare 连接正常${plan.status ? ` · 套餐 ${plan.status}` : ""}`,
      );
    },
    onError: (error) => showToast("error", errorText(error)),
  });

  const nodeTestMutation = useMutation({
    mutationFn: testProxyWebshareNode,
    onMutate: (proxyId: string) => {
      setTestingNodeId(proxyId);
      setNodeTestRun({
        mode: "single",
        proxyIds: [proxyId],
        status: "running",
        results: [],
        summary: null,
        error: "",
        startedAt: new Date().toISOString(),
      });
      setNodeTestDialogOpen(true);
    },
    onSuccess: (data) => {
      const test = data.test;
      setNodeTests((current) => ({ ...current, [test.proxy_id]: test }));
      setNodeTestRun((current) =>
        current?.mode === "single" && current.proxyIds[0] === test.proxy_id
          ? {
              ...current,
              status: "success",
              results: [test],
              summary: {
                requested: 1,
                ok: test.ok ? 1 : 0,
                failed: test.ok ? 0 : 1,
                duration_ms: test.latency_ms,
                tested_at: test.tested_at,
                concurrency: 1,
              },
            }
          : current,
      );
      if (!nodeTestDialogOpenRef.current) {
        showToast(
          test.ok ? "success" : "error",
          test.ok
            ? `节点可用 · ${test.latency_ms} ms`
            : `节点不可用${test.exit_ip ? ` · ${test.exit_ip}` : ""}`,
        );
      }
    },
    onError: (error, proxyId) => {
      const message = errorText(error);
      setNodeTestRun((current) =>
        current?.mode === "single" && current.proxyIds[0] === proxyId
          ? { ...current, status: "error", error: message }
          : current,
      );
      if (!nodeTestDialogOpenRef.current) showToast("error", message);
    },
    onSettled: () => setTestingNodeId(null),
  });

  const nodeBatchTestMutation = useMutation({
    mutationFn: (input: { proxyIds: string[]; mode: "selected" | "page" }) =>
      testProxyWebshareNodes(input.proxyIds),
    onMutate: (input) => {
      setNodeTestRun({
        mode: "batch",
        proxyIds: input.proxyIds,
        status: "running",
        results: [],
        summary: null,
        error: "",
        startedAt: new Date().toISOString(),
      });
      setNodeTestDialogOpen(true);
    },
    onSuccess: (data) => {
      setNodeTests((current) => {
        const next = { ...current };
        for (const result of data.results) next[result.proxy_id] = result;
        return next;
      });
      setNodeTestRun((current) =>
        current?.mode === "batch"
          ? {
              ...current,
              status: "success",
              results: data.results,
              summary: data.summary,
            }
          : current,
      );
      if (!nodeTestDialogOpenRef.current) {
        showToast(
          data.summary.failed > 0 ? "info" : "success",
          `批量测试完成：${data.summary.ok} 可用 / ${data.summary.failed} 失败 · ${data.summary.duration_ms} ms`,
        );
      }
    },
    onError: (error) => {
      const message = errorText(error);
      setNodeTestRun((current) =>
        current?.mode === "batch"
          ? { ...current, status: "error", error: message }
          : current,
      );
      if (!nodeTestDialogOpenRef.current) showToast("error", message);
    },
  });

  const healthCheckMutation = useMutation({
    mutationFn: checkProxyWebshareHealth,
    onSuccess: (data) => {
      showToast(
        data.failed > 0 ? "info" : "success",
        `节点检查完成：${data.alive} 可用 / ${data.failed} 失败 · ${data.duration_ms} ms`,
      );
      queryClient.invalidateQueries({ queryKey: ["proxies", "webshare"] });
      queryClient.invalidateQueries({ queryKey: ["proxies", "webshare-usage"] });
    },
    onError: (error) => showToast("error", errorText(error)),
  });

  const manualMutation = useMutation({
    mutationFn: updateProxyManualInstances,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["proxies", "settings"] });
      queryClient.invalidateQueries({ queryKey: ["proxies", "overview"] });
      queryClient.invalidateQueries({ queryKey: ["proxies", "webshare", "config"] });
      showToast("success", "手动实例已更新");
    },
    onError: (error) => showToast("error", errorText(error)),
  });

  const configBusy =
    previewConfigMutation.isPending ||
    applyConfigMutation.isPending ||
    rollbackConfigMutation.isPending ||
    refreshProviderMutation.isPending;
  const webshareBusy =
    refreshWebshareMutation.isPending ||
    refreshUsageMutation.isPending ||
    saveSettingsMutation.isPending ||
    testMutation.isPending ||
    nodeBatchTestMutation.isPending ||
    healthCheckMutation.isPending ||
    manualMutation.isPending ||
    configBusy;

  function updateParams(updates: Record<string, string>) {
    const next = new URLSearchParams(searchParams);
    for (const [key, value] of Object.entries(updates)) {
      if (value) next.set(key, value);
      else next.delete(key);
    }
    setSearchParams(next, { replace: true });
  }

  function selectInstance(instanceId: string) {
    updateParams({ instance: instanceId });
    window.requestAnimationFrame(() => {
      detailRef.current?.scrollIntoView({ block: "start" });
    });
  }

  function closePanelDialog() {
    updateParams({ view: "" });
  }

  function selectPanelInstance(instanceId: string) {
    updateParams({ instance: instanceId });
  }

  function runAction(payload: ProxyActionRequest) {
    if (!activeId || readOnly) return;
    actionMutation.mutate({ id: activeId, payload });
  }

  function refresh() {
    if (tab === "instances") {
      overview.refetch();
      if (activeId) snapshot.refetch();
      return;
    }
    if (!refreshUsageMutation.isPending) refreshUsageMutation.mutate();
    webshare.refetch();
    if (settingsOpen) settings.refetch();
    if (webshareConfigOpen) webshareConfig.refetch();
  }

  function retryWebshare() {
    if (
      !readOnly &&
      webshare.data?.error &&
      refreshWebshareMutation.data?.error &&
      !webshare.error
    ) {
      refreshWebshareMutation.mutate();
    } else {
      webshare.refetch();
    }
  }

  function copy(text: string, label: string) {
    navigator.clipboard
      .writeText(text)
      .then(() => showToast("success", `已复制${label}`))
      .catch(() => showToast("error", "复制失败，请手动选择"));
  }

  const totals = overview.data?.totals;
  const overviewPending = overview.isPending && !overview.data;
  const websharePending = webshare.isPending && !webshare.data;
  const usage = webshareUsage.data;
  const usageError = usage?.bandwidth
    ? null
    : (refreshUsageMutation.error ?? webshareUsage.error);
  const usageLoading = webshareUsage.isFetching || refreshUsageMutation.isPending;
  const activeInstanceLabel =
    instances.find((item) => item.id === activeId)?.label ?? "实例";
  const panelDialogOpen = tab === "instances" && view === "panel" && Boolean(activeId);

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="运行监控"
        title="代理监控"
        description="查看本机 mihomo 实例和 Webshare 出口池；实例页负责高频控制，请求日志实时跟随内核日志，metacubexd 在面板弹窗中打开，代理池页聚焦账号流量、节点名单与配置。"
        actions={
          <>
            <Button variant="secondary" onClick={refresh}>
              <RefreshCw size={16} aria-hidden="true" />
              刷新
            </Button>
            {tab === "instances" ? (
              <Button
                variant="secondary"
                disabled={discoverMutation.isPending}
                onClick={() => discoverMutation.mutate()}
              >
                <RotateCw size={16} aria-hidden="true" />
                重新发现
              </Button>
            ) : null}
          </>
        }
      />

      {readOnly ? (
        <InlineNotice tone="info" title="只读预览">
          当前服务以只读模式运行，代理控制、Webshare 设置和手动实例编辑不可用。
        </InlineNotice>
      ) : null}

      {tab === "instances" && actionError ? (
        <InlineNotice tone="danger" title="代理操作失败">
          {actionError}
        </InlineNotice>
      ) : null}

      <Tabs
        items={PAGE_TABS}
        value={tab}
        onChange={(next) => updateParams({ tab: next === "instances" ? "" : next })}
        ariaLabel="代理页面视图"
      />

      {tab === "instances" ? (
        <div role="tabpanel" aria-label="mihomo 实例" className="space-y-6">
          {overview.error ? (
            <ErrorNotice
              title="无法读取代理概览"
              message={errorText(overview.error)}
              onRetry={() => overview.refetch()}
            />
          ) : null}

          <MetricStrip
            label="代理概览"
            items={[
              {
                label: "实例",
                value: overviewPending
                  ? "—"
                  : `${totals?.online ?? 0} / ${totals?.instances ?? instances.length}`,
                hint: overviewPending ? "正在发现" : "在线 / 已发现",
              },
              {
                label: "活动连接",
                value: overviewPending ? "—" : (totals?.active_connections ?? 0),
                hint: "所有实例合计",
              },
              {
                label: "下载",
                value: formatRate(totals?.download_rate),
                hint: "最近采样窗口",
              },
              {
                label: "上传",
                value: formatRate(totals?.upload_rate),
                hint: "最近采样窗口",
              },
            ]}
          />

          <SplitPane
            storageKey="proxy-instances"
            asideLabel="调整实例列表宽度"
            aside={
              <aside className="space-y-3 xl:sticky xl:top-[5.5rem] xl:max-h-[calc(100dvh-7.5rem)] xl:overflow-y-auto xl:pr-1">
                <div className="flex items-center justify-between gap-2">
                  <h2 className="text-sm font-semibold text-ink">在线实例</h2>
                  <span className="text-xs text-ink-3">
                    {overviewPending ? "正在发现" : `${onlineInstances.length} 个`}
                  </span>
                </div>
                {overviewPending ? (
                  <div className="space-y-2">
                    <LoadingState
                      label="正在发现本机实例"
                      description="扫描进程、配置目录和手动 controller"
                    />
                    <div className="h-16 animate-pulse rounded-panel border border-line bg-surface-muted" />
                  </div>
                ) : instances.length === 0 ? (
                  <EmptyState
                    title="还没有发现实例"
                    description="确认 mihomo 正在运行，或到「代理池 → Webshare」的手动实例里补充 controller。"
                  />
                ) : onlineInstances.length === 0 ? (
                  <EmptyState
                    title="没有在线实例"
                    description="可在下方启动离线实例，或到「代理池 → Webshare」补充手动实例。"
                  />
                ) : (
                  <>
                    <div className="xl:hidden">
                      <Select
                        aria-label="选择代理实例"
                        value={activeId}
                        onChange={(event) => selectInstance(event.target.value)}
                      >
                        {onlineInstances.map((item) => (
                          <option key={item.id} value={item.id}>
                            {item.label} · {instanceStatusLabel(item.status)}
                          </option>
                        ))}
                      </Select>
                    </div>
                    <div className="hidden space-y-2 xl:block">
                      {onlineInstances.map((item) => (
                        <button
                          key={item.id}
                          type="button"
                          onClick={() => selectInstance(item.id)}
                          className={
                            item.id === activeId
                              ? "w-full rounded-panel border border-accent bg-accent-soft px-3 py-3 text-left"
                              : "w-full rounded-panel border border-line bg-surface px-3 py-3 text-left hover:border-line-strong hover:bg-surface-muted"
                          }
                        >
                          <span className="flex flex-col items-start gap-1 2xl:flex-row 2xl:items-center 2xl:justify-between 2xl:gap-2">
                            <span className="min-w-0 text-sm font-semibold text-ink xl:break-words 2xl:truncate">
                              {item.label}
                            </span>
                            <Badge
                              className="shrink-0"
                              tone={instanceStatusTone(item.status)}
                              dot
                            >
                              {instanceStatusLabel(item.status)}
                            </Badge>
                          </span>
                          <span className="mt-1 hidden truncate font-mono text-[11px] text-ink-3 2xl:block">
                            {item.controller} · mixed {item.mixed_port ?? "—"}
                          </span>
                          <span className="mt-1 hidden text-[11px] text-ink-3 2xl:block">
                            {item.listener_count} 个入口 · {item.source}
                          </span>
                        </button>
                      ))}
                    </div>
                  </>
                )}
                {!overviewPending && offlineInstances.length > 0 ? (
                  <div className="space-y-2 border-t border-line pt-4">
                    <div className="flex items-center justify-between gap-2">
                      <h2 className="text-sm font-semibold text-ink">离线实例</h2>
                      <span className="text-xs text-ink-3">
                        {offlineInstances.length} 个
                      </span>
                    </div>
                    <p className="text-[11px] leading-5 text-ink-3">
                      启动后等待控制口就绪，即可在在线实例中切换。
                    </p>
                    <div className="space-y-2">
                      {offlineInstances.map((item) => {
                        const startable = item.startable === true;
                        const starting =
                          startInstanceMutation.isPending &&
                          startInstanceMutation.variables === item.id;
                        const reason = startBlockedLabel(item.start_blocked_reason);
                        return (
                          <div
                            key={item.id}
                            className="rounded-panel border border-line bg-surface px-3 py-3"
                          >
                            <div className="flex items-start justify-between gap-2">
                              <div className="min-w-0 space-y-1">
                                <p className="break-words text-sm font-semibold text-ink">
                                  {item.label}
                                </p>
                                <p className="break-all font-mono text-[11px] text-ink-3">
                                  {item.controller}
                                  {item.mixed_port != null
                                    ? ` · mixed ${item.mixed_port}`
                                    : ""}
                                </p>
                                {item.config_path ? (
                                  <p
                                    className="break-all font-mono text-[11px] text-ink-3"
                                    title={item.config_path}
                                  >
                                    {item.config_path}
                                  </p>
                                ) : null}
                                {!startable ? (
                                  <p className="text-[11px] leading-5 text-ink-3">
                                    {reason}
                                  </p>
                                ) : null}
                              </div>
                              {!readOnly ? (
                                <Button
                                  variant="secondary"
                                  size="sm"
                                  aria-label={`启动 ${item.label}`}
                                  onClick={() => startInstanceMutation.mutate(item.id)}
                                  disabled={
                                    !startable || startInstanceMutation.isPending
                                  }
                                >
                                  {starting ? "启动中…" : "启动"}
                                </Button>
                              ) : null}
                            </div>
                          </div>
                        );
                      })}
                    </div>
                  </div>
                ) : null}
              </aside>
            }
          >
            <main ref={detailRef} className="min-w-0 scroll-mt-20">
              {overviewPending ? (
                <div className="space-y-3">
                  <LoadingState
                    label="正在读取代理概览"
                    description="实例发现后读取 controller、分组和流量"
                  />
                  <div className="h-64 animate-pulse rounded-panel border border-line bg-surface-muted" />
                </div>
              ) : !activeId ? (
                <EmptyState
                  title="选择一个实例"
                  description="发现实例后，左侧列表会显示 controller、mixed 端口和 listener 数量。"
                />
              ) : snapshot.isPending && !snapshot.data ? (
                <div className="space-y-3">
                  <LoadingState
                    label={`正在读取 ${activeInstanceLabel} 的实例详情`}
                    description="读取分组、listener、订阅和活动连接"
                  />
                  <div className="h-64 animate-pulse rounded-panel border border-line bg-surface-muted" />
                </div>
              ) : snapshot.error ? (
                <ErrorNotice
                  title="无法读取实例详情"
                  message={errorText(snapshot.error)}
                  onRetry={() => snapshot.refetch()}
                />
              ) : snapshot.data ? (
                <ProxyInstanceDetail
                  snapshot={snapshot.data}
                  view={view}
                  readOnly={readOnly}
                  busy={actionMutation.isPending}
                  onViewChange={(next) => updateParams({ view: next })}
                  onAction={runAction}
                  onCopy={copy}
                  onSetMode={(mode) =>
                    runAction({
                      action: "set_mode",
                      mode,
                      confirmation: mode !== "rule",
                    })
                  }
                  onCloseAll={() => setCloseAllOpen(true)}
                  onRefreshProvider={(provider) => setPendingProvider(provider)}
                />
              ) : null}
            </main>
          </SplitPane>
        </div>
      ) : (
        <section className="space-y-4" role="tabpanel" aria-label="代理池">
          {POOL_PROVIDERS.length > 1 ? (
            <div className="flex justify-end">
              <label className="flex flex-col gap-1 text-xs text-ink-3">
                供应商
                <Select
                  aria-label="选择代理池供应商"
                  value={activeProvider.id}
                  onChange={(event) => updateParams({ provider: event.target.value })}
                >
                  {POOL_PROVIDERS.map((provider) => (
                    <option key={provider.id} value={provider.id}>
                      {provider.label}
                    </option>
                  ))}
                </Select>
              </label>
            </div>
          ) : null}
          {activeProvider.id === "webshare" ? (
            <>
              <WebsharePanel
                usage={usage}
                usageLoading={usageLoading}
                usageError={
                  usageError
                    ? errorText(usageError)
                    : usage?.error
                      ? usage.error.message
                      : ""
                }
                onRetryUsage={() => refreshUsageMutation.mutate()}
                view={webshare.data}
                settings={settings.data}
                settingsOpen={settingsOpen}
                onSettingsOpenChange={setSettingsOpen}
                onOpenSettings={() => {
                  setSettingsOpen(true);
                  document
                    .getElementById("webshare-settings")
                    ?.scrollIntoView({ behavior: "smooth", block: "start" });
                }}
                onOpenActivity={() => setActivityOpen(true)}
                canViewActivity={usage?.mode === "api"}
                onCheckHealth={() => healthCheckMutation.mutate()}
                checkingHealth={healthCheckMutation.isPending}
                settingsLoading={settings.isFetching}
                settingsError={settings.error ? errorText(settings.error) : ""}
                onRetrySettings={() => settings.refetch()}
                selectedGroup={poolGroup}
                page={nodePage}
                pageSize={nodePageSize}
                onPageChange={(page) =>
                  updateParams({ node_page: page <= 1 ? "" : String(page) })
                }
                onPageSizeChange={(size) =>
                  updateParams({
                    node_size: size === 20 ? "" : String(size),
                    node_page: "",
                  })
                }
                readOnly={readOnly}
                busy={webshareBusy}
                loading={websharePending}
                updating={webshare.isFetching && Boolean(webshare.data)}
                reloadingNodes={refreshWebshareMutation.isPending}
                loadError={webshare.error ? errorText(webshare.error) : ""}
                onRetry={retryWebshare}
                onGroupChange={(group) =>
                  updateParams({
                    pool: group === "all" ? "" : group,
                    node_page: "",
                  })
                }
                onRefresh={() => refreshWebshareMutation.mutate()}
                onSaveSettings={(payload: ProxyWebshareSettingsUpdate) =>
                  saveSettingsMutation.mutate(payload)
                }
                onTest={() => testMutation.mutate()}
                onUpdateManual={(items: ProxyManualInstanceInput[]) =>
                  manualMutation.mutate(items)
                }
                testingNodeId={testingNodeId}
                nodeTests={nodeTests}
                onTestNode={(proxyId) => nodeTestMutation.mutate(proxyId)}
                hasTestResults={nodeTestRun !== null}
                onOpenTestResults={() => setNodeTestDialogOpen(true)}
                batchTesting={nodeBatchTestMutation.isPending}
                batchTestMode={
                  nodeBatchTestMutation.isPending
                    ? (nodeBatchTestMutation.variables?.mode ?? null)
                    : null
                }
                onTestNodes={(proxyIds, mode) =>
                  nodeBatchTestMutation.mutate({ proxyIds, mode })
                }
              />
              <details
                id="webshare-config"
                className="group/config rounded-panel border border-line bg-surface"
                open={webshareConfigOpen}
                onToggle={(event) => {
                  if (event.target === event.currentTarget)
                    setWebshareConfigOpen(event.currentTarget.open);
                }}
              >
                <summary className="flex cursor-pointer list-none items-center gap-2 px-4 py-3 text-sm font-semibold text-ink sm:px-6">
                  <ChevronDown
                    size={16}
                    className="shrink-0 -rotate-90 group-open/config:rotate-0"
                    aria-hidden="true"
                  />
                  mihomo 配置
                </summary>
                {webshareConfigOpen ? (
                  <WebshareConfigPanel
                    view={webshareConfig.data}
                    loading={webshareConfig.isFetching}
                    loadError={
                      webshareConfig.error ? errorText(webshareConfig.error) : ""
                    }
                    onRetry={() => webshareConfig.refetch()}
                    busy={configBusy}
                    readOnly={readOnly}
                    preview={configPreview}
                    previewPending={previewConfigMutation.isPending}
                    error={configError}
                    onPreview={() => previewConfigMutation.mutate()}
                    onApply={() => applyConfigMutation.mutate()}
                    onRollback={() => rollbackConfigMutation.mutate()}
                    onRefreshProvider={() => refreshProviderMutation.mutate()}
                  />
                ) : null}
              </details>
            </>
          ) : (
            <EmptyState
              title="该供应商尚未接入"
              description="在 POOL_PROVIDERS 注册适配器后再显示账号、分组和代理成员。"
            />
          )}
        </section>
      )}

      <ConfirmActionDialog
        open={pendingProvider !== null}
        title="刷新代理订阅？"
        description={`将重新下载 ${pendingProvider?.name ?? ""} 的节点列表。`}
        consequence="刷新会消耗订阅流量，并可能改变当前分组里的节点顺序；不会修改规则或任务配置。"
        confirmLabel="刷新订阅"
        busy={actionMutation.isPending}
        onOpenChange={(open) => {
          if (!open) setPendingProvider(null);
        }}
        onConfirm={() => {
          if (!pendingProvider) return;
          runAction({
            action: "refresh_provider",
            target: pendingProvider.name,
            confirmation: true,
          });
          setPendingProvider(null);
        }}
      />

      <ConfirmActionDialog
        open={closeAllOpen}
        title="关闭全部活动连接？"
        description="该实例当前所有活动连接会被立即断开。"
        consequence="正在进行的请求可能失败；任务不会停止，后续请求会重新建立连接。"
        confirmLabel="关闭全部"
        tone="danger"
        busy={actionMutation.isPending}
        onOpenChange={setCloseAllOpen}
        onConfirm={() => {
          runAction({ action: "close_all_connections", confirmation: true });
          setCloseAllOpen(false);
        }}
      />

      <ProxyPanelDialog
        open={panelDialogOpen}
        onOpenChange={(open) => {
          if (!open) closePanelDialog();
        }}
        instanceId={activeId}
        instances={onlineInstances}
        onSelectInstance={selectPanelInstance}
        readOnly={readOnly}
        onCopy={copy}
      />

      <WebshareActivityDialog open={activityOpen} onOpenChange={setActivityOpen} />

      <NodeTestResultsDialog
        open={nodeTestDialogOpen}
        onOpenChange={setNodeTestDialogOpen}
        run={nodeTestRun}
        nodes={webshare.data?.pool?.proxies ?? []}
      />

      <Toast toast={toast} onDismiss={dismissToast} />
    </div>
  );
}
