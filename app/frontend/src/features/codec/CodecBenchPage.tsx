import {
  useCallback,
  useEffect,
  useMemo,
  useRef,
  useState,
  type ReactNode,
} from "react";
import {
  ArrowLeft,
  ArrowRight,
  ArrowUpDown,
  Binary,
  BookOpen,
  Braces,
  Check,
  ChevronDown,
  CodeXml,
  Copy,
  Eye,
  EyeOff,
  FileInput,
  FileOutput,
  Hash,
  Link2,
  Play,
  ScanSearch,
  ShieldCheck,
  Sparkles,
  Trash2,
  Type,
  Zap,
} from "lucide-react";

import { cn } from "../../lib/cn";
import { Badge } from "../../components/ui/Badge";
import {
  Collapsible,
  CollapsibleContent,
  CollapsibleTrigger,
} from "../../components/ui/collapsible";
import { Button } from "../../components/ui/Button";
import { Checkbox, Textarea } from "../../components/ui/Input";
import { InlineNotice } from "../../components/ui/InlineNotice";
import { PageHeader } from "../../components/ui/PageHeader";
import { Switch } from "../../components/ui/Switch";
import { Tabs, type TabItem } from "../../components/ui/Tabs";
import { Toast, useToast } from "../../components/ui/Toast";
import { AgentMarkdown } from "../activity/AgentMarkdown";
import {
  backendOpFor,
  convert,
  DEFAULT_CODEC_OPTIONS,
  detectCandidates,
  md5Hex,
  shaHex,
  textStats,
  type CodecCandidate,
  type CodecDirection,
  type CodecMode,
  type CodecOptions,
} from "./codecCore";

const SETTINGS_KEY = "ecom.codec.v1";
const LIVE_LIMIT = 100_000;

function TabLabel({
  icon: Icon,
  children,
}: {
  icon: typeof ArrowRight;
  children: ReactNode;
}) {
  return (
    <span className="inline-flex items-center gap-1.5">
      <Icon size={14} aria-hidden="true" />
      {children}
    </span>
  );
}

const MODE_TABS: readonly TabItem<CodecMode>[] = [
  {
    key: "auto",
    label: <TabLabel icon={ScanSearch}>自动识别</TabLabel>,
  },
  {
    key: "url",
    label: <TabLabel icon={Link2}>URL</TabLabel>,
  },
  {
    key: "unicode",
    label: <TabLabel icon={Type}>Unicode</TabLabel>,
  },
  {
    key: "html",
    label: <TabLabel icon={CodeXml}>HTML 实体</TabLabel>,
  },
  {
    key: "escape",
    label: <TabLabel icon={Braces}>转义字符</TabLabel>,
  },
  {
    key: "base64",
    label: <TabLabel icon={Binary}>Base64</TabLabel>,
  },
  {
    key: "hex",
    label: <TabLabel icon={Hash}>Hex</TabLabel>,
  },
  {
    key: "hash",
    label: <TabLabel icon={ShieldCheck}>哈希</TabLabel>,
  },
];

const DIRECTION_TABS: readonly TabItem<CodecDirection>[] = [
  {
    key: "encode",
    label: <TabLabel icon={ArrowRight}>编码</TabLabel>,
  },
  {
    key: "decode",
    label: <TabLabel icon={ArrowLeft}>解码</TabLabel>,
  },
];

