import { render, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { ToolChange } from "../../lib/api";
import { AgentDiff } from "./AgentActivityRows";

const change: ToolChange = {
  path: "out/rule.yaml",
  additions: 1,
  deletions: 1,
  truncated: false,
  hunks: [
    {
      header: "@@ -1,2 +1,2 @@",
      lines: [
        { type: "context", old_line: 1, new_line: 1, text: "site: demo" },
        { type: "remove", old_line: 2, new_line: null, text: "  name: old" },
        { type: "add", old_line: null, new_line: 2, text: "  name: new" },
      ],
    },
  ],
};

describe("AgentDiff", () => {
  it("keeps line semantics and adds Shiki colors", async () => {
    render(<AgentDiff change={change} />);

    const group = screen.getByRole("group", { name: /rule.yaml/ });
    expect(screen.getByText("yaml")).toBeInTheDocument();
    expect(group.textContent).toContain("name: old");
    expect(group.textContent).toContain("name: new");

    await waitFor(
      () => {
        expect(group.querySelector('span[style*="color"]')).not.toBeNull();
      },
      { timeout: 10000 },
    );
  }, 15000);
});
