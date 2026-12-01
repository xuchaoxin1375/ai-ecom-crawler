import { render, screen } from "@testing-library/react";
import { vi } from "vitest";

vi.mock("./codeMirrorRuntime", () => ({
  mountReadOnlyEditor: () => {
    throw new Error("editor runtime unavailable");
  },
}));

import { CodeViewer } from "./CodeViewer";

describe("CodeViewer fallback", () => {
  it("keeps plain text and copy when the editor runtime fails", async () => {
    render(
      <CodeViewer
        code={'rule_id: "fixture"\n'}
        language="yaml"
        fileName="fixture.yaml"
        ariaLabel="规则源码 YAML"
      />,
    );

    expect(await screen.findByText(/源码视图加载失败/)).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "规则源码 YAML" })).toHaveTextContent(
      'rule_id: "fixture"',
    );
    expect(screen.getByRole("button", { name: "在当前源码中查找" })).toBeDisabled();
    expect(screen.getByRole("button", { name: "复制" })).toBeEnabled();
  });
});
