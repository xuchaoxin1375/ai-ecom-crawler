import type { ManualTransform } from "../../lib/api";

export type TransformGroup = "文本清理" | "截取替换" | "条件过滤" | "编码解码";

export interface TransformOption {
  op: string;
  label: string;
  group: TransformGroup;
  hint: string;
}

export const TRANSFORM_OPTIONS: TransformOption[] = [
  {
    op: "trim",
    label: "去除首尾空白",
    group: "文本清理",
    hint: "trim：去掉值首尾的空白字符。",
  },
  {
    op: "collapse_whitespace",
    label: "合并连续空白",
    group: "文本清理",
    hint: "把连续空白合并成一个空格。",
  },
  {
    op: "replace_literals",
    label: "替换字面量",
    group: "文本清理",
    hint: "按精确文本成对替换，如逗号小数转点。",
  },
  {
    op: "regex_replace",
    label: "正则替换",
    group: "截取替换",
    hint: "例如 [^0-9,.-] 替换为空可清洗货币符号。",
  },
  {
    op: "strip_prefix",
    label: "去除前缀",
    group: "截取替换",
    hint: "去掉开头的固定前缀。",
  },
  {
    op: "strip_suffix",
    label: "去除后缀",
    group: "截取替换",
    hint: "去掉结尾的固定后缀。",
  },
  { op: "prefix", label: "添加前缀", group: "截取替换", hint: "在值前拼接固定文本。" },
  { op: "suffix", label: "添加后缀", group: "截取替换", hint: "在值后拼接固定文本。" },
  {
    op: "max_length",
    label: "限制长度",
    group: "截取替换",
    hint: "超过长度时该来源作废并尝试下一条。",
  },
  {
    op: "reject_if",
    label: "拒绝匹配",
    group: "条件过滤",
    hint: "值匹配正则时作废该来源，继续回退。",
  },
  {
    op: "accept_if",
    label: "仅接受匹配",
    group: "条件过滤",
    hint: "值不匹配正则时作废该来源。",
  },
  {
    op: "html_encode",
    label: "HTML 转义",
    group: "编码解码",
    hint: "HTML 特殊字符转义。",
  },
  {
    op: "html_decode",
    label: "HTML 反转义",
    group: "编码解码",
    hint: "还原 HTML 实体。",
  },
  {
    op: "url_encode",
    label: "URL 编码",
    group: "编码解码",
    hint: "对文本做 URL 百分号编码。",
  },
  {
    op: "url_decode",
    label: "URL 解码",
    group: "编码解码",
    hint: "还原 URL 百分号编码。",
  },
  {
    op: "unicode_encode",
    label: "Unicode 转义",
    group: "编码解码",
    hint: "把字符转成 \\uXXXX 转义。",
  },
  {
    op: "unicode_decode",
    label: "Unicode 还原",
    group: "编码解码",
    hint: "还原 \\uXXXX 等转义序列。",
  },
  {
    op: "js_string_encode",
    label: "JS 字符串转义",
    group: "编码解码",
    hint: "转义 JS 字符串特殊字符。",
  },
  {
    op: "js_string_decode",
    label: "JS 字符串还原",
    group: "编码解码",
    hint: "还原 JS 字符串转义。",
  },
  {
    op: "base64_encode",
    label: "Base64 编码",
    group: "编码解码",
    hint: "按指定字符编码做 Base64 编码。",
  },
  {
    op: "base64_decode",
    label: "Base64 解码",
    group: "编码解码",
    hint: "按指定字符编码做 Base64 解码。",
  },
];

export const TRANSFORM_GROUPS: TransformGroup[] = [
  "文本清理",
  "截取替换",
  "条件过滤",
  "编码解码",
];

export function transformOption(op: string): TransformOption | undefined {
  return TRANSFORM_OPTIONS.find((item) => item.op === op);
}

export function transformLabel(op: string): string {
  return transformOption(op)?.label ?? op;
}

export function createTransform(op: string): ManualTransform {
  switch (op) {
    case "regex_replace":
      return { op, pattern: "", replacement: "", ignore_case: false };
    case "replace_literals":
      return { op, values: {} };
    case "strip_prefix":
    case "strip_suffix":
      return { op, value: "", ignore_case: false };
    case "prefix":
    case "suffix":
      return { op, value: "" };
    case "reject_if":
    case "accept_if":
      return { op, pattern: "", ignore_case: false };
    case "max_length":
      return { op, value: 100 };
    case "html_encode":
      return { op, quote: true };
    case "url_encode":
      return { op, encoding: "utf-8", safe: "", plus_as_space: true };
    case "url_decode":
      return { op, encoding: "utf-8", plus_as_space: false };
    case "js_string_encode":
      return { op, escape_non_ascii: false };
    case "base64_encode":
    case "base64_decode":
      return { op, encoding: "utf-8", urlsafe: false };
    default:
      return { op };
  }
}
