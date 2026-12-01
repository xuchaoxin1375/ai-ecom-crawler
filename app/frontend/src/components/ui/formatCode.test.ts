import { describe, expect, it } from "vitest";
import { formatCode } from "./formatCode";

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

  it("leaves YAML and invalid JSON untouched", () => {
    expect(formatCode("a: 1\n", "yaml")).toBeNull();
    expect(formatCode("{broken", "json")).toBeNull();
  });
});
