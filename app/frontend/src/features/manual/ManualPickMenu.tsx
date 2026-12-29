import { useEffect, useRef, useState } from "react";
import { X } from "lucide-react";
import { Button } from "../../components/ui/Button";
import { Select } from "../../components/ui/Input";
import type { PickerFieldPayload } from "./manualPicker";

export type PickChoiceKind = "text" | "link" | "image" | "html" | "attr";

export interface PickChoice {
  kind: PickChoiceKind;
  attr?: string;
  label: string;
}

interface ManualPickMenuProps {
  pick: PickerFieldPayload;
  hasCurrentField: boolean;
  currentFieldLabel: string;
  currentFieldSourceCount: number;
  pending: {
    choiceLabel: string;
    onReplace: () => void;
    onAppend: () => void;
    onBack: () => void;
  } | null;
  onChoose: (choice: PickChoice) => void;
  onCancel: () => void;
}

function choiceLabel(
  hasCurrentField: boolean,
  kind: PickChoiceKind,
  attr?: string,
): string {
  const name =
    kind === "text"
      ? "文本"
      : kind === "link"
        ? "链接地址"
        : kind === "image"
          ? "图片地址"
          : kind === "html"
            ? "HTML"
            : `属性 ${attr ?? ""}`;
  return hasCurrentField ? `使用${name}` : `新建字段：${name}`;
}

export function ManualPickMenu({
  pick,
  hasCurrentField,
  currentFieldLabel,
  currentFieldSourceCount,
  pending,
  onChoose,
  onCancel,
}: ManualPickMenuProps) {
  const attrs = pick.attrs ?? [];
  const [attr, setAttr] = useState(attrs[0]?.name ?? "");
  const containerRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    function onKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        event.preventDefault();
        event.stopPropagation();
        onCancel();
      }
    }
    window.addEventListener("keydown", onKeyDown, true);
    return () => window.removeEventListener("keydown", onKeyDown, true);
  }, [onCancel]);

  useEffect(() => {
    containerRef.current
      ?.querySelector<HTMLElement>('[data-pick-autofocus="true"]')
      ?.focus();
  }, [pending, pick]);

  if (pending) {
    return (
      <div
        ref={containerRef}
        role="group"
        aria-label="点选菜单"
        className="space-y-2 rounded-control border border-accent/30 bg-accent-soft/30 p-2.5 text-xs"
      >
        <div className="flex items-start justify-between gap-2">
          <div className="min-w-0">
            <p className="font-medium text-ink">来源写入方式</p>
            <p className="mt-0.5 text-[11px] leading-4 text-ink-2">
              当前字段「{currentFieldLabel}」已有 {currentFieldSourceCount} 条来源。将「
              {pending.choiceLabel}」写入前请明确选择替换或追加，不会静默覆盖已有来源。
            </p>
          </div>
          <Button size="sm" variant="ghost" onClick={pending.onBack}>
            返回
          </Button>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <Button
            data-pick-autofocus="true"
            size="sm"
            variant="secondary"
            onClick={pending.onReplace}
          >
            替换首个来源
          </Button>
          <Button size="sm" variant="primary" onClick={pending.onAppend}>
            追加为回退来源
          </Button>
        </div>
      </div>
    );
  }

  const options: Array<{ key: string; label: string; choice: PickChoice }> = [];
  if (pick.text) {
    options.push({
      key: "text",
      label: choiceLabel(hasCurrentField, "text"),
      choice: { kind: "text", label: "文本" },
    });
  }
  if (pick.link) {
    options.push({
      key: "link",
      label: choiceLabel(hasCurrentField, "link"),
      choice: { kind: "link", label: "链接地址" },
    });
  }
  if (pick.image) {
    options.push({
      key: "image",
      label: choiceLabel(hasCurrentField, "image"),
      choice: { kind: "image", label: "图片地址" },
    });
  }
  if (pick.html) {
    options.push({
      key: "html",
      label: choiceLabel(hasCurrentField, "html"),
      choice: { kind: "html", label: "HTML" },
    });
  }

  return (
    <div
      ref={containerRef}
      role="group"
      aria-label="点选菜单"
      className="space-y-2 rounded-control border border-accent/30 bg-accent-soft/30 p-2.5 text-xs"
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="font-medium text-ink">
            {hasCurrentField
              ? `为字段「${currentFieldLabel}」选择取值`
              : "当前没有选中字段：新建字段"}
          </p>
          <p className="mt-0.5 break-words text-[11px] leading-4 text-ink-2">
            &lt;{pick.tag}&gt; ·{" "}
            {pick.text ? `文本“${pick.text.slice(0, 80)}”` : "（无文本）"}
          </p>
          <p className="mt-0.5 break-all font-mono text-[10px] text-ink-3">
            行内相对选择器：{pick.selector}
          </p>
          {hasCurrentField ? (
            <p className="mt-0.5 text-[10px] leading-4 text-ink-3">
              将写入当前字段；如需新增字段，请先点击左侧「添加字段」再在页面中选字段。
            </p>
          ) : null}
        </div>
        <Button size="sm" variant="ghost" aria-label="取消点选" onClick={onCancel}>
          <X size={13} aria-hidden="true" />
          取消
        </Button>
      </div>
      <div className="flex flex-wrap items-center gap-1.5">
        {options.map((option, index) => (
          <Button
            key={option.key}
            data-pick-autofocus={!hasCurrentField && index === 0 ? "true" : undefined}
            size="sm"
            variant="secondary"
            onClick={() => onChoose(option.choice)}
          >
            {option.label}
          </Button>
        ))}
        {attrs.length ? (
          <div className="flex flex-wrap items-center gap-1.5">
            <Select
              aria-label="选择元素属性"
              className="h-8 w-[132px] px-2 font-mono text-xs"
              value={attr}
              onChange={(event) => setAttr(event.target.value)}
            >
              {attrs.map((item) => (
                <option key={item.name} value={item.name}>
                  {item.name}
                  {item.value ? ` = ${item.value.slice(0, 18)}` : ""}
                </option>
              ))}
            </Select>
            <Button
              size="sm"
              variant="secondary"
              disabled={!attr}
              onClick={() =>
                onChoose({
                  kind: "attr",
                  attr,
                  label: `属性 ${attr}`,
                })
              }
            >
              {choiceLabel(hasCurrentField, "attr", attr)}
            </Button>
          </div>
        ) : null}
        {!options.length && !attrs.length ? (
          <p className="text-[11px] text-ink-3">该元素没有可取的值或属性。</p>
        ) : null}
      </div>
    </div>
  );
}
