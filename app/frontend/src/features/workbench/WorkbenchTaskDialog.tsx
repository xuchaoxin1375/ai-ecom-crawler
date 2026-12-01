import * as Dialog from "@radix-ui/react-dialog";
import { FilePlus2, Pencil, RotateCcw, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type {
  RuleCatalogEntry,
  WorkbenchDefinition,
  WorkbenchLimits,
  WorkbenchNode,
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

function dialogHostKey(value: string): string {
  const text = value.trim();
  if (!text) return "";
  try {
    const url = new URL(
      /^[a-z][a-z0-9+.-]*:\/\//i.test(text) ? text : `https://${text}`,
    );
    return url.hostname.toLowerCase().replace(/^www\./, "");
  } catch {
    return "";
  }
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

interface WorkbenchTaskDialogProps {
  open: boolean;
  nodes: WorkbenchNode[];
  rules: RuleCatalogEntry[];
  mode?: "create" | "edit";
  definition?: WorkbenchDefinition | null;
  initialParentId?: string | null;
  busy?: boolean;
  error?: string;
  onOpenChange: (open: boolean) => void;
  onSubmit: (values: WorkbenchTaskCreateRequest, options: { nested: boolean }) => void;
  onSubmitUpdate?: (values: WorkbenchTaskUpdateRequest) => void;
}

export function WorkbenchTaskDialog({
  open,
  nodes,
  rules,
  mode = "create",
  definition = null,
  initialParentId = null,
  busy = false,
  error = "",
  onOpenChange,
  onSubmit,
  onSubmitUpdate,
}: WorkbenchTaskDialogProps) {
  const editing = mode === "edit" && definition !== null;
  const [name, setName] = useState("");
  const [inputUrl, setInputUrl] = useState(definition?.input_url ?? "");
  const [parentId, setParentId] = useState(initialParentId ?? "");
  const [nestedPathEnabled, setNestedPathEnabled] = useState(readNestedPathEnabled);
  const [taskType, setTaskType] = useState<"product" | "discovery">(
    definition?.task_type === "discovery" ? "discovery" : "product",
  );
  const [ruleKey, setRuleKey] = useState(
    definition ? `${definition.rule_id}@${definition.rule_version}` : "",
  );
  const [ruleTouched, setRuleTouched] = useState(Boolean(definition));
  const [collectionMode, setCollectionMode] = useState<"sample" | "formal">(
    definition?.collection_mode === "formal" ? "formal" : "sample",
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
  const [showDuplicateWarning, setShowDuplicateWarning] = useState(false);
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
  const validRules = useMemo(
    () =>
      rules.filter(
        (rule) => rule.valid && rule.rule_id && rule.task_types.includes(taskType),
      ),
    [rules, taskType],
  );

  const matchedRules = useMemo(() => {
    const host = dialogHostKey(inputUrl);
    if (!host) return [];
    return validRules.filter((rule) =>
      (rule.domains ?? []).some((domain) => dialogHostKey(domain) === host),
    );
  }, [inputUrl, validRules]);

  const selectedRule =
    ruleKey === "__pending__"
      ? undefined
      : (validRules.find(
          (rule) => `${rule.rule_id}@${rule.rule_version}` === ruleKey,
        ) ?? (ruleKey ? undefined : matchedRules[0]));
  const ruleSelectionValue = selectedRule
    ? `${selectedRule.rule_id}@${selectedRule.rule_version}`
    : ruleKey === "__pending__"
      ? "__pending__"
      : "";

  const duplicateCandidates = useMemo(() => {
    if (editing) return [];
    const host = dialogHostKey(inputUrl);
    if (!host) return [];
    const marketKey = market.trim().toUpperCase();
    return nodes
      .filter((node) => {
        if (node.node_type !== "task" || !node.definition) return false;
        const candidate = node.definition;
        if (dialogHostKey(candidate.input_url || candidate.domain) !== host) {
          return false;
        }
        const candidateMarket = (candidate.market ?? "").trim().toUpperCase();
        return !marketKey || !candidateMarket || candidateMarket === marketKey;
      })
      .slice(0, 5);
  }, [editing, inputUrl, market, nodes]);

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
    if (!showDuplicateWarning && !error && !localError) return;
    if (bodyRef.current) bodyRef.current.scrollTop = 0;
  }, [showDuplicateWarning, error, localError]);

  useEffect(() => {
    window.addEventListener("resize", syncScrollEdges);
    return () => window.removeEventListener("resize", syncScrollEdges);
  }, [syncScrollEdges]);

  function changeCollectionMode(next: "sample" | "formal") {
    setCollectionMode(next);
    if (limitsTouched) return;
    setMaxUrls(next === "formal" ? "" : "100");
    setMaxProducts(next === "formal" ? "" : "20");
    setMaxSeconds(next === "formal" ? "" : "180");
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

  function submit(forceDuplicate = false) {
    const url = inputUrl.trim();
    if (!editing && !url) {
      setLocalError("站点 URL 不能为空");
      return;
    }
    if (editing && definition?.rule_id && ruleKey === "__pending__") {
      setLocalError("已绑定规则的任务不能改为待接入；请新建任务。");
      return;
    }
    if (
      !editing &&
      ruleKey &&
      ruleKey !== "__pending__" &&
      (!selectedRule?.rule_id || !selectedRule.rule_version)
    ) {
      setLocalError("请选择可用的规则包");
      return;
    }
    if (!editing) {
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
      country: country.trim() || null,
      language: language.trim() || null,
      market: market.trim() || null,
      category: category.trim() || null,
      limits,
      proxy: proxy.trim() || null,
      note: note.trim() || null,
    } satisfies WorkbenchTaskUpdateRequest;
    const initialRuleKey = definition
      ? `${definition.rule_id}@${definition.rule_version}`
      : "";
    const selectedRuleKey = selectedRule
      ? `${selectedRule.rule_id}@${selectedRule.rule_version}`
      : "";
    const ruleChanged = Boolean(
      selectedRule &&
      (!definition ||
        selectedRuleKey !== initialRuleKey ||
        taskType !== definition.task_type),
    );
    const update: WorkbenchTaskUpdateRequest =
      ruleChanged && selectedRule
        ? {
            ...common,
            rule_id: selectedRule.rule_id ?? "",
            rule_version: selectedRule.rule_version ?? "",
            task_type: taskType,
          }
        : common;
    if (editing) {
      onSubmitUpdate?.(update);
      return;
    }
    const parsedUrl = new URL(
      /^[a-z][a-z0-9+.-]*:\/\//i.test(url) ? url : `https://${url}`,
    );
    if (!forceDuplicate && duplicateCandidates.length > 0) {
      setShowDuplicateWarning(true);
      setLocalError("");
      return;
    }
    setShowDuplicateWarning(false);
    onSubmit(
      {
        ...update,
        rule_id: selectedRule?.rule_id ?? "",
        rule_version: selectedRule?.rule_version ?? "",
        task_type: taskType,
        name: name.trim() || null,
        input_url: parsedUrl.toString(),
        parent_id: parentId || null,
        allow_duplicate: forceDuplicate || undefined,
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
            document
              .getElementById(editing ? "workbench-task-rule" : "workbench-task-url")
              ?.focus();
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
                    : "任务可以独立存在，不强制分组；目录只决定位置。"}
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
                {validRules.length === 0 ? (
                  <ErrorNotice
                    title="当前没有可用规则包"
                    message={`仍可创建待接入任务；保存后从节点启动接入构建。`}
                    compact
                  />
                ) : null}
                {showDuplicateWarning && duplicateCandidates.length > 0 ? (
                  <div
                    role="alert"
                    className="rounded-panel border border-warning/25 bg-warning-soft px-4 py-3"
                  >
                    <p className="text-sm font-semibold text-warning">
                      同一站点已有任务
                    </p>
                    <p className="mt-1 text-xs leading-5 text-ink-2">
                      仍然创建会得到独立任务；两个任务各自保存规则版本、限额和运行历史，互不覆盖。
                    </p>
                    <ul className="mt-2 space-y-1 text-xs leading-5 text-ink-2">
                      {duplicateCandidates.map((candidate) => (
                        <li key={candidate.node_id}>
                          <span className="font-medium">{candidate.name}</span>
                          {" · "}
                          {candidate.definition?.rule_version
                            ? `v${candidate.definition.rule_version}`
                            : "待接入"}
                          {" · "}
                          {candidate.definition?.market || "未设市场"}
                        </li>
                      ))}
                    </ul>
                    <div className="mt-3 flex flex-wrap gap-2">
                      <Button size="sm" onClick={() => submit(true)}>
                        仍然创建
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        onClick={() => setShowDuplicateWarning(false)}
                      >
                        取消
                      </Button>
                    </div>
                  </div>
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
                      disabled={editing}
                      onChange={(event) => {
                        setInputUrl(event.target.value);
                        if (!editing && !ruleTouched) setRuleKey("");
                        setLocalError("");
                        setShowDuplicateWarning(false);
                      }}
                    />
                    {editing ? (
                      <p className="mt-1 text-[11px] text-ink-3">
                        站点身份只读；需要换站点时请新建任务。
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
                  ) : (
                    <>
                      <div>
                        <label
                          className="mb-1 block text-xs font-medium text-ink-3"
                          htmlFor="workbench-task-name"
                        >
                          显示名称
                        </label>
                        <Input
                          id="workbench-task-name"
                          value={name}
                          maxLength={
                            nestedPathEnabled
                              ? MAX_CREATE_PATH_LENGTH
                              : MAX_TREE_NAME_LENGTH
                          }
                          placeholder={
                            nestedPathEnabled
                              ? "默认使用域名；可用 / 指定目录"
                              : "默认使用域名"
                          }
                          aria-invalid={hasPathError || undefined}
                          aria-describedby={
                            hasPathError || hasPathPreview
                              ? "workbench-task-path-hint"
                              : undefined
                          }
                          onChange={(event) => setName(event.target.value)}
                        />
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
                      </div>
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
                          <label
                            className="min-w-0"
                            htmlFor="workbench-task-nested-path"
                          >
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
                    </>
                  )}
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
                        onChange={(event) => {
                          setTaskType(event.target.value as "product" | "discovery");
                          setRuleKey("");
                        }}
                      >
                        <option value="product">商品</option>
                        <option value="discovery">发现</option>
                      </Select>
                    </div>
                  ) : null}
                  <div className="sm:col-span-2">
                    <label
                      className="mb-1 block text-xs font-medium text-ink-3"
                      htmlFor="workbench-task-rule"
                    >
                      规则包（可选）
                    </label>
                    <Select
                      id="workbench-task-rule"
                      value={ruleSelectionValue}
                      onChange={(event) => {
                        setRuleTouched(true);
                        setRuleKey(event.target.value);
                        const rule = validRules.find(
                          (item) =>
                            `${item.rule_id}@${item.rule_version}` ===
                            event.target.value,
                        );
                        if (rule?.market && !market) setMarket(rule.market);
                      }}
                    >
                      <option value="">自动匹配（按站点域名）</option>
                      <option value="__pending__">待接入（不绑定规则）</option>
                      {validRules.map((rule) => (
                        <option
                          key={`${rule.rule_id}@${rule.rule_version}`}
                          value={`${rule.rule_id}@${rule.rule_version}`}
                        >
                          {rule.rule_id} · {rule.rule_version}
                          {rule.market ? ` · ${rule.market}` : ""}
                        </option>
                      ))}
                    </Select>
                    <p className="mt-1 text-[11px] leading-5 text-ink-3">
                      {selectedRule
                        ? `已匹配 ${selectedRule.rule_id}@${selectedRule.rule_version}；保存后仍可手动改。`
                        : "未匹配到规则时会创建待接入任务，稍后可从节点启动接入构建。"}
                    </p>
                  </div>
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
                  </div>
                  <div>
                    <label
                      className="mb-1 block text-xs font-medium text-ink-3"
                      htmlFor="workbench-task-market"
                    >
                      市场
                    </label>
                    <Input
                      id="workbench-task-market"
                      value={market}
                      maxLength={20}
                      onChange={(event) => {
                        setMarket(event.target.value);
                        setShowDuplicateWarning(false);
                      }}
                    />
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
                      onChange={(event) => setCountry(event.target.value)}
                    />
                  </div>
                  <div>
                    <label
                      className="mb-1 block text-xs font-medium text-ink-3"
                      htmlFor="workbench-task-language"
                    >
                      语言
                    </label>
                    <Input
                      id="workbench-task-language"
                      value={language}
                      maxLength={20}
                      onChange={(event) => setLanguage(event.target.value)}
                    />
                  </div>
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
                    正式采集留空表示使用系统正式采集设置（当前默认不限制）；试采必须填写。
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
                      placeholder="只影响后续运行；不改变分组或导出归属。"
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
              <Button
                type="submit"
                variant="primary"
                disabled={busy || validRules.length === 0}
              >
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
