import { useQuery } from "@tanstack/react-query";
import { Download, Trash2, Upload } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { downloadDiagnostics, getTrashSummary } from "../../lib/api";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { formatBytes, formatNumber, formatTime } from "../../lib/format";
import { BuildTraceLimitsSettings } from "./BuildTraceLimitsSettings";
import { PreferencesTransferDialog } from "./PreferencesTransferDialog";
import { SettingsPageHeader } from "./SettingsPageHeader";
import { useSettingsOutlet } from "./settingsContext";
import { CopyButton } from "./settingsShared";

function PathRow({
  label,
  value,
  copyLabel,
}: {
  label: string;
  value: string | null;
  copyLabel: string;
}) {
  return (
    <div className="flex flex-col gap-2 px-4 py-3 sm:flex-row sm:items-start sm:justify-between sm:px-6">
      <dt className="shrink-0 text-sm text-ink-3">{label}</dt>
      <dd className="flex min-w-0 items-start gap-2 sm:max-w-[75%] sm:justify-end">
        <code className="break-all rounded-control bg-surface-muted px-2 py-1 font-mono text-xs text-ink-2">
          {value || "未配置"}
        </code>
        {value ? <CopyButton value={value} label={copyLabel} /> : null}
      </dd>
    </div>
  );
}

