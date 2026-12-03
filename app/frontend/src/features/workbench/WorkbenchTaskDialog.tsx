import * as Dialog from "@radix-ui/react-dialog";
import { AlertTriangle, FilePlus2, Pencil, RotateCcw, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type {
  WorkbenchDefinition,
  WorkbenchLimits,
  WorkbenchNode,
  WorkbenchRunBrief,
  WorkbenchTaskCreateRequest,
  WorkbenchTaskUpdateRequest,
} from "../../lib/api";
import { Button } from "../../components/ui/Button";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { Checkbox, Input, Select, Textarea } from "../../components/ui/Input";
import {
  MAX_CREATE_PATH_LENGTH,
  MAX_TREE_NAME_LENGTH,
  persistNestedPathEnabled,
  planWorkbenchPath,
  readNestedPathEnabled,
} from "./workbenchTreePath";

function concurrencyText(value: unknown): string {
  if (typeof value === "number") return String(value);
  if (value && typeof value === "object") {
    const record = value as { navigation?: unknown; product?: unknown };
    const raw = record.product ?? record.navigation;
    return typeof raw === "number" ? String(raw) : "";
  }
  return "";
}

function optionalNumberText(value: unknown): string {
  return typeof value === "number" ? String(value) : "";
}

function nodePaths(nodes: WorkbenchNode[]): Map<string, string> {
  const byId = new Map(nodes.map((node) => [node.node_id, node]));
  const paths = new Map<string, string>();
  function resolve(node: WorkbenchNode, seen: Set<string>): string {
    const cached = paths.get(node.node_id);
    if (cached) return cached;
    if (seen.has(node.node_id)) return node.name;
    seen.add(node.node_id);
    const parent = node.parent_id ? byId.get(node.parent_id) : null;
    const path = parent ? `${resolve(parent, seen)} / ${node.name}` : node.name;
    paths.set(node.node_id, path);
    return path;
  }
  for (const node of nodes) {
    if (node.node_type === "group") resolve(node, new Set());
  }
  return paths;
}

const NON_TERMINAL_RUN_STATES = new Set([
  "QUEUED",
  "RUNNING",
  "PAUSING",
  "PAUSED",
  "CANCELLING",
]);

interface WorkbenchTaskDialogProps {
  open: boolean;
  nodes: WorkbenchNode[];
  mode?: "create" | "edit";
  definition?: WorkbenchDefinition | null;
  activeRuns?: WorkbenchRunBrief[];
  initialParentId?: string | null;
  nodeName?: string;
  nodeParentId?: string | null;
  urlLockedReason?: string;
  busy?: boolean;
  error?: string;
  onOpenChange: (open: boolean) => void;
  onSubmit: (values: WorkbenchTaskCreateRequest, options: { nested: boolean }) => void;
  onSubmitUpdate?: (values: WorkbenchTaskUpdateRequest) => void;
}

export function WorkbenchTaskDialog({
  open,
  nodes,
  mode = "create",
  definition = null,
  activeRuns = [],
  initialParentId = null,
  nodeName = "",
  nodeParentId = null,
  urlLockedReason = "",
  busy = false,
  error = "",
  onOpenChange,
  onSubmit,
  onSubmitUpdate,
}: WorkbenchTaskDialogProps) {
  const editing = mode === "edit" && definition !== null;
  const [name, setName] = useState(nodeName);
  const [inputUrl, setInputUrl] = useState(definition?.input_url ?? "");
  const [parentId, setParentId] = useState(initialParentId ?? "");
  const [nestedPathEnabled, setNestedPathEnabled] = useState(readNestedPathEnabled);
  const [taskType, setTaskType] = useState<"product" | "discovery">(
    definition?.task_type === "discovery" ? "discovery" : "product",
  );
  const [collectionMode, setCollectionMode] = useState<"sample" | "formal">(
    definition?.collection_mode === "formal" ? "formal" : "sample",
  );
  const [browserAssist, setBrowserAssist] = useState(
    Boolean(definition?.browser_assist),
  );
  const [country, setCountry] = useState(definition?.country ?? "");
  const [language, setLanguage] = useState(definition?.language ?? "");
  const [market, setMarket] = useState(definition?.market ?? "");
  const [category, setCategory] = useState(definition?.category ?? "");
  const [maxUrls, setMaxUrls] = useState(
    definition?.limits?.max_urls === undefined
      ? definition?.collection_mode === "formal"
        ? ""
        : "100"
      : optionalNumberText(definition.limits.max_urls),
  );
  const [maxProducts, setMaxProducts] = useState(
    definition?.limits?.max_products === undefined
      ? definition?.collection_mode === "formal"
        ? ""
        : "20"
      : optionalNumberText(definition.limits.max_products),
  );
  const [maxSeconds, setMaxSeconds] = useState(
    definition?.limits?.max_seconds === undefined
      ? definition?.collection_mode === "formal"
        ? ""
        : "180"
      : optionalNumberText(definition.limits.max_seconds),
  );
  const [maxAttempts, setMaxAttempts] = useState(
    String(definition?.limits?.max_attempts ?? 2),
  );
  const [maxNavigation, setMaxNavigation] = useState(
    optionalNumberText(definition?.limits?.max_navigation),
  );
  const [concurrency, setConcurrency] = useState(
    concurrencyText(definition?.limits?.concurrency),
  );
  const [perDomainRps, setPerDomainRps] = useState(
    optionalNumberText(definition?.limits?.per_domain_rps),
  );
  const [delayMs, setDelayMs] = useState(
    optionalNumberText(
      definition?.limits?.delay_ms ?? definition?.limits?.fetch_delay_ms,
    ),
  );
  const [limitsTouched, setLimitsTouched] = useState(Boolean(definition));
  const [proxy, setProxy] = useState(definition?.proxy ?? "");
  const [note, setNote] = useState(definition?.note ?? "");
  const [localError, setLocalError] = useState("");
  const bodyRef = useRef<HTMLDivElement | null>(null);
  const [scrollEdges, setScrollEdges] = useState({ up: false, down: false });

  const paths = useMemo(() => nodePaths(nodes), [nodes]);
  const trimmedName = name.trim();
  const namePlan = useMemo(
    () =>
      !editing && trimmedName
        ? planWorkbenchPath(nodes, trimmedName, parentId || null, nestedPathEnabled)
        : null,
    [editing, nestedPathEnabled, nodes, parentId, trimmedName],
  );
  const parentPath = parentId ? (paths.get(parentId) ?? "") : "";
  const hasPathError = Boolean(namePlan && !namePlan.ok);
  const hasPathPreview = Boolean(namePlan?.ok && namePlan.segments.length > 1);
  const groups = nodes
    .filter((node) => node.node_type === "group")
    .sort((left, right) =>
      (paths.get(left.node_id) ?? left.name).localeCompare(
        paths.get(right.node_id) ?? right.name,
        "zh-CN",
      ),
    );
  const originalMode = definition?.collection_mode === "formal" ? "formal" : "sample";
  const modeChanged = editing && collectionMode !== originalMode;
  const modeBlockingRuns = activeRuns.filter(
    (run) =>
      NON_TERMINAL_RUN_STATES.has(run.state) &&
      (run.collection_mode ?? originalMode) !== collectionMode,
  );
  const showModeRunNotice = modeChanged && modeBlockingRuns.length > 0;
  const modeRunNotice =
    collectionMode === "formal"
      ? "当前试采运行仍按试采完成；转为正式只影响下一次新建运行，不会改写当前运行。"
      : "当前正式运行仍按正式完成；转为试采只影响下一次新建运行，不会改写当前运行。";

  const syncScrollEdges = useCallback(() => {
    const body = bodyRef.current;
    if (!body) return;
    const up = body.scrollTop > 2;
    const down = body.scrollTop + body.clientHeight < body.scrollHeight - 2;
    setScrollEdges((previous) =>
      previous.up === up && previous.down === down ? previous : { up, down },
    );
  }, []);

  useEffect(() => {
    syncScrollEdges();
  });

  useEffect(() => {
    if (!error && !localError) return;
    if (bodyRef.current) bodyRef.current.scrollTop = 0;
  }, [error, localError]);

  useEffect(() => {
    window.addEventListener("resize", syncScrollEdges);
    return () => window.removeEventListener("resize", syncScrollEdges);
  }, [syncScrollEdges]);

  function changeCollectionMode(next: "sample" | "formal") {
    setCollectionMode(next);
    if (next === "sample") {
      if (limitsTouched) return;
      setMaxUrls("100");
      setMaxProducts("20");
      setMaxSeconds("180");
      return;
    }
    // Trial budgets do not carry into formal collection.  Start unlimited and
    // let the operator fill a budget only when they need one.
    setMaxUrls("");
    setMaxProducts("");
    setMaxSeconds("");
  }

  function updateLimit(setter: (value: string) => void, value: string) {
    setLimitsTouched(true);
    setLocalError("");
    setter(value);
  }

  function resetSpeedDefaults() {
    setConcurrency("");
    setPerDomainRps("");
    setDelayMs("");
    setLimitsTouched(true);
    setLocalError("");
  }

  function submit() {
    const url = inputUrl.trim();
    if (!url) {
      setLocalError("站点 URL 不能为空");
      return;
    }
    const parsedUrl = (() => {
      try {
        return new URL(/^[a-z][a-z0-9+.-]*:\/\//i.test(url) ? url : `https://${url}`);
      } catch {
        return null;
      }
    })();
    if (!parsedUrl || !/^https?:$/.test(parsedUrl.protocol)) {
      setLocalError("请输入有效的 http(s) URL");
      return;
    }
    if (editing) {
      const trimmed = name.trim();
      if (!trimmed) {
        setLocalError("任务名称不能为空");
        return;
      }
      if (trimmed.length > MAX_TREE_NAME_LENGTH) {
        setLocalError(`任务名称不能超过 ${MAX_TREE_NAME_LENGTH} 个字符`);
        return;
      }
    }
    const formal = collectionMode === "formal";
    const limitSpecs = [
      ["最大 URL", maxUrls, !formal, 1, 100000],
      ["最大商品", maxProducts, !formal, 1, 100000],
      ["最大秒数", maxSeconds, !formal, 1, 86400],
      ["最大尝试", maxAttempts, true, 1, 10],
      ["最大导航", maxNavigation, false, 1, 10000],
      ["并发", concurrency, false, 1, 8],
      ["每域 RPS", perDomainRps, false, 0.1, 10],
      ["请求间隔", delayMs, false, 0, 10000],
    ] as const;
    const parsed: Record<string, number | null> = {};
    for (const [label, value, required, min, max] of limitSpecs) {
      const text = value.trim();
      if (!text) {
        if (required) {
          setLocalError(`${label}不能为空`);
          return;
        }
        parsed[label] = null;
        continue;
      }
      const number = Number(text);
      if (!Number.isFinite(number) || number < min || number > max) {
        setLocalError(`${label}必须是 ${min} 到 ${max} 之间的数字`);
        return;
      }
      parsed[label] = number;
    }
    if (!editing && namePlan && !namePlan.ok) {
      setLocalError("");
      return;
    }
    setLocalError("");
    const limits: WorkbenchLimits = {
      ...(definition?.limits ?? {}),
      max_urls: parsed["最大 URL"],
      max_products: parsed["最大商品"],
      max_seconds: parsed["最大秒数"],
      max_attempts: parsed["最大尝试"] as number,
      max_navigation: parsed["最大导航"],
    };
    delete limits.max_sitemaps;
    delete limits.fetch_delay_ms;
    if (parsed["并发"] === null) delete limits.concurrency;
    else limits.concurrency = parsed["并发"];
    if (parsed["每域 RPS"] === null) delete limits.per_domain_rps;
    else limits.per_domain_rps = parsed["每域 RPS"];
    if (parsed["请求间隔"] === null) delete limits.delay_ms;
    else limits.delay_ms = parsed["请求间隔"];
    const common = {
      collection_mode: collectionMode,
      browser_assist: browserAssist,
      country: country.trim() || null,
      language: language.trim() || null,
      market: market.trim() || null,
      category: category.trim() || null,
      limits,
      proxy: proxy.trim() || null,
      note: note.trim() || null,
    } satisfies WorkbenchTaskUpdateRequest;
    const update: WorkbenchTaskUpdateRequest = {
      ...common,
      task_type: taskType,
    };
    if (editing) {
      const next: WorkbenchTaskUpdateRequest = {
        ...update,
        name: name.trim(),
      };
      if (url !== (definition?.input_url ?? "")) {
        next.input_url = parsedUrl.toString();
      }
      if ((parentId || null) !== (nodeParentId ?? null)) {
        next.parent_id = parentId || null;
      }
      onSubmitUpdate?.(next);
      return;
    }
    onSubmit(
      {
        ...update,
        task_type: taskType,
        name: name.trim() || null,
        input_url: parsedUrl.toString(),
        parent_id: parentId || null,
      },
      { nested: nestedPathEnabled },
    );
  }

  return (
    <Dialog.Root open={open} onOpenChange={(next) => !busy && onOpenChange(next)}>
      <Dialog.Portal>
        <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-50 bg-ink/35" />
        <Dialog.Content
          className="animate-dialog-in fixed left-1/2 top-1/2 z-50 flex max-h-[min(92dvh,900px)] w-[min(720px,calc(100vw-24px))] -translate-x-1/2 -translate-y-1/2 flex-col overflow-hidden rounded-overlay border border-line bg-surface shadow-overlay"
          onOpenAutoFocus={(event) => {
            event.preventDefault();
            document.getElementById("workbench-task-url")?.focus();
          }}
        >
          <header className="flex shrink-0 items-start justify-between gap-4 border-b border-line px-4 py-4 sm:px-6">
            <div className="flex items-start gap-3">
              <span
                className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-accent-soft text-accent"
                aria-hidden="true"
              >
                {editing ? <Pencil size={17} /> : <FilePlus2 size={17} />}
              </span>
              <div>
                <Dialog.Title className="text-[20px] leading-7 font-semibold tracking-[-0.01em] text-ink">
                  {editing ? "编辑任务" : "新建单个任务"}
                </Dialog.Title>
                <Dialog.Description className="mt-1 text-sm leading-6 text-ink-2">
                  {editing
                    ? "属性只对之后创建的运行生效；当前运行的预算请在下方「运行配置」页签调整。"
                    : "任务可以独立存在，不强制目录；目录只决定位置。"}
                </Dialog.Description>
              </div>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control text-ink-3 hover:bg-surface-muted hover:text-ink"
                aria-label={editing ? "关闭编辑任务" : "关闭新建任务"}
                disabled={busy}
              >
                <X size={17} aria-hidden="true" />
              </button>
            </Dialog.Close>
          </header>

          <form
            className="flex min-h-0 flex-1 flex-col"
            noValidate
            onSubmit={(event) => {
              event.preventDefault();
              submit();
            }}
          >
            <div className="relative flex min-h-0 flex-1 flex-col">
              {/* 滚动区需要 tab 停靠点，键盘用户才能用 PageDown 滚动。 */}
              {/* eslint-disable jsx-a11y/no-noninteractive-tabindex */}
              <div
                ref={bodyRef}
                role="region"
                aria-label={editing ? "编辑任务表单" : "新建任务表单"}
                tabIndex={0}
                onScroll={syncScrollEdges}
                className="min-h-0 flex-1 space-y-5 overflow-y-auto overscroll-contain px-4 py-5 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent/40 sm:px-6"
              >
                {error ? (
                  <ErrorNotice
                    title={editing ? "未能保存任务" : "未能创建任务"}
                    message={error}
                    compact
                  />
                ) : null}
                {localError ? (
                  <ErrorNotice title="请检查输入" message={localError} compact />
                ) : null}
                <div className="grid gap-4 sm:grid-cols-2">
                  <div className="sm:col-span-2">
                    <label
                      className="mb-1 block text-xs font-medium text-ink-3"
                      htmlFor="workbench-task-url"
                    >
                      站点 URL {editing ? null : <span className="text-danger">*</span>}
                    </label>
                    <Input
                      id="workbench-task-url"
                      value={inputUrl}
                      placeholder="https://www.example.com/"
                      disabled={editing && Boolean(urlLockedReason)}
                      onChange={(event) => {
                        setInputUrl(event.target.value);
                        setLocalError("");
                      }}
                    />
                    {editing ? (
                      <p className="mt-1 text-[11px] leading-5 text-ink-3">
                        {urlLockedReason ||
                          "规则生成前可修改 URL；修改后会按新入口重新接入并脱离原目录，旧构建保留为历史。"}
                      </p>
                    ) : null}
                  </div>
                  {editing && definition ? (
                    <div className="grid gap-2 rounded-panel border border-line bg-surface-muted p-3 text-[11px] sm:col-span-2 sm:grid-cols-2">
                      <p>
                        <span className="text-ink-3">站点 key：</span>
                        <code className="font-mono text-ink-2">
                          {definition.site_key}
                        </code>
                      </p>
                    </div>
                  ) : null}
                  <div>
                    <label
                      className="mb-1 block text-xs font-medium text-ink-3"
                      htmlFor="workbench-task-name"
                    >
                      显示名称
                      {editing ? <span className="text-danger"> *</span> : null}
                    </label>
                    <Input
                      id="workbench-task-name"
                      value={name}
                      maxLength={
                        editing
                          ? MAX_TREE_NAME_LENGTH
                          : nestedPathEnabled
                            ? MAX_CREATE_PATH_LENGTH
                            : MAX_TREE_NAME_LENGTH
                      }
                      placeholder={
                        editing
                          ? "任务显示名称"
                          : nestedPathEnabled
                            ? "默认使用域名；可用 / 指定目录"
                            : "默认使用域名"
                      }
                      aria-invalid={!editing && hasPathError ? true : undefined}
                      aria-describedby={
                        !editing && (hasPathError || hasPathPreview)
                          ? "workbench-task-path-hint"
                          : undefined
                      }
                      onChange={(event) => {
                        setName(event.target.value);
                        setLocalError("");
                      }}
                    />
                    {editing ? (
                      <p className="mt-1 text-[11px] leading-5 text-ink-3">
                        只改显示名称，不改任务 ID、规则或历史运行。
                      </p>
                    ) : null}
                  </div>
                  <div>
                    <label
                      className="mb-1 block text-xs font-medium text-ink-3"
                      htmlFor="workbench-task-parent"
                    >
                      目标目录
                    </label>
                    <Select
                      id="workbench-task-parent"
                      value={parentId}
                      onChange={(event) => setParentId(event.target.value)}
                    >
                      <option value="">根目录</option>
                      {groups.map((group) => (
                        <option key={group.node_id} value={group.node_id}>
                          {paths.get(group.node_id) ?? group.name}
                        </option>
                      ))}
                    </Select>
                    {editing ? (
                      <p className="mt-1 text-[11px] leading-5 text-ink-3">
                        只改目录归属，不影响规则、运行或导出。
                      </p>
                    ) : null}
                  </div>
                  {!editing ? (
                    <div className="sm:col-span-2">
                      <div className="flex items-start gap-2 text-xs text-ink-2">
                        <Checkbox
                          id="workbench-task-nested-path"
                          className="mt-0.5"
                          checked={nestedPathEnabled}
                          onChange={(event) => {
                            setNestedPathEnabled(event.target.checked);
                            persistNestedPathEnabled(event.target.checked);
                            setLocalError("");
                          }}
                        />
                        <label className="min-w-0" htmlFor="workbench-task-nested-path">
                          使用 <code className="font-mono">/</code> 创建多级目录
                          <span className="mt-0.5 block text-[11px] leading-5 text-ink-3">
                            例如 法国 / 纺织 / fixture.example；最后一段作为任务名称。
                          </span>
                        </label>
                      </div>
                      <div id="workbench-task-path-hint">
                        {namePlan && !namePlan.ok ? (
                          <p className="mt-1 text-xs text-danger">{namePlan.error}</p>
                        ) : namePlan && namePlan.segments.length > 1 ? (
                          <p className="mt-1 text-[11px] leading-5 text-ink-3">
                            将创建：
                            {parentPath ? `${parentPath} / ` : ""}
                            {namePlan.segments.join(" / ")}（最后一段为任务名称）
                          </p>
                        ) : null}
                      </div>
                    </div>
                  ) : null}
                  {editing ? (
                    <div>
                      <label
                        className="mb-1 block text-xs font-medium text-ink-3"
                        htmlFor="workbench-task-type"
                      >
                        任务类型
                      </label>
                      <Select
                        id="workbench-task-type"
                        value={taskType}
                        onChange={(event) =>
                          setTaskType(event.target.value as "product" | "discovery")
                        }
                      >
                        <option value="product">商品</option>
                        <option value="discovery">发现</option>
                      </Select>
                    </div>
                  ) : null}
                  <div>
                    <label
                      className="mb-1 block text-xs font-medium text-ink-3"
                      htmlFor="workbench-task-mode"
                    >
                      采集模式
                    </label>
                    <Select
                      id="workbench-task-mode"
                      value={collectionMode}
                      onChange={(event) =>
                        changeCollectionMode(event.target.value as "sample" | "formal")
                      }
                    >
                      <option value="sample">试采</option>
                      <option value="formal">正式采集</option>
                    </Select>
                    {showModeRunNotice ? (
                      <p
                        className="mt-1.5 flex items-start gap-1.5 text-[11px] leading-4 text-warning"
                        role="status"
                      >
                        <AlertTriangle
                          size={12}
                          className="mt-0.5 shrink-0"
                          aria-hidden="true"
                        />
                        <span>{modeRunNotice}</span>
                      </p>
                    ) : null}
                  </div>
                  <div>
                    <label
                      className="mb-1 block text-xs font-medium text-ink-3"
                      htmlFor="workbench-task-country"
                    >
                      国家
                    </label>
                    <Input
                      id="workbench-task-country"
                      value={country}
                      maxLength={20}
                      placeholder="例如 FR"
                      onChange={(event) => setCountry(event.target.value)}
                    />
                  </div>
                  <div className="sm:col-span-2">
                    <label
                      htmlFor="workbench-task-browser-assist"
                      className="flex items-start gap-2 rounded-panel border border-line px-3 py-3 text-xs leading-5"
                    >
                      <Checkbox
                        id="workbench-task-browser-assist"
                        className="mt-0.5"
                        checked={browserAssist}
                        onChange={(event) => setBrowserAssist(event.target.checked)}
                      />
                      <span>
                        <span className="font-medium text-ink">
                          允许有头浏览器（操作员在场时可选）
                        </span>
                        <span className="mt-1 block text-ink-3">
                          仅对使用 browser／stealth 引擎的接入构建和采集运行生效。
                          开启后浏览器窗口可能显示在运行服务的本机桌面；没有操作员点击时仍会等待自动求解或超时失败。
                          关闭时禁止有头浏览器，规则要求有头会拒绝启动。
                        </span>
                      </span>
                    </label>
                  </div>
                  <div>
                    <label
                      className="mb-1 block text-xs font-medium text-ink-3"
                      htmlFor="workbench-task-market"
                    >
                      市场（可选）
                    </label>
                    <Input
                      id="workbench-task-market"
                      value={market}
                      maxLength={20}
                      placeholder="留空按站点判断"
                      onChange={(event) => {
                        setMarket(event.target.value);
                      }}
                    />
                  </div>
                  <div>
                    <label
                      className="mb-1 block text-xs font-medium text-ink-3"
                      htmlFor="workbench-task-language"
                    >
                      语言（可选）
                    </label>
                    <Input
                      id="workbench-task-language"
                      value={language}
                      maxLength={20}
                      placeholder="留空按站点判断"
                      onChange={(event) => setLanguage(event.target.value)}
                    />
                  </div>
                  <p className="text-[11px] leading-5 text-ink-3 sm:col-span-2">
                    通常只填国家即可；市场与语言可留空，构建时按站点实际语言和币种判断。
                  </p>
                  <div className="sm:col-span-2">
                    <label
                      className="mb-1 block text-xs font-medium text-ink-3"
                      htmlFor="workbench-task-category"
                    >
                      品类
                    </label>
                    <Input
                      id="workbench-task-category"
                      value={category}
                      maxLength={40}
                      onChange={(event) => setCategory(event.target.value)}
                    />
                  </div>
                </div>

                <fieldset className="rounded-panel border border-line bg-surface-muted p-4">
                  <legend className="px-1 text-xs font-medium text-ink-3">
                    采集预算
                  </legend>
                  <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                    {[
                      ["最大 URL", maxUrls, setMaxUrls],
                      ["最大商品", maxProducts, setMaxProducts],
                      ["最大秒数", maxSeconds, setMaxSeconds],
                      ["最大尝试", maxAttempts, setMaxAttempts],
                    ].map(([label, value, setter]) => (
                      <label key={label as string} className="text-xs text-ink-3">
                        {label as string}
                        <Input
                          className="mt-1"
                          type="number"
                          min="1"
                          placeholder={
                            collectionMode === "formal" ? "不限制" : undefined
                          }
                          value={value as string}
                          onChange={(event) =>
                            updateLimit(
                              setter as (value: string) => void,
                              event.target.value,
                            )
                          }
                        />
                      </label>
                    ))}
                  </div>
                  <p className="mt-2 text-[11px] leading-5 text-ink-3">
                    正式采集默认不限制；需要限额时手动填写。试采必须填写。
                  </p>
                </fieldset>

                <fieldset className="rounded-panel border border-line bg-surface-muted p-4">
                  <legend className="px-1 text-xs font-medium text-ink-3">
                    速度与发现
                  </legend>
                  <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1">
                    <p className="text-[11px] leading-4 text-ink-3">
                      速度留空表示沿用系统采集策略、站点速率策略或规则默认。
                    </p>
                    <Button
                      size="sm"
                      variant="ghost"
                      className="h-6 px-1.5 text-[10.5px]"
                      onClick={resetSpeedDefaults}
                      disabled={
                        !concurrency.trim() && !perDomainRps.trim() && !delayMs.trim()
                      }
                      title="清空并发、每域 RPS 和请求间隔，沿用系统解析出的默认值"
                    >
                      <RotateCcw size={11} aria-hidden="true" />
                      恢复默认
                    </Button>
                  </div>
                  <div className="mt-2 grid grid-cols-2 gap-3 sm:grid-cols-3">
                    {[
                      ["并发", concurrency, setConcurrency, "1", "8"],
                      ["每域 RPS", perDomainRps, setPerDomainRps, "0.1", "10"],
                      ["请求间隔 ms", delayMs, setDelayMs, "0", "10000"],
                    ].map(([label, value, setter, min, max]) => (
                      <label key={label as string} className="text-xs text-ink-3">
                        {label as string}
                        <Input
                          className="mt-1"
                          type="number"
                          min={min as string}
                          max={max as string}
                          placeholder="沿用"
                          value={value as string}
                          onChange={(event) =>
                            updateLimit(
                              setter as (value: string) => void,
                              event.target.value,
                            )
                          }
                        />
                      </label>
                    ))}
                  </div>
                  <div className="mt-3 border-t border-line pt-2.5">
                    <p className="text-[11px] font-medium text-ink-3">发现</p>
                    <div className="mt-1.5 grid grid-cols-2 gap-3 sm:grid-cols-3">
                      <label
                        className="text-xs text-ink-3"
                        htmlFor="workbench-task-max-navigation"
                      >
                        最大导航
                        <Input
                          id="workbench-task-max-navigation"
                          className="mt-1"
                          type="number"
                          min="1"
                          max="10000"
                          placeholder="沿用"
                          value={maxNavigation}
                          onChange={(event) =>
                            updateLimit(setMaxNavigation, event.target.value)
                          }
                        />
                      </label>
                    </div>
                  </div>
                  <p className="mt-2 text-[11px] leading-5 text-ink-3">
                    sitemap 子图不再单独计数，发现总量只受最大导航数、URL
                    数和时长约束；速度字段在运行中修改需暂停并继续才生效。
                  </p>
                </fieldset>

                <div className="grid gap-4 sm:grid-cols-2">
                  <div>
                    <label
                      className="mb-1 block text-xs font-medium text-ink-3"
                      htmlFor="workbench-task-proxy"
                    >
                      代理（可选）
                    </label>
                    <Input
                      id="workbench-task-proxy"
                      value={proxy}
                      maxLength={500}
                      placeholder="http://127.0.0.1:7890"
                      onChange={(event) => setProxy(event.target.value)}
                    />
                  </div>
                  <div className="sm:col-span-2">
                    <label
                      className="mb-1 block text-xs font-medium text-ink-3"
                      htmlFor="workbench-task-note"
                    >
                      备注（可选）
                    </label>
                    <Textarea
                      id="workbench-task-note"
                      value={note}
                      rows={3}
                      maxLength={2000}
                      placeholder="只影响后续运行；不改变目录或导出归属。"
                      onChange={(event) => setNote(event.target.value)}
                    />
                  </div>
                </div>
                {localError ? (
                  <p className="text-xs text-danger">{localError}</p>
                ) : null}
              </div>
              {/* eslint-enable jsx-a11y/no-noninteractive-tabindex */}
              {scrollEdges.up ? (
                <div
                  aria-hidden="true"
                  className="pointer-events-none absolute inset-x-0 top-0 h-3 bg-linear-to-b from-surface to-transparent"
                />
              ) : null}
              {scrollEdges.down ? (
                <div
                  aria-hidden="true"
                  className="pointer-events-none absolute inset-x-0 bottom-0 h-3 bg-linear-to-t from-surface to-transparent"
                />
              ) : null}
            </div>

            <footer className="flex shrink-0 justify-end gap-2 border-t border-line px-4 py-3 sm:px-6">
              <Dialog.Close asChild>
                <Button type="button" disabled={busy}>
                  取消
                </Button>
              </Dialog.Close>
              <Button type="submit" variant="primary" disabled={busy}>
                {busy
                  ? editing
                    ? "保存中…"
                    : "创建中…"
                  : editing
                    ? "保存任务"
                    : "创建任务"}
              </Button>
            </footer>
          </form>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
