import { fireEvent, render, screen } from "@testing-library/react";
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
    fireEvent.click(screen.getByRole("tab", { name: "Base64" }));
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
    fireEvent.click(screen.getByRole("tab", { name: "Base64" }));
    typeInput("!!!not-base64!!!");
    clickConvert();
    expect(outputBox().value).toBe("");
    expect(screen.getByText(/不是有效的 Base64/)).toBeInTheDocument();
  });

  it("computes the MD5 row in hash mode", () => {
    render(<CodecBenchPage />);
    fireEvent.click(screen.getByRole("tab", { name: "哈希" }));
    typeInput("abc");
    clickConvert();
    expect(screen.getByText("900150983cd24fb0d6963f7d28e17f72")).toBeInTheDocument();
  });

  it("previews decoded HTML in a sandboxed iframe", () => {
    render(<CodecBenchPage />);
    fireEvent.click(screen.getByRole("tab", { name: "HTML 实体" }));
    fireEvent.click(screen.getByRole("button", { name: /示例/ }));
    expect(outputBox().value).toBe("Tom & Jerry <3 中文");

    fireEvent.click(screen.getByRole("button", { name: /预览/ }));
    const frame = screen.getByTitle("HTML 预览") as HTMLIFrameElement;
    expect(frame.hasAttribute("sandbox")).toBe(true);
    expect(frame.srcdoc).toContain("Tom & Jerry <3 中文");
  });

  it("keeps help collapsed by default and renders markdown when expanded", () => {
    render(<CodecBenchPage />);
    const trigger = screen.getByRole("button", { name: /查看说明/ });
    expect(trigger).toHaveAttribute("aria-expanded", "false");
    const hiddenCode = [...document.querySelectorAll(".agent-markdown code")][0];
    if (hiddenCode) expect(hiddenCode).not.toBeVisible();

    fireEvent.click(trigger);
    expect(screen.getByRole("button", { name: /收起说明/ })).toHaveAttribute(
      "aria-expanded",
      "true",
    );
    expect(screen.getByRole("heading", { name: "与采集规则的关系" })).toBeVisible();
    const codes = [...document.querySelectorAll(".agent-markdown code")].map(
      (el) => el.textContent,
    );
    expect(codes).toContain("\\uXXXX");
    expect(codes).toContain("url_decode");
    expect(codes).toContain("sandbox");
    expect(codes).toContain("&#20320;");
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
    fireEvent.click(screen.getByRole("tab", { name: "Hex" }));
    typeInput("secret-sample");
    const stored = JSON.parse(localStorage.getItem("ecom.codec.v1") ?? "{}") as {
      mode?: string;
      input?: string;
    };
    expect(stored.mode).toBe("hex");
    expect(stored.input).toBeUndefined();
  });
});
