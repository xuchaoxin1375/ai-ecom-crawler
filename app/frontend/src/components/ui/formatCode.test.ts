import { describe, expect, it } from "vitest";
import { formatCode } from "./formatCode";
import { formatYaml } from "./formatYaml";

describe("formatCode", () => {
  it("pretty-prints JSON", () => {
    expect(formatCode('{"a":1,"b":[2,3]}', "json")).toBe(
      '{\n  "a": 1,\n  "b": [\n    2,\n    3\n  ]\n}',
    );
  });

  it("formats block HTML and keeps inline runs together", () => {
    expect(
      formatCode("<ul><li><i></i> A</li><li><strong>B</strong></li></ul>", "html"),
    ).toBe("<ul>\n  <li><i></i> A</li>\n  <li><strong>B</strong></li>\n</ul>");
  });

  it("leaves YAML to the lazy formatter and rejects invalid JSON", () => {
    expect(formatCode("a: 1\n", "yaml")).toBeNull();
    expect(formatCode("{broken", "json")).toBeNull();
  });
});

describe("formatYaml", () => {
  it("keeps comments, anchors, key order and block scalars", () => {
    const source = `# top comment
schema_version: '1.4'
rule_id: task-demo
anchors: &defaults
  timeout: 30
site: &site
  name: Demo # inline comment
  entry: https://example.com
copy: &copy
  <<: *site
  note: |
    line one
    line two
`;

    const formatted = formatYaml(source);

    expect(formatted).not.toBeNull();
    expect(formatted).toContain("# top comment");
    expect(formatted).toContain("# inline comment");
    expect(formatted).toContain("&defaults");
    expect(formatted).toContain("&site");
    expect(formatted).toContain("<<: *site");
    expect(formatted).toContain("note: |");
    expect(formatted?.indexOf("schema_version")).toBeLessThan(
      formatted?.indexOf("rule_id") ?? -1,
    );
    expect(formatted?.indexOf("rule_id")).toBeLessThan(
      formatted?.indexOf("anchors") ?? -1,
    );
  });

  it("returns null for invalid YAML so the viewer can stay on source", () => {
    expect(formatYaml("root: [unclosed\n")).toBeNull();
  });

  it("returns null for empty output", () => {
    expect(formatYaml("")).toBeNull();
  });
});