export function DataSettingsPage() {
  const { system: data, readOnly } = useSettingsOutlet();
  const [transfer, setTransfer] = useState<"export" | "import" | null>(null);
  const [diagnosing, setDiagnosing] = useState(false);
  const [diagnosticError, setDiagnosticError] = useState("");
  const [diagnosticNotice, setDiagnosticNotice] = useState("");
  const trashQuery = useQuery({
    queryKey: ["trash-summary"],
    queryFn: ({ signal }) => getTrashSummary(signal),
    refetchOnWindowFocus: false,
  });

  async function handleDiagnostics(): Promise<void> {
    setDiagnosing(true);
    setDiagnosticError("");
    setDiagnosticNotice("");
    try {
      const { blob, filename } = await downloadDiagnostics();
      const url = URL.createObjectURL(blob);
      const link = document.createElement("a");
      link.href = url;
      link.download = filename;
      document.body.append(link);
      link.click();
      link.remove();
      URL.revokeObjectURL(url);
      setDiagnosticNotice(`已下载 ${filename}`);
    } catch (error) {
      setDiagnosticError(error instanceof Error ? error.message : String(error));
    } finally {
      setDiagnosing(false);
    }
  }

  return (
    <>
      <SettingsPageHeader
        title="数据与环境"
        description="查看数据库、输出和规则路径，管理回收站，核对运行环境，并调整构建 trace 保留限制。"
      />

      <div className="grid gap-6 lg:grid-cols-2">
        <section className="rounded-panel border border-line bg-surface">
          <header className="border-b border-line px-4 py-4 sm:px-6">
            <h2 className="text-[17px] leading-6 font-semibold text-ink">数据与路径</h2>
            <p className="mt-1 text-sm leading-6 text-ink-2">
              用户主目录折叠为 ~；修改路径需要重启或迁移数据。
            </p>
          </header>
          <dl className="divide-y divide-line">
            <PathRow label="数据库" value={data.paths.db} copyLabel="数据库路径" />
            <PathRow
              label="输出目录"
              value={data.paths.out_root}
              copyLabel="输出目录路径"
            />
            <PathRow
              label="规则目录"
              value={data.paths.rules_dir}
              copyLabel="规则目录路径"
            />
            <PathRow
              label="日志目录"
              value={data.paths.log_dir}
              copyLabel="日志目录路径"
            />
          </dl>
          <div className="border-t border-line px-4 py-3 sm:px-6">
            <div className="flex flex-wrap items-center justify-between gap-3">
              <div className="min-w-0">
                <p className="flex items-center gap-1.5 text-sm text-ink-3">
                  <Trash2 size={14} aria-hidden="true" />
                  回收站
                </p>
                {trashQuery.isPending ? (
                  <p className="mt-1 text-xs text-ink-3">正在读取回收站…</p>
                ) : trashQuery.isError ? (
                  <p className="mt-1 text-xs text-danger">回收站状态读取失败。</p>
                ) : trashQuery.data ? (
                  <p className="mt-1 text-xs leading-5 text-ink-2">
                    {formatNumber(trashQuery.data.items)} 项 ·{" "}
                    {formatBytes(trashQuery.data.bytes)}
                    {trashQuery.data.next_expires_at
                      ? ` · 最近 ${formatTime(trashQuery.data.next_expires_at)} 到期`
                      : ""}
                  </p>
                ) : null}
              </div>
              <Button asChild size="sm" variant="secondary">
                <Link to="/settings/trash">打开回收站</Link>
              </Button>
            </div>
            {trashQuery.data?.quota_exceeded ? (
              <p className="mt-2 rounded-control bg-warning-soft px-2 py-1.5 text-[11px] leading-5 text-warning">
                回收站占用已超过容量提示阈值；可在回收站清理旧条目。
              </p>
            ) : null}
          </div>
        </section>

        <section className="rounded-panel border border-line bg-surface">
          <header className="border-b border-line px-4 py-4 sm:px-6">
            <h2 className="text-[17px] leading-6 font-semibold text-ink">环境与版本</h2>
            <p className="mt-1 text-sm leading-6 text-ink-2">
              应用、Python 和运行开关的当前状态。
            </p>
          </header>
          <dl className="divide-y divide-line">
            <div className="flex items-center justify-between gap-4 px-4 py-3 sm:px-6">
              <dt className="text-sm text-ink-3">应用版本</dt>
              <dd className="font-mono text-xs text-ink-2">{data.version}</dd>
            </div>
            <div className="flex items-center justify-between gap-4 px-4 py-3 sm:px-6">
              <dt className="text-sm text-ink-3">Python</dt>
              <dd className="font-mono text-xs text-ink-2">{data.runtime.python}</dd>
            </div>
            <div className="flex items-start justify-between gap-4 px-4 py-3 sm:px-6">
              <dt className="shrink-0 text-sm text-ink-3">操作系统</dt>
              <dd className="break-words text-right font-mono text-xs text-ink-2">
                {data.runtime.platform}
              </dd>
            </div>
            <div className="flex items-center justify-between gap-4 px-4 py-3 sm:px-6">
              <dt className="text-sm text-ink-3">启动时间</dt>
              <dd className="text-xs text-ink-2">{formatTime(data.started_at)}</dd>
            </div>
            <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-3 sm:px-6">
              <dt className="text-sm text-ink-3">运行开关</dt>
              <dd className="flex flex-wrap justify-end gap-1.5">
                <Badge tone={readOnly ? "warning" : "success"} dot={false}>
                  {readOnly ? "只读预览" : "可写"}
                </Badge>
                <Badge
                  tone={data.runtime.builds_available ? "success" : "neutral"}
                  dot={false}
                >
                  {data.runtime.builds_available ? "构建可用" : "构建停用"}
                </Badge>
                <Badge
                  tone={data.runtime.rules_configured ? "success" : "warning"}
                  dot={false}
                >
                  {data.runtime.rules_configured ? "规则已配置" : "无规则目录"}
                </Badge>
              </dd>
            </div>
          </dl>
        </section>
      </div>

      <BuildTraceLimitsSettings readOnly={readOnly} />

      <section className="rounded-panel border border-line bg-surface">
        <header className="border-b border-line px-4 py-4 sm:px-6">
          <h2 className="text-[17px] leading-6 font-semibold text-ink">配置迁移</h2>
          <p className="mt-1 text-sm leading-6 text-ink-2">
            导出或导入模型池、接入预算、采集计划和预览设置。文件不包含访问密钥、路径、任务数据或
            OpenCode 凭据。
          </p>
        </header>
        <div className="flex flex-wrap gap-2 px-4 py-4 sm:px-6">
          <Button size="sm" variant="secondary" onClick={() => setTransfer("export")}>
            <Download size={14} aria-hidden="true" />
            导出配置
          </Button>
          <Button
            size="sm"
            variant="primary"
            disabled={readOnly}
            onClick={() => setTransfer("import")}
          >
            <Upload size={14} aria-hidden="true" />
            导入配置
          </Button>
        </div>
      </section>

      <section className="rounded-panel border border-line bg-surface">
        <header className="border-b border-line px-4 py-4 sm:px-6">
          <h2 className="text-[17px] leading-6 font-semibold text-ink">运行诊断</h2>
          <p className="mt-1 text-sm leading-6 text-ink-2">
            下载最近的健康摘要、应用日志、访问日志和启动记录。诊断包不包含数据库、规则、
            商品 CSV、Cookie 或访问密钥；任务或构建证据可从对应详情页单独下载。
          </p>
        </header>
        <div className="flex flex-wrap items-center gap-2 px-4 py-4 sm:px-6">
          <Button
            size="sm"
            variant="secondary"
            onClick={() => void handleDiagnostics()}
            disabled={diagnosing}
          >
            <Download size={14} aria-hidden="true" />
            {diagnosing ? "打包中…" : "下载诊断包"}
          </Button>
          {!data.logs.file_logging ? (
            <span className="text-xs leading-5 text-warning">
              文件日志未启用，诊断包可能只有控制台之外的部分证据。
            </span>
          ) : null}
        </div>
        {diagnosticNotice ? (
          <p className="px-4 pb-4 text-xs leading-5 text-success sm:px-6" role="status">
            {diagnosticNotice}
          </p>
        ) : null}
        {diagnosticError ? (
          <p className="px-4 pb-4 text-xs leading-5 text-danger sm:px-6" role="alert">
            {diagnosticError}
          </p>
        ) : null}
      </section>

      <section className="space-y-2 text-xs leading-5 text-ink-3">
        <p>
          路径来自启动配置；需要在系统层面迁移数据时，先停止服务并备份账本与输出目录。
        </p>
        <p>回收站条目按保留期清理；彻底删除不可恢复，清理前先确认不再需要还原。</p>
      </section>

      {transfer !== null ? (
        <PreferencesTransferDialog
          open
          onOpenChange={(open) => {
            if (!open) setTransfer(null);
          }}
          initialTab={transfer}
          canImport={!readOnly}
        />
      ) : null}
    </>
  );
}