const MODE_HINTS: Record<CodecMode, string> = {
  auto: "粘贴内容后依次尝试 URL、Base64、Hex、Unicode、HTML 实体与转义序列；多种可能时在输出上方逐项切换，嵌套编码可看「综合解码」。自动识别仅支持解码。",
  url: "编码按 UTF-8 字节百分号编码；解码容错畸形 %，非法字节显示为 �。",
  unicode:
    "编码为 \\uXXXX（增补字符用代理对），反斜杠与常用控制字符转义；解码同时识别 \\u{...}、\\UXXXXXXXX 与 \\xXX。",
  html: "处理命名实体与数字实体（如 &#20320;、&copy;）；混合嵌套可到「自动识别」试综合解码。",
  escape:
    "供双引号 JS 字符串内嵌：转义引号、反斜杠、控制字符与 <>&；解码覆盖 \\xXX、\\u{...}、\\/ 与行连续。",
  base64:
    "按 UTF-8 字节处理；解码兼容 URL 安全字母表、换行与缺失填充，结果须为合法 UTF-8。",
  hex: "UTF-8 字节转十六进制；解码忽略空白、\\x 与 0x 前缀。",
  hash: "对 UTF-8 字节计算 MD5、SHA-1、SHA-256 摘要；哈希是单向的，不能还原原文。",
};

const SAMPLES: Record<string, string> = {
  "auto:decode": "caf%C3%A9+%5Cu4E2D%5Cu6587",
  "url:encode": "中文 hello/world",
  "url:decode": "caf%C3%A9+%E4%B8%AD%E6%96%87",
  "unicode:encode": "中文\\test",
  "unicode:decode": String.raw`\u4E2D\u6587 \u{1F600}`,
  "html:encode": '<a href="x">Tom & Jerry</a>',
  "html:decode": "Tom &amp; Jerry &lt;3 &#x4E2D;&#25991;",
  "escape:encode": 'say "hi" <b>',
  "escape:decode": String.raw`say \"hi\" \x41`,
  "base64:encode": "中文 hello",
  "base64:decode": "5Lit5paHIGhlbGxv",
  "hex:encode": "中文",
  "hex:decode": "e4b8ad e69687",
  "hash:encode": "abc",
  "hash:decode": "abc",
};

const HELP_MARKDOWN = [
  "### 自动识别",
  "",
  "粘贴后依次尝试 URL、Base64、Hex、Unicode、HTML 实体与转义序列；识别到多种可能时，输出上方会出现候选，可手动切换。嵌套编码（例如百分号编码里包着 `\\uXXXX`）会给出「综合解码」候选并排在首位。",
  "",
  "### 转义模式",
  "",
  "- **Unicode**：编码为 `\\uXXXX` 或代理对，解码同时识别 `\\u{...}`、`\\UXXXXXXXX` 与 `\\xNN`。",
  "- **HTML 实体**：数字实体与命名实体，例如 `&#20320;`、`&copy;`。",
  '- **转义字符**：`\\n`、`\\t`、`\\b`、`\\f`、`\\\\`、`\\"`、`\\xNN` 等，畸形或未知转义原样保留。',
  "",
  "### 编码模式",
  "",
  "- **Base64**：按 UTF-8 字节处理，解码兼容 URL-safe 与换行。",
  "- **URL**：编码使用 `encodeURIComponent` 语义，解码可把 `+` 视为空格。",
  "- **Hex**：解码忽略空格、`\\x` 与 `0x` 前缀。",
  "",
  "### 与采集规则的关系",
  "",
  "每种手动模式在上方标注对应的后端 transforms 算子（见 `docs/60`），可直接照搬到规则里；Hex 与哈希是本页独有能力，后端暂无对应算子。注意整条 URL 用 `url_decode` 会解出 `%2F`、`%3F` 改变 URL 结构，通常只用于文本片段。",
  "",
  "### HTML 预览",
  "",
  "输出含 HTML 时可开预览，在隔离框架（`sandbox`）中渲染，脚本与事件处理器被禁用，相对资源不会加载，外部图片可能仍会加载。URL 编码的片段先解码再预览。",
  "",
  "### 快捷键与数据",
  "",
  "`Ctrl/⌘ + Enter` 立即转换；`Ctrl/⌘ + Shift + X` 交换输入与输出。所有转换都在浏览器本地完成；只保存模式、方向、实时开关与选项，不保存输入内容。主体颜色在页眉切换主题（默认跟随系统，全应用生效），使用说明默认收起。",
].join("\n");

interface PersistedSettings {
  mode: CodecMode;
  direction: CodecDirection;
  live: boolean;
  options: CodecOptions;
}

