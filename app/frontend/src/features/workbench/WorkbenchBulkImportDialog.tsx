import * as Dialog from "@radix-ui/react-dialog";
import { FolderPlus, X } from "lucide-react";
import { useMemo, useState, type ReactNode } from "react";
import type { WorkbenchNode } from "../../lib/api";
import { Button } from "../../components/ui/Button";
import { ErrorNotice } from "../../components/ui/ErrorNotice";
import { Input, Select, Textarea } from "../../components/ui/Input";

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

function groupOptions(nodes: WorkbenchNode[]) {
  const paths = nodePaths(nodes);
  return nodes
    .filter((node) => node.node_type === "group")
    .sort((left, right) =>
      (paths.get(left.node_id) ?? left.name).localeCompare(
        paths.get(right.node_id) ?? right.name,
        "zh-CN",
      ),
    )
    .map((group) => ({
      node_id: group.node_id,
      label: paths.get(group.node_id) ?? group.name,
    }));
}

export interface WorkbenchBulkImportRequest {
  directory_name: string;
  parent_id: string | null;
  collection_mode: "sample" | "formal";
  country: string | null;
  language: string | null;
  market: string | null;
  category: string | null;
  urls: string[];
  skipped_invalid: number;
  skipped_duplicate: number;
}

export interface WorkbenchBulkImportResult {
  directory_name: string;
  created: number;
  total: number;
  skipped_invalid: number;
  skipped_duplicate: number;
  failures: Array<{ url: string; error: string }>;
}

interface DialogShellProps {
  open: boolean;
  busy: boolean;
  title: string;
  description: string;
  onOpenChange: (open: boolean) => void;
  children: ReactNode;
}

