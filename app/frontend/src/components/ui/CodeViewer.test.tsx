import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { vi } from "vitest";
import { setCodeTheme } from "../../lib/codeTheme";
import { CodeViewer } from "./CodeViewer";

// The real round-trip serializer is covered in formatCode.test.ts. Keep this
// component test light so it does not load the YAML library in every worker.
vi.mock("./formatYaml", () => ({
  formatYaml: (code: string) => `${code.trimEnd()}\n# beautified\n`,
}));

describe("CodeViewer", () => {
  it("renders the read-only editor and tracks its fold state", async () => {
    const { container } = render(
      <CodeViewer
        code={'rule_id: "fixture"\nroot:\n  a: 1\n  b: 2\n'}
        language="yaml"
        fileName="fixture.yaml"
        ariaLabel="规则源码 YAML"
      />,
    );

    expect(screen.getByRole("region", { name: "规则源码 YAML" })).toHaveTextContent(
      'rule_id: "fixture"',
    );
    await waitFor(() => {
      expect(container.querySelector(".cm-editor")).toHaveAttribute(
        "data-folded",
        "false",
      );
    });
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "在当前源码中查找" })).toBeEnabled();
    });

    const formatButton = await screen.findByRole("button", {
      name: "当前显示美化视图",
    });
    expect(formatButton).toHaveAttribute("aria-pressed", "true");
    expect(formatButton).toHaveTextContent("美化");
    expect(await screen.findByText(/只读 · 美化视图/)).toBeInTheDocument();

    fireEvent.click(formatButton);
    expect(formatButton).toHaveAttribute("aria-pressed", "false");
    expect(formatButton).toHaveTextContent("源码");
    expect(formatButton).toHaveAccessibleName("当前显示源码");
    expect(screen.getByText(/只读 · 源码/)).toBeInTheDocument();
  });

  it("falls back to plain text for oversized source", () => {
    const { container } = render(
      <CodeViewer
        code={"key: value\n".repeat(50000)}
        language="yaml"
        fileName="large.yaml"
        ariaLabel="大文件 YAML"
      />,
    );

    expect(screen.getByText(/内容较大，已切换为纯文本/)).toBeInTheDocument();
    expect(container.querySelector(".cm-editor")).not.toBeInTheDocument();
    expect(container.querySelector(".code-viewer-plain")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "在当前源码中查找" })).toBeDisabled();
  });

  it("formats JSON by default and toggles the raw view", async () => {
    render(
      <CodeViewer
        code={'{"a":1}'}
        language="json"
        fileName="fixture.json"
        ariaLabel="JSON 源码"
      />,
    );

    expect(await screen.findByText(/3 行/)).toBeInTheDocument();
    const formatButton = screen.getByRole("button", {
      name: "当前显示美化视图",
    });
    expect(formatButton).toHaveAttribute("aria-pressed", "true");
    expect(formatButton).toHaveTextContent("美化");

    fireEvent.click(formatButton);
    expect(await screen.findByText(/1 行/)).toBeInTheDocument();
    expect(formatButton).toHaveAttribute("aria-pressed", "false");
    expect(formatButton).toHaveTextContent("源码");
    expect(formatButton).toHaveAccessibleName("当前显示源码");
  });

  it("switches the code theme and persists it", async () => {
    setCodeTheme("light");
    const { container } = render(
      <CodeViewer
        code={'rule_id: "fixture"\n'}
        language="yaml"
        fileName="fixture.yaml"
        ariaLabel="主题测试 YAML"
      />,
    );
    const root = container.querySelector(".code-viewer") as HTMLElement;
    expect(root.dataset.codeTheme).toBe("light");
    const themeButton = screen.getByRole("button", {
      name: /切换代码高亮主题/,
    });
    expect(themeButton).toHaveAttribute("aria-pressed", "false");

    fireEvent.click(themeButton);
    await waitFor(() => expect(root.dataset.codeTheme).toBe("contrast"));
    expect(themeButton).toHaveAttribute("aria-pressed", "true");
    expect(window.localStorage.getItem("ecom.code-theme.v1")).toBe("contrast");

    fireEvent.click(themeButton);
    await waitFor(() => expect(root.dataset.codeTheme).toBe("light"));
    expect(themeButton).toHaveAttribute("aria-pressed", "false");
    setCodeTheme("light");
  });

  it("collapses secondary actions into a more menu on narrow screens", async () => {
    vi.stubGlobal(
      "matchMedia",
      vi.fn((query: string) => ({
        matches: query === "(max-width: 639px)",
        media: query,
        onchange: null,
        addEventListener: vi.fn(),
        removeEventListener: vi.fn(),
        addListener: vi.fn(),
        removeListener: vi.fn(),
        dispatchEvent: vi.fn(),
      })),
    );

    try {
      render(
        <CodeViewer
          code={'rule_id: "fixture"\n'}
          language="yaml"
          fileName="fixture.yaml"
          ariaLabel="窄屏源码"
        />,
      );

      expect(screen.getByRole("button", { name: "更多源码操作" })).toBeInTheDocument();
      expect(
        screen.queryByRole("button", { name: "在当前源码中查找" }),
      ).not.toBeInTheDocument();

      fireEvent.pointerDown(screen.getByRole("button", { name: "更多源码操作" }), {
        button: 0,
        pointerType: "mouse",
      });
      expect(await screen.findByRole("menuitem", { name: "查找" })).toBeInTheDocument();
      expect(screen.getByRole("menuitem", { name: "自动换行" })).toBeInTheDocument();
      expect(
        screen.getByRole("menuitem", { name: "切换到深色高对比" }),
      ).toBeInTheDocument();
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("counts logical lines with CRLF input", () => {
    render(
      <CodeViewer
        code={"a: 1\r\nb: 2\r\n"}
        language="yaml"
        fileName="crlf.yaml"
        ariaLabel="CRLF YAML"
      />,
    );

    expect(screen.getByText(/3 行/)).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "CRLF YAML" })).not.toHaveTextContent(
      "\r",
    );
  });
});
