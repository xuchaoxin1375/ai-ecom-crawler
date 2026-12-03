import { useQueryClient } from "@tanstack/react-query";
import { KeyRound, LogOut, ShieldCheck } from "lucide-react";
import { useState } from "react";
import {
  logout as logoutSession,
  rotateSystemToken,
  setSystemAccess,
  setSystemDevNoAuth,
  setSystemToken,
  type SystemInfo,
} from "../../lib/api";
import { Badge } from "../../components/ui/Badge";
import { Button } from "../../components/ui/Button";
import { InlineNotice } from "../../components/ui/InlineNotice";
import { Input } from "../../components/ui/Input";
import { Switch } from "../../components/ui/Switch";
import { formatTime } from "../../lib/format";
import { SettingsPageHeader } from "./SettingsPageHeader";
import { useSettingsOutlet } from "./settingsContext";
import {
  ConfirmDialog,
  CopyButton,
  TokenDialog,
  accessLabel,
  accessTone,
  currentOrigin,
  errorText,
  isLoopbackClient,
} from "./settingsShared";

export function AccessSettingsPage() {
  const queryClient = useQueryClient();
  const { system, readOnly, autoRefreshPaused, setAutoRefreshPaused } =
    useSettingsOutlet();
  const access = system.server;
  const lanClient = !isLoopbackClient();
  const restartFlags = `--host 0.0.0.0 --port ${access.port}`;

  const [savingAccess, setSavingAccess] = useState(false);
  const [savingDevMode, setSavingDevMode] = useState(false);
  const [rotating, setRotating] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [confirmDisable, setConfirmDisable] = useState(false);
  const [confirmRotate, setConfirmRotate] = useState(false);
  const [newToken, setNewToken] = useState<string | null>(null);
  const [tokenDialogOpen, setTokenDialogOpen] = useState(false);
  const [disabledFromLan, setDisabledFromLan] = useState(false);
  const [customKey, setCustomKey] = useState("");
  const [savingKey, setSavingKey] = useState(false);
  const [confirmCustomKey, setConfirmCustomKey] = useState(false);
  const [customKeyChanged, setCustomKeyChanged] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);

  let switchDisabledReason = "";
  if (readOnly) switchDisabledReason = "只读预览不能修改访问设置。";
  else if (disabledFromLan)
    switchDisabledReason = "局域网访问已关闭；请回到本机继续操作。";
  else if (autoRefreshPaused) switchDisabledReason = "请先重新加载页面。";
  else if (!access.lan_capable) switchDisabledReason = "当前仅监听回环地址，需重启。";
  else if (!access.token_configured) switchDisabledReason = "需要先设置访问密钥。";
  else if (savingAccess) switchDisabledReason = "正在保存访问设置。";

  let devModeDisabledReason = "";
  if (readOnly) devModeDisabledReason = "只读预览不能修改开发模式。";
  else if (lanClient) devModeDisabledReason = "只有本机回环入口可以修改此开关。";
  else if (access.dev_no_auth_forced)
    devModeDisabledReason =
      "由启动参数 --dev-no-auth 强制开启；去掉参数并重启后可在这里修改。";
  else if (savingDevMode) devModeDisabledReason = "正在保存开发模式设置。";

  function applyDevNoAuth(next: boolean) {
    if (savingDevMode || access.dev_no_auth_forced) return;
    setSavingDevMode(true);
    setError("");
    setNotice("");
    void setSystemDevNoAuth(next)
      .then((response) => {
        queryClient.setQueryData<SystemInfo>(["system"], (current) =>
          current ? { ...current, server: response.access } : current,
        );
        setNotice(
          next
            ? "本机开发免登录已开启；局域网设备仍需访问密钥。"
            : "本机开发免登录已关闭；本机请求恢复访问密钥校验。",
        );
      })
      .catch((exc) => setError(errorText(exc)))
      .finally(() => setSavingDevMode(false));
  }

  function applyAccess(next: boolean) {
    if (savingAccess) return;
    setSavingAccess(true);
    setError("");
    setNotice("");
    void setSystemAccess(next)
      .then((response) => {
        queryClient.setQueryData<SystemInfo>(["system"], (current) =>
          current ? { ...current, server: response.access } : current,
        );
        if (!next && lanClient) {
          setAutoRefreshPaused(true);
          setDisabledFromLan(true);
          setNotice(
            "局域网访问已关闭。当前页面来自局域网，刷新后将无法继续访问；请回到本机继续操作。",
          );
        } else if (next) {
          setNotice("局域网访问已开启；同一局域网设备可使用访问密钥连接。");
        } else {
          setNotice("局域网访问已关闭。");
        }
      })
      .catch((exc) => setError(errorText(exc)))
      .finally(() => setSavingAccess(false));
  }

  function rotateToken() {
    if (rotating) return;
    setRotating(true);
    setAutoRefreshPaused(true);
    setError("");
    setNotice("");
    void rotateSystemToken()
      .then((response) => {
        queryClient.setQueryData<SystemInfo>(["system"], (current) =>
          current ? { ...current, server: response.access } : current,
        );
        setNewToken(response.token);
        setTokenDialogOpen(true);
        setAutoRefreshPaused(true);
        setCustomKeyChanged(false);
        setConfirmRotate(false);
      })
      .catch((exc) => {
        setError(errorText(exc));
        setAutoRefreshPaused(false);
      })
      .finally(() => setRotating(false));
  }

  function saveCustomKey() {
    if (savingKey) return;
    if (!customKey.trim()) {
      setError("请输入访问密钥。");
      setConfirmCustomKey(false);
      return;
    }
    setSavingKey(true);
    setError("");
    setNotice("");
    void setSystemToken(customKey)
      .then((response) => {
        queryClient.setQueryData<SystemInfo>(["system"], (current) =>
          current ? { ...current, server: response.access } : current,
        );
        setCustomKey("");
        setNewToken(null);
        setTokenDialogOpen(false);
        setConfirmCustomKey(false);
        setCustomKeyChanged(true);
        setAutoRefreshPaused(true);
      })
      .catch((exc) => setError(errorText(exc)))
      .finally(() => setSavingKey(false));
  }

  function handleLogout() {
    if (loggingOut) return;
    setLoggingOut(true);
    setError("");
    void logoutSession()
      .then(() => {
        window.location.hash = "#/login";
      })
      .catch((exc) => setError(errorText(exc)))
      .finally(() => setLoggingOut(false));
  }

  function reloadPage() {
    window.location.reload();
  }

  const modeBadge = (
    <Badge tone={accessTone(access)} dot>
      {accessLabel(access)}
    </Badge>
  );

  return (
    <>
      <SettingsPageHeader
        title="访问与认证"
        description="查看访问范围、登录方式和管理本机开发免登录；局域网开关与访问密钥修改会立即生效并写入本地账本。"
      />

      {error ? (
        <InlineNotice tone="danger" title="操作未完成">
          {error}
        </InlineNotice>
      ) : null}
      {notice ? (
        <InlineNotice tone="success" title="已更新">
          {notice}
        </InlineNotice>
      ) : null}
      {newToken && !tokenDialogOpen ? (
        <InlineNotice tone="warning" title="访问密钥已更换">
          <p>新密钥只在刚才的对话框中显示；重新加载后需要在登录页输入新密钥。</p>
          <div className="mt-2 flex flex-wrap gap-2">
            <Button size="sm" onClick={() => setTokenDialogOpen(true)}>
              查看新密钥
            </Button>
            <Button size="sm" variant="primary" onClick={reloadPage}>
              重新加载
            </Button>
          </div>
        </InlineNotice>
      ) : null}
      {customKeyChanged && !newToken ? (
        <InlineNotice tone="warning" title="访问密钥已更新">
          <p>请重新加载页面，并在登录页输入新密钥。</p>
          <div className="mt-2">
            <Button size="sm" variant="primary" onClick={reloadPage}>
              重新加载
            </Button>
          </div>
        </InlineNotice>
      ) : null}

      <section className="rounded-panel border border-line bg-surface">
        <header className="border-b border-line px-4 py-4 sm:px-6">
          <div className="flex flex-wrap items-center gap-2">
            <h2 className="text-[17px] leading-6 font-semibold text-ink">访问范围</h2>
            {modeBadge}
            {readOnly ? (
              <Badge tone="warning" dot={false}>
                只读预览
              </Badge>
            ) : null}
            {access.auth_required && access.dev_no_auth_active ? (
              <Badge tone="warning" dot>
                开发免登录
              </Badge>
            ) : null}
            {access.auth_required ? (
              <Badge tone="info" dot={false}>
                登录页认证
              </Badge>
            ) : (
              <Badge tone="warning" dot={false}>
                无认证
              </Badge>
            )}
          </div>
          <p className="mt-1 max-w-3xl text-sm leading-6 text-ink-2">
            局域网开关立即生效；访问密钥只保存哈希，页面不会再次显示旧密钥。
          </p>
        </header>

        <div className="border-b border-line bg-warning-soft/30 px-4 py-4 sm:px-6">
          <div className="flex items-start justify-between gap-4">
            <div className="min-w-0">
              <div className="flex flex-wrap items-center gap-2">
                <p className="text-sm font-semibold text-ink">本机开发免登录</p>
                {access.dev_no_auth_active ? (
                  <Badge tone="warning" dot>
                    已开启
                  </Badge>
                ) : null}
              </div>
              <p className="mt-1 max-w-3xl text-sm leading-6 text-ink-2">
                仅 127.0.0.1／localhost／::1
                的请求跳过访问密钥；局域网设备仍需密钥。开发验收后请关闭。
              </p>
            </div>
            <Switch
              checked={access.dev_no_auth_active}
              disabled={Boolean(devModeDisabledReason)}
              label="本机开发免登录"
              describedBy="dev-no-auth-reason"
              onChange={applyDevNoAuth}
            />
          </div>
          {devModeDisabledReason ? (
            <p id="dev-no-auth-reason" className="mt-2 text-xs leading-5 text-ink-3">
              {devModeDisabledReason}
            </p>
          ) : null}
          {access.dev_no_auth_active && access.auth_required ? (
            <InlineNotice tone="warning" title="开发模式已开启">
              <p>
                本机请求不再校验访问密钥；局域网请求仍需登录。关闭开关或去掉
                <code className="mx-1 rounded bg-surface/70 px-1 font-mono text-[11px]">
                  --dev-no-auth
                </code>
                后重启即可恢复。
              </p>
            </InlineNotice>
          ) : null}
          {!access.token_configured ? (
            <InlineNotice tone="info" title="尚未配置访问密钥">
              当前登录本来未启用；设置访问密钥后，本机仍会保持免登录。
            </InlineNotice>
          ) : null}
        </div>

        <div className="grid divide-y divide-line lg:grid-cols-2 lg:divide-x lg:divide-y-0">
          <div
            role="group"
            aria-label="局域网访问"
            className="min-w-0 space-y-4 px-4 py-5 sm:px-6"
          >
            <div className="flex items-start justify-between gap-4">
              <div className="min-w-0">
                <p className="text-sm font-semibold text-ink">允许局域网访问</p>
                <p className="mt-1 text-sm leading-6 text-ink-2">
                  同一可信局域网内的设备可使用访问密钥连接。
                </p>
              </div>
              <Switch
                checked={access.lan_enabled}
                disabled={Boolean(switchDisabledReason)}
                label="允许局域网访问"
                describedBy="lan-access-reason"
                onChange={(next) => {
                  if (!next) {
                    setConfirmDisable(true);
                    return;
                  }
                  applyAccess(true);
                }}
              />
            </div>
            {switchDisabledReason ? (
              <p id="lan-access-reason" className="text-xs leading-5 text-ink-3">
                {switchDisabledReason}
              </p>
            ) : null}

            {!access.lan_capable ? (
              <InlineNotice tone="warning" title="当前仅监听回环地址">
                <p>页面无法把监听地址改成局域网。重启时在原启动命令上追加以下参数：</p>
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  <code className="break-all rounded-control bg-surface/70 px-2 py-1 font-mono text-xs">
                    {restartFlags}
                  </code>
                  <CopyButton value={restartFlags} label="重启参数" />
                </div>
                <p className="mt-2 text-xs">
                  访问密钥保存在本地账本；若尚未配置，请先在访问密钥区域设置。重启后页面即可开关局域网。
                </p>
              </InlineNotice>
            ) : null}

            {!access.token_configured ? (
              <InlineNotice tone="warning" title="尚未配置访问密钥">
                开启局域网前需要先设置访问密钥；设置后请保存。
              </InlineNotice>
            ) : null}

            {savingAccess ? (
              <p className="text-xs text-ink-3" role="status">
                正在保存访问设置…
              </p>
            ) : null}
            <div className="border-t border-line pt-4">
              <h3 className="text-sm font-semibold text-ink">访问地址</h3>
              <ul className="mt-2 space-y-2">
                {access.urls.map((url) => (
                  <li key={url} className="flex flex-wrap items-center gap-2">
                    <code className="break-all rounded-control bg-surface-muted px-2 py-1 font-mono text-xs text-ink-2">
                      {url}
                    </code>
                    {url.startsWith(currentOrigin()) ? (
                      <Badge tone="info" dot={false}>
                        当前
                      </Badge>
                    ) : null}
                    <CopyButton value={url} label="访问地址" />
                  </li>
                ))}
              </ul>
              <details className="mt-3 rounded-control border border-line px-3 py-2">
                <summary className="cursor-pointer text-xs font-medium text-ink-2">
                  允许的 Host（{access.allowed_hosts.length}）
                </summary>
                {access.allowed_hosts.length ? (
                  <div className="mt-2 flex flex-wrap gap-1.5">
                    {access.allowed_hosts.map((host) => (
                      <code
                        key={host}
                        className="rounded-control bg-surface-muted px-2 py-1 font-mono text-[11px] text-ink-3"
                      >
                        {host}
                      </code>
                    ))}
                  </div>
                ) : (
                  <p className="mt-2 text-xs text-ink-3">
                    没有额外的 Host；局域网能力需以非回环地址重启后建立。
                  </p>
                )}
              </details>
              <p className="mt-3 text-xs leading-5 text-ink-3">
                {!access.lan_capable
                  ? "当前仅监听回环地址；需重启后才能供其他设备访问。"
                  : access.lan_enabled
                    ? "在可信局域网内的其他设备上打开地址，再输入访问密钥。"
                    : "局域网访问已关闭，开启后其他设备才能使用地址访问。"}
              </p>
            </div>
          </div>

          <div className="min-w-0 space-y-4 px-4 py-5 sm:px-6">
            <div className="flex items-start justify-between gap-4">
              <div className="min-w-0">
                <p className="text-sm font-semibold text-ink">访问密钥</p>
                <p className="mt-1 text-sm leading-6 text-ink-2">
                  {access.token_configured
                    ? `登录页认证已启用；上次轮换 ${formatTime(
                        access.token_updated_at,
                      )}。`
                    : "未配置密钥时仅回环地址可访问；局域网访问需要密钥。"}
                </p>
              </div>
              <Button
                size="sm"
                disabled={
                  readOnly || rotating || savingAccess || savingKey || autoRefreshPaused
                }
                title={
                  readOnly
                    ? "只读预览不能修改访问密钥"
                    : autoRefreshPaused
                      ? "请先重新加载页面"
                      : undefined
                }
                onClick={() => setConfirmRotate(true)}
              >
                <KeyRound size={14} aria-hidden="true" />
                {access.token_configured ? "生成随机密钥" : "生成密钥"}
              </Button>
            </div>
            <p className="text-xs leading-5 text-ink-3">
              随机密钥只显示一次；生成后所有设备都需要用新密钥重新登录。
            </p>
            <form
              className="space-y-2"
              onSubmit={(event) => {
                event.preventDefault();
                if (!customKey.trim()) {
                  setError("请输入访问密钥。");
                  return;
                }
                setConfirmCustomKey(true);
              }}
            >
              <label
                htmlFor="custom-access-key"
                className="block text-sm font-medium text-ink"
              >
                自定义访问密钥
              </label>
              <div className="flex flex-wrap gap-2">
                <Input
                  id="custom-access-key"
                  type="password"
                  autoComplete="new-password"
                  className="min-w-0 flex-1"
                  placeholder="1–256 个字符"
                  value={customKey}
                  disabled={readOnly || autoRefreshPaused || savingKey}
                  onChange={(event) => setCustomKey(event.target.value)}
                />
                <Button
                  type="submit"
                  size="sm"
                  disabled={readOnly || autoRefreshPaused || savingKey || savingAccess}
                >
                  保存密钥
                </Button>
              </div>
              <p className="text-xs leading-5 text-ink-3">
                1–256 个字符，首尾空白会去掉；不强制大小写、数字或符号。
              </p>
            </form>
            <p className="text-xs leading-5 text-ink-3">
              密钥只保存哈希；如果丢失，可用启动参数覆盖，或在本机重新设置。
            </p>
            <div className="flex items-start gap-2 rounded-control border border-line bg-surface-muted px-3 py-2">
              <ShieldCheck
                size={15}
                className="mt-0.5 shrink-0 text-ink-3"
                aria-hidden="true"
              />
              <p className="text-xs leading-5 text-ink-3">
                局域网访问使用 HTTP
                明文，仅适合可信网络；不要做公网端口映射或反向代理暴露。
              </p>
            </div>
            {access.token_configured ? (
              <div className="flex flex-wrap items-center justify-between gap-2 border-t border-line pt-3">
                <p className="text-xs leading-5 text-ink-3">
                  {access.dev_no_auth_active && !lanClient
                    ? "开发免登录开启时，本机退出登录不会生效；关闭开发模式后再退出。"
                    : "退出只清除当前浏览器；其他设备需要重新登录时轮换密钥。"}
                </p>
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={loggingOut || (access.dev_no_auth_active && !lanClient)}
                  title={
                    access.dev_no_auth_active && !lanClient
                      ? "关闭本机开发免登录后才能退出登录"
                      : undefined
                  }
                  onClick={handleLogout}
                >
                  <LogOut size={14} aria-hidden="true" />
                  {loggingOut ? "正在退出…" : "退出登录"}
                </Button>
              </div>
            ) : null}
          </div>
        </div>
      </section>

      <section className="space-y-2 text-xs leading-5 text-ink-3">
        <p>
          访问开关和访问密钥写入本地 SQLite 账本；绑定地址、端口和允许的 Host
          由启动参数或启动时检测决定，修改后需要重启。
        </p>
        <p>
          访问密钥只保存哈希，不保存明文，也不会在日志或页面中回显。局域网访问是 HTTP
          明文；需要公网、HTTPS 或多用户权限时另做安全设计。
        </p>
      </section>

      <ConfirmDialog
        open={confirmDisable}
        title="关闭局域网访问？"
        description={
          lanClient
            ? "你正在通过局域网访问；关闭后本页会在下次请求时失去连接。其他设备也将无法访问。本机回环仍可使用，但需要访问密钥。"
            : "关闭后，同一局域网的其他设备将无法访问。本机回环仍可使用，但需要访问密钥。"
        }
        confirmLabel="关闭局域网"
        busy={savingAccess}
        destructive
        onOpenChange={setConfirmDisable}
        onConfirm={() => {
          setConfirmDisable(false);
          applyAccess(false);
        }}
      />

      <ConfirmDialog
        open={confirmRotate}
        title={access.token_configured ? "生成随机访问密钥？" : "生成访问密钥？"}
        description="所有设备都需要用新密钥重新登录；新密钥只显示一次。生成后请立即复制保存。"
        confirmLabel={access.token_configured ? "生成新密钥" : "生成密钥"}
        busy={rotating}
        onOpenChange={setConfirmRotate}
        onConfirm={rotateToken}
      />

      <ConfirmDialog
        open={confirmCustomKey}
        title="保存自定义访问密钥？"
        description="保存后旧密钥和所有设备会话立即失效；请用新密钥重新登录。"
        confirmLabel="保存新密钥"
        busy={savingKey}
        onOpenChange={setConfirmCustomKey}
        onConfirm={saveCustomKey}
      />

      <TokenDialog
        open={tokenDialogOpen}
        token={newToken}
        onOpenChange={setTokenDialogOpen}
        onReload={reloadPage}
      />
    </>
  );
}