function DialogShell({
  open,
  busy,
  title,
  description,
  onOpenChange,
  children,
}: DialogShellProps) {
  return (
    <Dialog.Root open={open} onOpenChange={(next) => !busy && onOpenChange(next)}>
      <Dialog.Portal>
        <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-50 bg-ink/35" />
        <Dialog.Content
          className="animate-dialog-in fixed left-1/2 top-1/2 z-50 max-h-[92vh] w-[min(720px,calc(100vw-24px))] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-overlay border border-line bg-surface shadow-overlay"
          tabIndex={-1}
          onOpenAutoFocus={(event) => {
            event.preventDefault();
            const content = event.currentTarget as HTMLElement;
            const target = content.querySelector<HTMLElement>(
              "input:not([type='hidden']), select, textarea",
            );
            (target ?? content).focus();
          }}
        >
          <header className="flex items-start justify-between gap-4 border-b border-line px-4 py-4 sm:px-6">
            <div className="flex items-start gap-3">
              <span
                className="mt-0.5 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-accent-soft text-accent"
                aria-hidden="true"
              >
                <FolderPlus size={17} />
              </span>
              <div>
                <Dialog.Title className="text-[20px] leading-7 font-semibold tracking-[-0.01em] text-ink">
                  {title}
                </Dialog.Title>
                <Dialog.Description className="mt-1 text-sm leading-6 text-ink-2">
                  {description}
                </Dialog.Description>
              </div>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control text-ink-3 hover:bg-surface-muted hover:text-ink"
                aria-label="关闭"
                disabled={busy}
              >
                <X size={17} aria-hidden="true" />
              </button>
            </Dialog.Close>
          </header>
          {children}
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}

function parseSiteUrls(text: string): {
  urls: string[];
  invalid: number;
  duplicate: number;
} {
  const urls: string[] = [];
  const seen = new Set<string>();
  let invalid = 0;
  let duplicate = 0;
  for (const raw of text.split(/\r?\n/)) {
    const value = raw.trim();
    if (!value) continue;
    let parsed: URL;
    try {
      parsed = new URL(
        /^[a-z][a-z0-9+.-]*:\/\//i.test(value) ? value : `https://${value}`,
      );
    } catch {
      invalid += 1;
      continue;
    }
    if (!/^https?:$/.test(parsed.protocol) || !parsed.hostname) {
      invalid += 1;
      continue;
    }
    const normalized = parsed.toString();
    if (seen.has(normalized)) {
      duplicate += 1;
      continue;
    }
    seen.add(normalized);
    urls.push(normalized);
  }
  return { urls, invalid, duplicate };
}

function ResultBody({
  result,
  busy,
  onDone,
}: {
  result: WorkbenchBulkImportResult;
  busy: boolean;
  onDone?: () => void;
}) {
  return (
    <>
      <div className="space-y-4 px-4 py-5 sm:px-6">
        <p className="text-sm leading-6 text-ink-2">
          目录「{result.directory_name}」已创建，成功创建 {result.created} 个任务
          {result.failures.length ? `，${result.failures.length} 个任务创建失败` : ""}
          。任务不会自动启动采集。
        </p>
        <div className="grid grid-cols-2 gap-2 text-sm sm:grid-cols-4">
          {[
            ["已创建任务", result.created],
            ["提交 URL", result.total],
            ["无效 URL", result.skipped_invalid],
            ["重复 URL", result.skipped_duplicate],
          ].map(([label, value]) => (
            <div
              key={String(label)}
              className="rounded-control border border-line bg-surface-muted px-3 py-2"
            >
              <div className="text-xs text-ink-3">{label}</div>
              <div className="mt-0.5 text-base font-semibold text-ink">{value}</div>
            </div>
          ))}
        </div>
        {result.failures.length ? (
          <div className="rounded-control border border-line">
            <div className="border-b border-line px-3 py-2 text-xs font-medium text-ink-3">
              创建失败的任务
            </div>
            <ul className="max-h-56 divide-y divide-line overflow-y-auto">
              {result.failures.slice(0, 12).map((item) => (
                <li key={item.url} className="px-3 py-2 text-sm">
                  <div className="break-all text-ink">{item.url}</div>
                  <div className="mt-0.5 text-xs leading-5 text-danger">
                    {item.error}
                  </div>
                </li>
              ))}
            </ul>
            {result.failures.length > 12 ? (
              <div className="border-t border-line px-3 py-2 text-xs text-ink-3">
                另有 {result.failures.length - 12} 个失败任务。
              </div>
            ) : null}
          </div>
        ) : null}
      </div>
      <footer className="flex justify-end gap-2 border-t border-line bg-surface-muted px-4 py-3 sm:px-6">
        <Button type="button" variant="primary" onClick={onDone} disabled={busy}>
          完成
        </Button>
      </footer>
    </>
  );
}

interface BulkImportDialogProps {
  open: boolean;
  nodes: WorkbenchNode[];
  initialParentId?: string | null;
  busy?: boolean;
  error?: string;
  result?: WorkbenchBulkImportResult | null;
  onOpenChange: (open: boolean) => void;
  onSubmit: (values: WorkbenchBulkImportRequest) => void;
  onDone?: () => void;
}

export function WorkbenchBulkImportDialog({
  open,
  nodes,
  initialParentId = null,
  busy = false,
  error = "",
  result = null,
  onOpenChange,
  onSubmit,
  onDone,
}: BulkImportDialogProps) {
  const [name, setName] = useState("");
  const [parentId, setParentId] = useState(initialParentId ?? "");
  const [collectionMode, setCollectionMode] = useState<"sample" | "formal">("sample");
  const [country, setCountry] = useState("FR");
  const [language, setLanguage] = useState("fr");
  const [market, setMarket] = useState("FR");
  const [category, setCategory] = useState("纺织");
  const [sitesText, setSitesText] = useState("");
  const [localError, setLocalError] = useState("");
  const groups = useMemo(() => groupOptions(nodes), [nodes]);

  if (result) {
    return (
      <DialogShell
        open={open}
        busy={busy}
        title="批量创建结果"
        description="目录和任务已创建；不会自动启动采集。"
        onOpenChange={onOpenChange}
      >
        <ResultBody result={result} busy={busy} onDone={onDone} />
      </DialogShell>
    );
  }

  function submit() {
    const directoryName = name.trim();
    if (!directoryName) {
      setLocalError("请填写目录名称。");
      return;
    }
    if (directoryName.length > 80) {
      setLocalError("目录名称不能超过 80 个字符。");
      return;
    }
    const parsed = parseSiteUrls(sitesText);
    if (!parsed.urls.length) {
      setLocalError("请至少填写一个有效站点 URL。");
      return;
    }
    setLocalError("");
    onSubmit({
      directory_name: directoryName,
      parent_id: parentId || null,
      collection_mode: collectionMode,
      country: country.trim() || null,
      language: language.trim() || null,
      market: market.trim() || null,
      category: category.trim() || null,
      urls: parsed.urls,
      skipped_invalid: parsed.invalid,
      skipped_duplicate: parsed.duplicate,
    });
  }

  return (
    <DialogShell
      open={open}
      busy={busy}
      title="批量创建同类任务"
      description="先创建任务树目录，再为每个有效 URL 创建同类任务；不会自动启动采集。"
      onOpenChange={onOpenChange}
    >
      <form
        noValidate
        onSubmit={(event) => {
          event.preventDefault();
          submit();
        }}
      >
        <div className="space-y-4 px-4 py-5 sm:px-6">
          {error ? <ErrorNotice title="未能批量创建" message={error} compact /> : null}
          <div className="grid gap-4 sm:grid-cols-2">
            <div className="sm:col-span-2">
              <label
                className="mb-1 block text-xs font-medium text-ink-3"
                htmlFor="workbench-bulk-import-name"
              >
                目录名称 <span className="text-danger">*</span>
              </label>
              <Input
                id="workbench-bulk-import-name"
                value={name}
                maxLength={80}
                placeholder="如 202612 法国纺织"
                onChange={(event) => setName(event.target.value)}
              />
            </div>
            <div>
              <label
                className="mb-1 block text-xs font-medium text-ink-3"
                htmlFor="workbench-bulk-import-parent"
              >
                目标父目录
              </label>
              <Select
                id="workbench-bulk-import-parent"
                value={parentId}
                onChange={(event) => setParentId(event.target.value)}
              >
                <option value="">根目录</option>
                {groups.map((group) => (
                  <option key={group.node_id} value={group.node_id}>
                    {group.label}
                  </option>
                ))}
              </Select>
            </div>
            <div>
              <label
                className="mb-1 block text-xs font-medium text-ink-3"
                htmlFor="workbench-bulk-import-mode"
              >
                采集模式
              </label>
              <Select
                id="workbench-bulk-import-mode"
                value={collectionMode}
                onChange={(event) =>
                  setCollectionMode(event.target.value as "sample" | "formal")
                }
              >
                <option value="sample">试采（100 URL／20 商品／180 秒）</option>
                <option value="formal">正式采集（默认不限制）</option>
              </Select>
            </div>
            <div>
              <label
                className="mb-1 block text-xs font-medium text-ink-3"
                htmlFor="workbench-bulk-import-market"
              >
                市场
              </label>
              <Input
                id="workbench-bulk-import-market"
                value={market}
                maxLength={20}
                onChange={(event) => setMarket(event.target.value)}
              />
            </div>
            <div>
              <label
                className="mb-1 block text-xs font-medium text-ink-3"
                htmlFor="workbench-bulk-import-country"
              >
                国家
              </label>
              <Input
                id="workbench-bulk-import-country"
                value={country}
                maxLength={20}
                onChange={(event) => setCountry(event.target.value)}
              />
            </div>
            <div>
              <label
                className="mb-1 block text-xs font-medium text-ink-3"
                htmlFor="workbench-bulk-import-language"
              >
                语言
              </label>
              <Input
                id="workbench-bulk-import-language"
                value={language}
                maxLength={20}
                onChange={(event) => setLanguage(event.target.value)}
              />
            </div>
            <div className="sm:col-span-2">
              <label
                className="mb-1 block text-xs font-medium text-ink-3"
                htmlFor="workbench-bulk-import-category"
              >
                品类
              </label>
              <Input
                id="workbench-bulk-import-category"
                value={category}
                maxLength={40}
                onChange={(event) => setCategory(event.target.value)}
              />
            </div>
            <div className="sm:col-span-2">
              <label
                className="mb-1 block text-xs font-medium text-ink-3"
                htmlFor="workbench-bulk-import-sites"
              >
                站点 URL <span className="text-danger">*</span>
              </label>
              <Textarea
                id="workbench-bulk-import-sites"
                value={sitesText}
                rows={6}
                placeholder={"https://www.example-one.fr/\nexample-two.fr"}
                onChange={(event) => setSitesText(event.target.value)}
              />
              <p className="mt-1.5 text-[11px] leading-5 text-ink-3">
                每行一个站点。无效或重复的 URL
                会跳过；任务会创建在目录下，等待接入或启动。
              </p>
            </div>
          </div>
          {localError ? <p className="text-xs text-danger">{localError}</p> : null}
        </div>
        <footer className="flex flex-wrap justify-end gap-2 border-t border-line bg-surface-muted px-4 py-3 sm:px-6">
          <Button type="button" onClick={() => onOpenChange(false)} disabled={busy}>
            取消
          </Button>
          <Button type="submit" variant="primary" disabled={busy}>
            {busy ? "创建中…" : "创建目录并创建任务"}
          </Button>
        </footer>
      </form>
    </DialogShell>
  );
}
