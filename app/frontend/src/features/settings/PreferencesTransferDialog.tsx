import * as Dialog from "@radix-ui/react-dialog";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Download, Upload, X } from "lucide-react";
import { useState } from "react";

import { Button } from "../../components/ui/Button";
import { InlineNotice } from "../../components/ui/InlineNotice";
import {
  exportPreferences,
  getBuildConfig,
  importPreferences,
  validatePreferences,
  type BuildConfig,
  type PreferenceIssue,
  type PreferenceSection,
  type PreferencesBundle,
  type PreferencesSections,
  type PreferencesValidation,
} from "../../lib/api";

const SECTION_ORDER: PreferenceSection[] = [
  "model_pool",
  "build_budget",
  "collection_policy",
  "preview_settings",
  "image_proxy",
];

const MODEL_SECTIONS = new Set<PreferenceSection>(["model_pool", "build_budget"]);

const DEFAULT_EXPORT_SELECTION: PreferenceSection[] = [
  "model_pool",
  "build_budget",
  "collection_policy",
  "preview_settings",
];

const SECTION_LABELS: Record<PreferenceSection, string> = {
  model_pool: "模型池与默认模型",
  build_budget: "模型接入预算",
  collection_policy: "采集计划",
  preview_settings: "列表与预览",
  image_proxy: "图片代理",
};

const SECTION_HINTS: Record<PreferenceSection, string> = {
  model_pool: "模型引用和固定默认项；不包含 API Key。",
  build_budget: "模型会话时限和 token 预算；null 表示使用服务默认。",
  collection_policy: "正式采集上限、默认站点 RPS 和并发。",
  preview_settings: "缩略图、实时预览条数和来源链接行为。",
  image_proxy: "与设备网络相关，默认不导出；导入前请确认地址可用。",
};

const MAX_BYTES = 1024 * 1024;

interface PreferencesTransferDialogProps {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  initialTab?: "export" | "import";
  initialSections?: PreferenceSection[];
  buildConfig?: BuildConfig;
  canImport?: boolean;
}

function isBundle(value: unknown): value is PreferencesBundle {
  if (!value || typeof value !== "object") return false;
  const item = value as Partial<PreferencesBundle>;
  return (
    item.schema === "ai-ecom-crawler.preferences" &&
    item.version === 1 &&
    typeof item.sections === "object" &&
    item.sections !== null
  );
}

function issueText(issues: PreferenceIssue[]): string {
  return issues
    .map((item) => (item.section ? `${item.section}：${item.message}` : item.message))
    .join("；");
}

function sectionDetail(name: PreferenceSection, sections: PreferencesSections): string {
  switch (name) {
    case "model_pool":
      return `${sections.model_pool?.refs.length ?? 0} 个模型`;
    case "build_budget":
      return sections.build_budget ? "自定义预算" : "使用服务默认";
    case "collection_policy":
      return sections.collection_policy?.formal_unlimited
        ? "正式采集不限"
        : `正式上限 ${sections.collection_policy?.formal_max_products ?? "?"} 件`;
    case "preview_settings":
      return sections.preview_settings?.thumbnails_enabled
        ? "缩略图开启"
        : "缩略图关闭";
    case "image_proxy":
      return sections.image_proxy?.mode ?? "auto";
  }
}

function presentSections(bundle: PreferencesBundle | null): PreferenceSection[] {
  if (!bundle) return [];
  return SECTION_ORDER.filter((name) => name in bundle.sections);
}

