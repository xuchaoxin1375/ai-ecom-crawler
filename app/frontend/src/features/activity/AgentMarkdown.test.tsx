import { render, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AgentMarkdown } from "./AgentMarkdown";

describe("AgentMarkdown", () => {
  it("renders fenced code with line numbers and Shiki colors", async () => {
    const { container } = render(
      <AgentMarkdown text={"```yaml\nsite: demo\nfields:\n  name: h1\n```"} />,
    );

    const body = container.querySelector('[data-streamdown="code-block-body"]');
    expect(body).not.toBeNull();
    const code = body?.querySelector("code");
    expect(code?.className).toMatch(/counter/);

    await waitFor(
      () => {
        expect(body?.querySelector('span[style*="--sdm-c"]')).not.toBeNull();
      },
      { timeout: 10000 },
    );
  }, 15000);

  it("keeps line numbers for a fence without a language", () => {
    const { container } = render(<AgentMarkdown text={"```\nalpha\nbeta\n```"} />);

    const body = container.querySelector('[data-streamdown="code-block-body"]');
    expect(body).not.toBeNull();
    expect(body?.querySelector("code")?.className).toMatch(/counter/);
  });
});
