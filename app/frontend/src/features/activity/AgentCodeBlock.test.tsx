import { render, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AgentCodeBlock } from "./AgentCodeBlock";
import { languageFromPath, normalizeCodeLanguage } from "./agentCode";

describe("AgentCodeBlock", () => {
  it("renders line numbers, file metadata and Shiki colors", async () => {
    render(
      <AgentCodeBlock
        code={"site: demo\nfields:\n  name: h1\n"}
        language="yaml"
        fileName="out/rule.yaml"
        lineCount={3}
        additions={3}
        deletions={0}
      />,
    );

    const block = screen.getByRole("group", { name: /rule.yaml/ });
    expect(block.className).toContain("isolate");
    expect(block.querySelector('span[aria-hidden="true"]')?.className).not.toContain(
      "border-r",
    );
    expect(within(block).getByText("1")).toBeInTheDocument();
    expect(within(block).getByText("2")).toBeInTheDocument();
    expect(within(block).getByText("3")).toBeInTheDocument();
    expect(within(block).getByText("+3")).toBeInTheDocument();
    expect(within(block).getByText("−0")).toBeInTheDocument();

    await waitFor(
      () => {
        expect(block.querySelector('span[style*="color"]')).not.toBeNull();
      },
      { timeout: 10000 },
    );
  });

  it("keeps line numbers and a plain fallback for an unknown language", () => {
    render(
      <AgentCodeBlock
        code={"alpha\nbeta"}
        language={null}
        fileName="work/blob.bin"
        lineCount={2}
      />,
    );

    const block = screen.getByRole("group", { name: /blob.bin/ });
    expect(within(block).getByText("1")).toBeInTheDocument();
    expect(within(block).getByText("2")).toBeInTheDocument();
    expect(within(block).getByText("alpha")).toBeInTheDocument();
    expect(block.querySelector('span[style*="color"]')).toBeNull();
  });

  it("marks a truncated preview", () => {
    render(
      <AgentCodeBlock
        code={"one\ntwo"}
        language="yaml"
        fileName="out/rule.yaml"
        lineCount={40}
        truncated
      />,
    );

    expect(screen.getByText(/代码预览已截断/)).toBeInTheDocument();
    expect(screen.getByText(/40 行（已截断）/)).toBeInTheDocument();
  });

  it("maps file extensions and plain languages", () => {
    expect(languageFromPath("out/rule.yaml")).toBe("yaml");
    expect(languageFromPath("work/fetch.py")).toBe("python");
    expect(languageFromPath("src/App.tsx")).toBe("tsx");
    expect(languageFromPath("work/blob.bin")).toBeNull();
    expect(normalizeCodeLanguage("text")).toBeNull();
    expect(normalizeCodeLanguage("YAML")).toBe("yaml");
  });
});