export function PreferencesTransferDialog({
  open,
  onOpenChange,
  initialTab = "export",
  initialSections,
  buildConfig,
  canImport = true,
}: PreferencesTransferDialogProps) {
  const queryClient = useQueryClient();
  const configQuery = useQuery({
    queryKey: ["build-config"],
    queryFn: ({ signal }) => getBuildConfig(signal),
    enabled: open && buildConfig === undefined,
    staleTime: 30_000,
  });
  const config = buildConfig ?? configQuery.data;
  const modelAvailable = Boolean(config?.available);
  const modelSource = config?.model_pool_source;

  const [tab, setTab] = useState<"export" | "import">(initialTab);
  const [exportSelected, setExportSelected] = useState<Set<PreferenceSection>>(
    new Set(initialSections ?? DEFAULT_EXPORT_SELECTION),
  );
  const [exporting, setExporting] = useState(false);
  const [exportNotice, setExportNotice] = useState("");
  const [exportError, setExportError] = useState("");

  const [file, setFile] = useState<File | null>(null);
  const [bundle, setBundle] = useState<PreferencesBundle | null>(null);
  const [fileError, setFileError] = useState("");
  const [importSelected, setImportSelected] = useState<Set<PreferenceSection>>(
    new Set(),
  );
  const [validating, setValidating] = useState(false);
  const [validation, setValidation] = useState<PreferencesValidation | null>(null);
  const [importing, setImporting] = useState(false);
  const [importError, setImportError] = useState("");
  const [importResult, setImportResult] = useState<{
    backup: string;
    applied: PreferenceSection[];
    warnings: PreferenceIssue[];
  } | null>(null);

  function toggleExport(name: PreferenceSection): void {
    setExportNotice("");
    setExportError("");
    setExportSelected((current) => {
      const next = new Set(current);
      if (next.has(name)) next.delete(name);
      else next.add(name);
      return next;
    });
  }

  function toggleImport(name: PreferenceSection): void {
    setValidation(null);
    setImportError("");
    setImportResult(null);
    setImportSelected((current) => {
      const next = new Set(current);
      if (next.has(name)) next.delete(name);
      else next.add(name);
      return next;
    });
  }

  async function handleExport(): Promise<void> {
    const selected = SECTION_ORDER.filter(
      (name) =>
        exportSelected.has(name) && (!MODEL_SECTIONS.has(name) || modelAvailable),
    );
    if (selected.length === 0) {
      setExportError("至少选择一个配置分区。");
      return;
    }
    setExporting(true);
    setExportError("");
    setExportNotice("");
    try {
      const { blob, filename } = await exportPreferences(selected);
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.append(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      setExportNotice(`已下载 ${filename}`);
    } catch (error) {
      setExportError(error instanceof Error ? error.message : String(error));
    } finally {
      setExporting(false);
    }
  }

  async function handleFile(next: File | null): Promise<void> {
    setFile(next);
    setBundle(null);
    setFileError("");
    setValidation(null);
    setImportError("");
    setImportResult(null);
    if (!next) return;
    if (next.size > MAX_BYTES) {
      setFileError("文件超过 1 MiB 限制。");
      return;
    }
    try {
      const parsed: unknown = JSON.parse(await next.text());
      if (!isBundle(parsed)) {
        setFileError("不是有效的配置偏好文件，或版本不受支持。");
        return;
      }
      const present = presentSections(parsed);
      if (present.length === 0) {
        setFileError("文件没有可导入的配置分区。");
        return;
      }
      setBundle(parsed);
      setImportSelected(
        new Set(present.filter((name) => !MODEL_SECTIONS.has(name) || modelAvailable)),
      );
    } catch (error) {
      setFileError(
        error instanceof Error ? `读取文件失败：${error.message}` : "读取文件失败。",
      );
    }
  }

  async function handleValidate(): Promise<void> {
    if (!bundle) {
      setImportError("请先选择配置文件。");
      return;
    }
    const selected = SECTION_ORDER.filter(
      (name) => importSelected.has(name) && name in (bundle.sections as object),
    );
    if (selected.length === 0) {
      setImportError("至少选择一个要导入的分区。");
      return;
    }
    setValidating(true);
    setImportError("");
    setImportResult(null);
    try {
      const result = await validatePreferences(bundle, selected);
      setValidation(result);
    } catch (error) {
      setImportError(error instanceof Error ? error.message : String(error));
    } finally {
      setValidating(false);
    }
  }

  async function handleImport(): Promise<void> {
    if (!bundle || !validation?.valid) return;
    const selected = SECTION_ORDER.filter((name) => importSelected.has(name));
    setImporting(true);
    setImportError("");
    try {
      const result = await importPreferences(bundle, selected);
      setImportResult(result);
      setValidation(null);
      for (const key of [
        ["build-config"],
        ["collection-policy"],
        ["image-proxy"],
        ["preview-settings"],
        ["system"],
      ]) {
        void queryClient.invalidateQueries({ queryKey: key });
      }
    } catch (error) {
      setImportError(error instanceof Error ? error.message : String(error));
    } finally {
      setImporting(false);
    }
  }

  const importable = presentSections(bundle);
  const effectiveExportSelected = SECTION_ORDER.filter(
    (name) => exportSelected.has(name) && (!MODEL_SECTIONS.has(name) || modelAvailable),
  );
  const modelSelectionWarning =
    modelSource === "env" &&
    SECTION_ORDER.some((name) => MODEL_SECTIONS.has(name) && exportSelected.has(name));

  return (
    <Dialog.Root open={open} onOpenChange={onOpenChange}>
      <Dialog.Portal>
        <Dialog.Overlay className="animate-overlay-in fixed inset-0 z-50 bg-ink/35" />
        <Dialog.Content className="animate-dialog-in fixed left-1/2 top-1/2 z-50 max-h-[calc(100dvh-32px)] w-[min(680px,calc(100vw-24px))] -translate-x-1/2 -translate-y-1/2 overflow-y-auto rounded-overlay border border-line bg-surface shadow-overlay">
          <div className="flex items-start justify-between gap-4 border-b border-line px-5 py-4">
            <div>
              <Dialog.Title className="text-lg leading-7 font-semibold text-ink">
                配置迁移
              </Dialog.Title>
              <Dialog.Description className="mt-1 text-sm leading-6 text-ink-2">
                导出可移植偏好，或从另一台设备导入。不会包含访问密钥、路径和任务数据。
              </Dialog.Description>
            </div>
            <Dialog.Close asChild>
              <button
                type="button"
                className="flex h-8 w-8 shrink-0 items-center justify-center rounded-control text-ink-3 hover:bg-surface-muted hover:text-ink"
                aria-label="关闭配置迁移"
              >
                <X size={16} aria-hidden="true" />
              </button>
            </Dialog.Close>
          </div>

          <div className="px-5 py-4">
            <div
              role="tablist"
              aria-label="配置迁移方式"
              className="mb-4 inline-flex rounded-control border border-line bg-surface-muted p-0.5"
            >
              <button
                type="button"
                role="tab"
                aria-selected={tab === "export"}
                className={`rounded-control px-3 py-1.5 text-sm ${
                  tab === "export" ? "bg-surface text-ink shadow-sm" : "text-ink-3"
                }`}
                onClick={() => setTab("export")}
              >
                导出
              </button>
              <button
                type="button"
                role="tab"
                aria-selected={tab === "import"}
                disabled={!canImport}
                className={`rounded-control px-3 py-1.5 text-sm disabled:opacity-50 ${
                  tab === "import" ? "bg-surface text-ink shadow-sm" : "text-ink-3"
                }`}
                onClick={() => setTab("import")}
              >
                导入
              </button>
            </div>

            {tab === "export" ? (
              <div className="space-y-4">
                <p className="text-sm leading-6 text-ink-2">
                  勾选要带走的配置分区。模型引用不包含 API Key；目标设备仍需配置
                  OpenCode provider。
                </p>
                <div className="divide-y divide-line rounded-panel border border-line">
                  {SECTION_ORDER.map((name) => {
                    const disabled = MODEL_SECTIONS.has(name) && !modelAvailable;
                    return (
                      <label
                        key={name}
                        className={`flex gap-3 px-4 py-3 ${
                          disabled ? "opacity-60" : "cursor-pointer"
                        }`}
                      >
                        <input
                          type="checkbox"
                          className="mt-1 h-4 w-4 shrink-0"
                          checked={exportSelected.has(name) && !disabled}
                          disabled={disabled}
                          onChange={() => toggleExport(name)}
                        />
                        <span className="min-w-0">
                          <span className="block text-sm font-medium text-ink">
                            {SECTION_LABELS[name]}
                          </span>
                          <span className="mt-0.5 block text-xs leading-5 text-ink-3">
                            {SECTION_HINTS[name]}
                          </span>
                          {disabled ? (
                            <span className="mt-1 block text-xs leading-5 text-warning">
                              构建服务未启用，暂时不能导出模型配置。
                            </span>
                          ) : null}
                        </span>
                      </label>
                    );
                  })}
                </div>
                {modelSelectionWarning ? (
                  <InlineNotice tone="warning">
                    当前模型池来自环境变量；导出的值在导入后会成为页面配置。
                  </InlineNotice>
                ) : null}
                {exportError ? (
                  <InlineNotice tone="danger">{exportError}</InlineNotice>
                ) : null}
                {exportNotice ? (
                  <p role="status" className="text-sm text-success">
                    {exportNotice}
                  </p>
                ) : null}
                <div className="flex justify-end">
                  <Button
                    type="button"
                    variant="primary"
                    disabled={exporting || effectiveExportSelected.length === 0}
                    onClick={() => void handleExport()}
                  >
                    <Download size={14} aria-hidden="true" />
                    {exporting ? "导出中…" : "导出 JSON"}
                  </Button>
                </div>
              </div>
            ) : (
              <div className="space-y-4">
                {!canImport ? (
                  <InlineNotice tone="warning">
                    当前服务为只读或构建配置不可编辑，不能导入配置；仍可导出。
                  </InlineNotice>
                ) : null}
                <label className="block space-y-2 text-sm text-ink">
                  <span className="font-medium">选择偏好文件</span>
                  <input
                    type="file"
                    accept=".json,application/json"
                    disabled={!canImport}
                    className="block w-full max-w-full rounded-control border border-line bg-surface px-3 py-2 text-sm file:mr-3 file:rounded-control file:border-0 file:bg-surface-muted file:px-3 file:py-1.5 file:text-xs file:text-ink"
                    onChange={(event) =>
                      void handleFile(event.currentTarget.files?.[0] ?? null)
                    }
                  />
                  {file ? (
                    <span className="block text-xs text-ink-3">
                      已选择：{file.name}
                    </span>
                  ) : null}
                </label>
                {fileError ? (
                  <InlineNotice tone="danger">{fileError}</InlineNotice>
                ) : null}
                {bundle ? (
                  <div className="divide-y divide-line rounded-panel border border-line">
                    {importable.map((name) => {
                      const disabled =
                        !canImport || (MODEL_SECTIONS.has(name) && !modelAvailable);
                      return (
                        <label
                          key={name}
                          className={`flex gap-3 px-4 py-3 ${
                            disabled ? "opacity-60" : "cursor-pointer"
                          }`}
                        >
                          <input
                            type="checkbox"
                            className="mt-1 h-4 w-4 shrink-0"
                            checked={importSelected.has(name) && !disabled}
                            disabled={disabled}
                            onChange={() => toggleImport(name)}
                          />
                          <span className="min-w-0">
                            <span className="block text-sm font-medium text-ink">
                              {SECTION_LABELS[name]}
                            </span>
                            <span className="mt-0.5 block text-xs leading-5 text-ink-3">
                              {sectionDetail(name, bundle.sections)}
                            </span>
                            {disabled && MODEL_SECTIONS.has(name) ? (
                              <span className="mt-1 block text-xs leading-5 text-warning">
                                构建服务未启用，暂时不能导入模型配置。
                              </span>
                            ) : null}
                          </span>
                        </label>
                      );
                    })}
                  </div>
                ) : null}
                {validation ? (
                  <div className="space-y-3">
                    {validation.valid ? (
                      <InlineNotice tone="success" title="校验通过">
                        将覆盖{" "}
                        {
                          SECTION_ORDER.filter((name) => importSelected.has(name))
                            .length
                        }{" "}
                        个分区。导入前会自动备份当前选中配置。
                      </InlineNotice>
                    ) : (
                      <InlineNotice tone="danger" title="配置校验失败">
                        {issueText(validation.errors)}
                      </InlineNotice>
                    )}
                    {validation.warnings.length ? (
                      <InlineNotice tone="warning" title="提醒">
                        {issueText(validation.warnings)}
                      </InlineNotice>
                    ) : null}
                  </div>
                ) : null}
                {importError ? (
                  <InlineNotice tone="danger">{importError}</InlineNotice>
                ) : null}
                {importResult ? (
                  <InlineNotice tone="success" title="导入完成">
                    已应用：{importResult.applied.join("、")}
                    <span className="mt-1 block break-all text-xs">
                      备份：{importResult.backup}
                    </span>
                    {importResult.warnings.length ? (
                      <span className="mt-1 block text-xs">
                        {issueText(importResult.warnings)}
                      </span>
                    ) : null}
                  </InlineNotice>
                ) : null}
                <div className="flex flex-wrap justify-end gap-2">
                  <Button
                    type="button"
                    variant="secondary"
                    disabled={!bundle || !canImport || validating || importing}
                    onClick={() => void handleValidate()}
                  >
                    {validating ? "校验中…" : "校验并预览"}
                  </Button>
                  <Button
                    type="button"
                    variant="primary"
                    disabled={!bundle || !canImport || !validation?.valid || importing}
                    onClick={() => void handleImport()}
                  >
                    <Upload size={14} aria-hidden="true" />
                    {importing ? "导入中…" : "导入选中分区"}
                  </Button>
                </div>
              </div>
            )}
          </div>
        </Dialog.Content>
      </Dialog.Portal>
    </Dialog.Root>
  );
}
