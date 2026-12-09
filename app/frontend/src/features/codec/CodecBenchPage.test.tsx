import { fireEvent, render, screen, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { CodecBenchPage } from "./CodecBenchPage";

function inputBox(): HTMLTextAreaElement {
  return screen.getByLabelText("输入文本") as HTMLTextAreaElement;
}

function outputBox(): HTMLTextAreaElement {
  return screen.getByLabelText("输出结果") as HTMLTextAreaElement;
}

function typeInput(value: string) {
  fireEvent.change(inputBox(), { target: { value } });
}

function clickConvert() {
  fireEvent.click(screen.getByRole("button", { name: /转换/ }));
}

beforeEach(() => {
  localStorage.clear();
});

describe("CodecBenchPage", () => {
  it("auto-detects percent-encoded input on convert", () => {
    render(<CodecBenchPage />);
    typeInput("%E4%B8%AD%E6%96%87");
    clickConvert();
    expect(outputBox().value).toBe("中文");
  });

  it("fills the nested sample and combines decoding layers", () => {
    render(<CodecBenchPage />);
    fireEvent.click(screen.getByRole("button", { name: /示例/ }));
    expect(inputBox().value).toBe("caf%C3%A9+%5Cu4E2D%5Cu6587");
    expect(outputBox().value).toBe("café 中文");

    fireEvent.click(screen.getByRole("button", { name: /清空/ }));
    expect(inputBox().value).toBe("");
    expect(outputBox().value).toBe("");
  });

  it("encodes base64 in manual mode and swaps direction back", () => {
    render(<CodecBenchPage />);
    fireEvent.click(screen.getByRole("button", { name: "Base64" }));
    fireEvent.click(screen.getByRole("tab", { name: "编码" }));
    typeInput("中文 hello");
    clickConvert();
    expect(outputBox().value).toBe("5Lit5paHIGhlbGxv");

    fireEvent.click(screen.getByRole("button", { name: /交换/ }));
    expect(inputBox().value).toBe("5Lit5paHIGhlbGxv");
    clickConvert();
    expect(outputBox().value).toBe("中文 hello");
  });

  it("shows an inline error for invalid base64 instead of crashing", () => {
    render(<CodecBenchPage />);
    fireEvent.click(screen.getByRole("button", { name: "Base64" }));
    typeInput("!!!not-base64!!!");
    clickConvert();
    expect(outputBox().value).toBe("");
    expect(screen.getByText(/不是有效的 Base64/)).toBeInTheDocument();
  });

  it("computes the MD5 row in hash mode", () => {
    render(<CodecBenchPage />);
    fireEvent.click(screen.getByRole("button", { name: "哈希" }));
    typeInput("abc");
    clickConvert();
    expect(screen.getByText("900150983cd24fb0d6963f7d28e17f72")).toBeInTheDocument();
  });

  it("previews decoded HTML by pasting the result into the preview tab", () => {
    render(<CodecBenchPage />);
    fireEvent.click(screen.getByRole("button", { name: "HTML 实体" }));
    fireEvent.click(screen.getByRole("button", { name: /示例/ }));
    const decoded = outputBox().value;
    expect(decoded).toBe("Tom & Jerry <3 中文");

    fireEvent.click(screen.getByRole("button", { name: "HTML 预览" }));
    typeInput(decoded);
    const frame = screen.getByTitle("输入 HTML 预览") as HTMLIFrameElement;
    expect(frame.hasAttribute("sandbox")).toBe(true);
    expect(frame.srcdoc).toContain("Tom & Jerry <3 中文");
  });

  it("previews the raw HTML snippet typed in the input directly", () => {
    render(<CodecBenchPage />);
    typeInput("<p>Tom &amp; Jerry</p>");
    // 未经模式转换即可预览输入原文（与输出预览同为无脚本沙箱）。
    fireEvent.click(screen.getByRole("button", { name: /预览输入/ }));
    const frame = screen.getByTitle("输入 HTML 预览") as HTMLIFrameElement;
    expect(frame.hasAttribute("sandbox")).toBe(true);
    expect(frame.getAttribute("referrerpolicy")).toBe("no-referrer");
    expect(frame.srcdoc).toContain("<p>Tom &amp; Jerry</p>");
  });

  it("keeps preview inside the HTML preview tab and enlarges it in a popup dialog", async () => {
    render(<CodecBenchPage />);
    // 编解码视图不单独挂预览卡片：无放大按钮，转换桥在场。
    expect(screen.queryByRole("button", { name: "放大预览" })).toBeNull();
    expect(screen.getByRole("button", { name: "转换" })).toBeInTheDocument();

    typeInput("<p>放大查看</p>");
    fireEvent.click(screen.getByRole("button", { name: /预览输入/ }));
    // 进入「HTML 预览」页签：转换桥消失，且没有来源切换按钮（只渲染左侧输入）。
    expect(screen.queryByRole("button", { name: "转换" })).toBeNull();
    expect(screen.queryByRole("button", { name: /输出 HTML/ })).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: "放大预览" }));
    const dialog = await screen.findByRole("dialog");
    const frame = within(dialog).getByTitle("放大 HTML 预览") as HTMLIFrameElement;
    expect(frame.hasAttribute("sandbox")).toBe(true);
    expect(frame.srcdoc).toContain("<p>放大查看</p>");
    fireEvent.click(screen.getByRole("button", { name: "关闭放大预览" }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("opens help in a dialog from the header button and renders markdown", async () => {
    render(<CodecBenchPage />);
    expect(screen.queryByRole("dialog")).toBeNull();

    fireEvent.click(screen.getByRole("button", { name: /使用说明/ }));
    const dialog = await screen.findByRole("dialog");
    expect(dialog).toBeInTheDocument();
    expect(screen.getByRole("heading", { name: "与采集规则的关系" })).toBeVisible();
    const codes = [...dialog.querySelectorAll(".agent-markdown code")].map(
      (el) => el.textContent,
    );
    expect(codes).toContain("\\uXXXX");
    expect(codes).toContain("url_decode");
    expect(codes).toContain("sandbox");
    expect(codes).toContain("&#20320;");

    fireEvent.click(screen.getByRole("button", { name: "关闭使用说明" }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("shows HTML entity examples as inline code in the html mode hint", () => {
    render(<CodecBenchPage />);
    fireEvent.click(screen.getByRole("button", { name: /HTML 实体/ }));
    const hintCodes = [...document.querySelectorAll(".codec-hints code")].map(
      (el) => el.textContent,
    );
    // 示例须以代码文本原样呈现（&#20320; 不得被浏览器解码成字符裸显）。
    expect(hintCodes).toContain("&#20320;");
    expect(hintCodes).toContain("&copy;");
  });

  it("does not duplicate the app theme switch inside the page", () => {
    render(<CodecBenchPage />);
    // 主题只在页眉全局切换（默认跟随系统），本页不再重复设置局部主题。
    expect(screen.queryByRole("tablist", { name: "主题" })).toBeNull();
    expect(screen.queryByRole("tab", { name: /跟随系统/ })).toBeNull();
    expect(screen.queryByRole("tab", { name: /深色/ })).toBeNull();
  });

  it("persists mode settings without persisting input text", () => {
    render(<CodecBenchPage />);
    fireEvent.click(screen.getByRole("button", { name: "Hex" }));
    typeInput("secret-sample");
    const stored = JSON.parse(localStorage.getItem("ecom.codec.v1") ?? "{}") as {
      mode?: string;
      input?: string;
    };
    expect(stored.mode).toBe("hex");
    expect(stored.input).toBeUndefined();
  });
});