function readSettings(): Partial<PersistedSettings> {
  try {
    const raw = localStorage.getItem(SETTINGS_KEY);
    if (!raw) return {};
    const parsed = JSON.parse(raw) as Partial<PersistedSettings>;
    const modeValid = MODE_TABS.some((tab) => tab.key === parsed.mode);
    return {
      mode: modeValid ? parsed.mode : undefined,
      direction:
        parsed.direction === "encode" || parsed.direction === "decode"
          ? parsed.direction
          : undefined,
      live: typeof parsed.live === "boolean" ? parsed.live : undefined,
      options: parsed.options
        ? { ...DEFAULT_CODEC_OPTIONS, ...parsed.options }
        : undefined,
    };
  } catch {
    return {};
  }
}

function OptionToggle({
  label,
  checked,
  onChange,
}: {
  label: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  return (
    <label className="flex h-9 items-center gap-2 text-sm text-ink-2">
      <Checkbox
        checked={checked}
        onChange={(event) => onChange(event.target.checked)}
      />
      {label}
    </label>
  );
}

interface HashRow {
  key: "md5" | "sha1" | "sha256";
  algo: string;
  bits: string;
  tag: string;
  tone: "warning" | "success";
}

const HASH_ROWS: HashRow[] = [
  { key: "md5", algo: "MD5", bits: "128 bit", tag: "仅校验", tone: "warning" },
  { key: "sha1", algo: "SHA-1", bits: "160 bit", tag: "已不安全", tone: "warning" },
  { key: "sha256", algo: "SHA-256", bits: "256 bit", tag: "推荐", tone: "success" },
];

type HashValues = Record<HashRow["key"], string>;

export function CodecBenchPage() {
  const { toast, showToast, dismissToast } = useToast(3000);
  const [initial] = useState(readSettings);
  const [mode, setMode] = useState<CodecMode>(initial.mode ?? "auto");
  const [direction, setDirection] = useState<CodecDirection>(
    initial.direction ?? "decode",
  );
  const [live, setLive] = useState(initial.live ?? true);
  // 主题不在本页内重复设置：主体颜色由页眉全局主题（默认跟随系统）决定。
  const [helpOpen, setHelpOpen] = useState(false);
  const [options, setOptions] = useState<CodecOptions>(
    initial.options ?? DEFAULT_CODEC_OPTIONS,
  );
  const [input, setInput] = useState("");
  const [output, setOutput] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [candidates, setCandidates] = useState<CodecCandidate[]>([]);
  const [selectedCandidateId, setSelectedCandidateId] = useState<string | null>(null);
  const [hashes, setHashes] = useState<HashValues | null>(null);
  const [previewOpen, setPreviewOpen] = useState(false);
  const [copiedTarget, setCopiedTarget] = useState<string | null>(null);
  const runSeqRef = useRef(0);

  useEffect(() => {
    try {
      localStorage.setItem(
        SETTINGS_KEY,
        JSON.stringify({
          mode,
          direction,
          live,
          options,
        } satisfies PersistedSettings),
      );
    } catch {
      // 偏好持久化不可用时仍可正常使用。
    }
  }, [mode, direction, live, options]);

  const applyConvert = useCallback(
    async (text: string): Promise<void> => {
      const seq = (runSeqRef.current += 1);
      if (!text) {
        setOutput("");
        setError(null);
        setCandidates([]);
        setSelectedCandidateId(null);
        setHashes(null);
        return;
      }
      if (mode === "hash") {
        const md5 = md5Hex(text);
        setHashes({ md5, sha1: hashes?.sha1 ?? "—", sha256: hashes?.sha256 ?? "—" });
        try {
          const [sha1, sha256] = await Promise.all([
            shaHex(text, "SHA-1"),
            shaHex(text, "SHA-256"),
          ]);
          if (seq !== runSeqRef.current) return;
          setHashes({ md5, sha1, sha256 });
          setError(null);
        } catch (caught) {
          if (seq !== runSeqRef.current) return;
          setHashes({ md5, sha1: "—", sha256: "—" });
          setError(caught instanceof Error ? caught.message : "SHA 摘要计算失败。");
        }
        return;
      }
      try {
        if (mode === "auto") {
          const list = detectCandidates(text);
          if (!list.length) {
            setCandidates([]);
            setSelectedCandidateId(null);
            setOutput("");
            setError("自动识别没有找到可解码的内容；可以手动选择具体模式再试。");
            return;
          }
          setCandidates(list);
          setSelectedCandidateId(list[0].id);
          setOutput(list[0].value);
        } else {
          setCandidates([]);
          setSelectedCandidateId(null);
          setOutput(convert(mode, direction, text, options));
        }
        setError(null);
      } catch (caught) {
        setOutput("");
        setError(caught instanceof Error ? caught.message : "转换失败。");
      }
    },
    [direction, hashes?.sha1, hashes?.sha256, mode, options],
  );

  useEffect(() => {
    if (!live || input.length > LIVE_LIMIT) return;
    const timer = window.setTimeout(() => {
      void applyConvert(input);
    }, 180);
    return () => window.clearTimeout(timer);
  }, [applyConvert, input, live]);

  const inStats = useMemo(() => textStats(input), [input]);
  const outStats = useMemo(() => textStats(output), [output]);
  const tooLongLive = live && input.length > LIVE_LIMIT;
  const selectedCandidate =
    candidates.find((c) => c.id === selectedCandidateId) ?? null;
  const displayOp =
    mode === "auto" ? (selectedCandidate?.op ?? null) : backendOpFor(mode, direction);
  const canPreview = output.includes("<");

  function pickCandidate(candidate: CodecCandidate) {
    setSelectedCandidateId(candidate.id);
    setOutput(candidate.value);
    setError(null);
  }

  function clearAll() {
    runSeqRef.current += 1;
    setInput("");
    setOutput("");
    setError(null);
    setCandidates([]);
    setSelectedCandidateId(null);
    setHashes(null);
    setPreviewOpen(false);
  }

  function fillSample() {
    const dir = mode === "auto" ? "decode" : direction;
    const sample = SAMPLES[`${mode}:${dir}`] ?? "";
    setInput(sample);
    void applyConvert(sample);
  }

  function swap() {
    if (!output) return;
    runSeqRef.current += 1;
    const nextInput = output;
    setInput(nextInput);
    setOutput("");
    setError(null);
    setHashes(null);
    if (mode !== "auto" && mode !== "hash") {
      setDirection((current) => (current === "encode" ? "decode" : "encode"));
    }
  }

  async function copyText(text: string, target: string, doneMessage: string) {
    try {
      if (navigator.clipboard?.writeText) {
        await navigator.clipboard.writeText(text);
      } else {
        const scratch = document.createElement("textarea");
        scratch.value = text;
        scratch.style.position = "fixed";
        scratch.style.opacity = "0";
        document.body.appendChild(scratch);
        scratch.select();
        document.execCommand("copy");
        scratch.remove();
      }
      setCopiedTarget(target);
      showToast("success", doneMessage);
      window.setTimeout(() => {
        setCopiedTarget((current) => (current === target ? null : current));
      }, 1600);
    } catch {
      showToast("error", "复制失败，请手动选中文本复制。");
    }
  }

  function handleKeyDown(event: React.KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      void applyConvert(input);
    } else if (
      event.key.toLowerCase() === "x" &&
      event.shiftKey &&
      (event.ctrlKey || event.metaKey)
    ) {
      event.preventDefault();
      swap();
    }
  }

  const isHash = mode === "hash";

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="工具"
        title="编解码工作台"
        description="在浏览器本地转换 URL、Unicode、HTML 实体、转义字符、Base64 与 Hex，并计算 MD5/SHA 摘要。所有处理只在本机页面内完成，不发送到服务器。"
        actions={
          <>
            <div className="flex items-center gap-2">
              <span
                id="codec-live-label"
                className="flex items-center gap-1 text-sm text-ink-2"
              >
                <Zap size={14} aria-hidden="true" />
                实时
              </span>
              <Switch
                label="实时转换"
                describedBy="codec-live-label"
                checked={live}
                onChange={setLive}
              />
            </div>
          </>
        }
      />

      <section
        className="space-y-3 rounded-panel border border-line bg-surface p-4"
        aria-label="模式与选项"
      >
        <Tabs
          items={MODE_TABS}
          value={mode}
          onChange={setMode}
          ariaLabel="编码模式"
          className="w-full"
        />
        <div className="flex flex-wrap items-start justify-between gap-x-6 gap-y-2">
          <p className="min-w-0 max-w-3xl text-sm leading-6 text-ink-2">
            {MODE_HINTS[mode]}
          </p>
          <p className="shrink-0 text-xs leading-6 text-ink-3">
            {mode === "auto" ? (
              displayOp ? (
                <>
                  选中候选对应规则算子{" "}
                  <code className="font-mono text-ink-2">{displayOp}</code>
                </>
              ) : (
                "手动模式下可查看对应的规则算子"
              )
            ) : displayOp ? (
              <>
                对应规则算子 <code className="font-mono text-ink-2">{displayOp}</code>
              </>
            ) : mode === "hex" ? (
              "后端 transforms 暂无 Hex 对应算子"
            ) : (
              "单向摘要，不对应采集算子"
            )}
          </p>
        </div>
        {!isHash && mode !== "auto" ? (
          <div className="flex flex-wrap items-center gap-x-6 gap-y-2">
            <Tabs
              items={DIRECTION_TABS}
              value={direction}
              onChange={setDirection}
              ariaLabel="转换方向"
            />
            {mode === "url" && direction === "encode" ? (
              <OptionToggle
                label="空格编为 +"
                checked={options.urlEncodePlus}
                onChange={(checked) =>
                  setOptions((current) => ({ ...current, urlEncodePlus: checked }))
                }
              />
            ) : null}
            {mode === "url" && direction === "decode" ? (
              <OptionToggle
                label="+ 解读为空格"
                checked={options.urlDecodePlus}
                onChange={(checked) =>
                  setOptions((current) => ({ ...current, urlDecodePlus: checked }))
                }
              />
            ) : null}
            {mode === "base64" && direction === "encode" ? (
              <OptionToggle
                label="URL 安全字母表（- 和 _）"
                checked={options.base64Urlsafe}
                onChange={(checked) =>
                  setOptions((current) => ({ ...current, base64Urlsafe: checked }))
                }
              />
            ) : null}
            {mode === "escape" && direction === "encode" ? (
              <OptionToggle
                label="非 ASCII 一并转义"
                checked={options.escapeNonAscii}
                onChange={(checked) =>
                  setOptions((current) => ({ ...current, escapeNonAscii: checked }))
                }
              />
            ) : null}
            {mode === "hex" && direction === "encode" ? (
              <OptionToggle
                label="空格分隔字节"
                checked={options.hexSpace}
                onChange={(checked) =>
                  setOptions((current) => ({ ...current, hexSpace: checked }))
                }
              />
            ) : null}
            {mode === "html" && direction === "encode" ? (
              <OptionToggle
                label="转义引号"
                checked={options.htmlQuote}
                onChange={(checked) =>
                  setOptions((current) => ({ ...current, htmlQuote: checked }))
                }
              />
            ) : null}
          </div>
        ) : null}
      </section>

      {error ? (
        <InlineNotice tone="danger" title="转换失败" onDismiss={() => setError(null)}>
          {error}
        </InlineNotice>
      ) : null}

      <div className="grid items-stretch gap-4 lg:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)]">
        <section
          className="flex min-w-0 flex-col gap-2 rounded-panel border border-line bg-surface p-4"
          aria-label="输入区"
        >
          <div className="flex items-center gap-2">
            <h2 className="flex items-center gap-1.5 text-sm font-semibold text-ink">
              <FileInput size={15} aria-hidden="true" />
              输入
            </h2>
            <Badge tone="neutral" dot={false}>
              UTF-8
            </Badge>
            <div className="ml-auto flex items-center gap-1">
              <Button variant="ghost" size="sm" onClick={fillSample}>
                <Sparkles size={14} aria-hidden="true" />
                示例
              </Button>
              <Button variant="ghost" size="sm" onClick={clearAll}>
                <Trash2 size={14} aria-hidden="true" />
                清空
              </Button>
            </div>
          </div>
          <Textarea
            aria-label="输入文本"
            value={input}
            onKeyDown={handleKeyDown}
            onChange={(event) => setInput(event.target.value)}
            placeholder="在此粘贴或输入文本…"
            spellCheck={false}
            autoComplete="off"
            autoCapitalize="off"
            rows={10}
            className="min-h-56 flex-1 font-mono text-[13px] leading-6 lg:min-h-72"
          />
          <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-ink-3">
            <span>
              {inStats.chars.toLocaleString()} 字符 · {inStats.bytes.toLocaleString()}{" "}
              字节
            </span>
            <span className="hidden sm:inline">Ctrl/⌘ + Enter 转换</span>
          </div>
        </section>

        <div className="flex items-center justify-center gap-2 lg:flex-col lg:py-2">
          <Button variant="primary" onClick={() => void applyConvert(input)}>
            <Play size={14} aria-hidden="true" />
            转换
          </Button>
          {!isHash ? (
            <Button variant="secondary" onClick={swap} disabled={!output}>
              <ArrowUpDown size={14} aria-hidden="true" />
              交换
            </Button>
          ) : null}
        </div>

        <section
          className="flex min-w-0 flex-col gap-2 rounded-panel border border-line bg-surface p-4"
          aria-label="输出区"
        >
          <div className="flex items-center gap-2">
            <h2 className="flex items-center gap-1.5 text-sm font-semibold text-ink">
              <FileOutput size={15} aria-hidden="true" />
              输出
            </h2>
            <Badge tone="neutral" dot={false}>
              {isHash
                ? "摘要"
                : mode === "auto"
                  ? "自动识别"
                  : direction === "encode"
                    ? "编码"
                    : "解码"}
            </Badge>
            {!isHash ? (
              <div className="ml-auto flex items-center gap-1">
                <Button
                  variant="ghost"
                  size="sm"
                  disabled={!canPreview}
                  aria-pressed={previewOpen}
                  onClick={() => setPreviewOpen((open) => !open)}
                >
                  {previewOpen ? (
                    <EyeOff size={14} aria-hidden="true" />
                  ) : (
                    <Eye size={14} aria-hidden="true" />
                  )}
                  预览
                </Button>
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={!output}
                  onClick={() => void copyText(output, "output", "输出已复制")}
                >
                  {copiedTarget === "output" ? (
                    <Check size={14} aria-hidden="true" />
                  ) : (
                    <Copy size={14} aria-hidden="true" />
                  )}
                  {copiedTarget === "output" ? "已复制" : "复制输出"}
                </Button>
              </div>
            ) : null}
          </div>

          {mode === "auto" && candidates.length > 1 ? (
            <div
              className="flex flex-wrap items-center gap-1.5"
              role="group"
              aria-label="识别候选"
            >
              <span className="text-xs text-ink-3">候选</span>
              {candidates.map((candidate) => (
                <Button
                  key={candidate.id}
                  variant={candidate.id === selectedCandidateId ? "secondary" : "ghost"}
                  size="sm"
                  aria-pressed={candidate.id === selectedCandidateId}
                  title={candidate.value}
                  onClick={() => pickCandidate(candidate)}
                >
                  {candidate.label}
                </Button>
              ))}
            </div>
          ) : null}

          {isHash ? (
            <div className="flex flex-1 flex-col justify-center gap-2">
              {HASH_ROWS.map((row) => {
                const value = hashes?.[row.key] ?? "—";
                return (
                  <div
                    key={row.key}
                    className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-control border border-line bg-surface-muted px-3 py-2"
                  >
                    <span className="text-sm font-semibold text-ink">{row.algo}</span>
                    <Badge tone={row.tone} dot={false}>
                      {row.tag}
                    </Badge>
                    <span className="text-xs text-ink-3">{row.bits}</span>
                    <Button
                      variant="ghost"
                      size="sm"
                      disabled={value === "—" || !input}
                      aria-label={`复制 ${row.algo} 摘要`}
                      onClick={() =>
                        void copyText(value, row.key, `${row.algo} 摘要已复制`)
                      }
                    >
                      {copiedTarget === row.key ? (
                        <Check size={14} aria-hidden="true" />
                      ) : (
                        <Copy size={14} aria-hidden="true" />
                      )}
                    </Button>
                    <code className="min-w-0 flex-1 break-all font-mono text-[13px] text-ink">
                      {value}
                    </code>
                  </div>
                );
              })}
              <p className="text-xs leading-5 text-ink-3">
                计算输入的 UTF-8 字节摘要，转换在浏览器本地完成；SHA-256
                适合需要安全性的场景，MD5 与 SHA-1 只适合旧系统兼容或非安全校验。
              </p>
            </div>
          ) : (
            <>
              <Textarea
                aria-label="输出结果"
                value={output}
                readOnly
                onKeyDown={handleKeyDown}
                placeholder="结果会显示在这里"
                spellCheck={false}
                rows={10}
                className="min-h-56 flex-1 font-mono text-[13px] leading-6 lg:min-h-72"
              />
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs text-ink-3">
                <span>
                  {outStats.chars.toLocaleString()} 字符 ·{" "}
                  {outStats.bytes.toLocaleString()} 字节
                </span>
                <span>只读 · 可复制</span>
              </div>
              {previewOpen && canPreview ? (
                <div className="space-y-1.5">
                  <p className="text-xs text-ink-3">
                    HTML 预览 · 脚本已禁用，外部图片可能仍会加载
                  </p>
                  <iframe
                    title="HTML 预览"
                    sandbox=""
                    referrerPolicy="no-referrer"
                    srcDoc={output}
                    className="h-64 w-full rounded-control border border-line bg-surface"
                  />
                </div>
              ) : null}
            </>
          )}
        </section>
      </div>

      <p className="text-xs leading-5 text-ink-3">
        {tooLongLive
          ? "输入过长，已暂停实时转换；点击「转换」手动执行。"
          : "实时转换在停止输入约 180ms 后执行；输入处于当前页内存，模式与选项会保存在本机浏览器，输入内容不会持久化。"}
      </p>

      <Collapsible open={helpOpen} onOpenChange={setHelpOpen}>
        <section
          className="rounded-panel border border-line bg-surface p-4 sm:p-5"
          aria-labelledby="codec-help-title"
        >
          <div className="flex items-center justify-between gap-3">
            <h2
              id="codec-help-title"
              className="flex items-center gap-2 text-base font-semibold text-ink"
            >
              <BookOpen size={16} aria-hidden="true" />
              使用说明
            </h2>
            <CollapsibleTrigger asChild>
              <Button variant="ghost" size="sm">
                {helpOpen ? "收起说明" : "查看说明"}
                <ChevronDown
                  size={14}
                  aria-hidden="true"
                  className={cn(
                    "transition-transform duration-200 motion-reduce:transition-none",
                    helpOpen && "rotate-180",
                  )}
                />
              </Button>
            </CollapsibleTrigger>
          </div>
          <CollapsibleContent>
            <div className="codec-help mt-3 sm:columns-2 sm:gap-10 [&>*]:mb-0">
              <AgentMarkdown text={HELP_MARKDOWN} />
            </div>
          </CollapsibleContent>
        </section>
      </Collapsible>

      <Toast toast={toast} onDismiss={dismissToast} />
    </div>
  );
}
