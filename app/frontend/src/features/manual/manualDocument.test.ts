import { describe, expect, it } from "vitest";
import type { ManualDocument } from "../../lib/api";
import {
  buildManualYaml,
  effectiveKeyFields,
  makeSourceFromChoice,
  validateManualDocument,
} from "./manualDocument";

function baseDocument(overrides: Partial<ManualDocument> = {}): ManualDocument {
  return {
    schema_version: "manual-v1",
    kind: "manual-experiment",
    rule_id: "task-n-1",
    fetch: { engine: "static" },
    record: { mode: "rows", selector: "ul.products > li.card" },
    fields: {
      name: {
        label: "名称",
        type: "text",
        required: true,
        output: "名称",
        sources: [{ type: "css_text", selector: ".title" }],
        transforms: [{ op: "trim" }],
      },
    },
    advance: { type: "none" },
    output: { format: "csv" },
    ...overrides,
  };
}

describe("manualDocument helpers", () => {
  it("validates basic document structure and transform parameters", () => {
    expect(validateManualDocument(baseDocument())).toEqual([]);
    const invalid = baseDocument();
    invalid.fields.name.transforms = [
      { op: "regex_replace", pattern: "([", replacement: "", ignore_case: false },
    ];
    expect(
      validateManualDocument(invalid).some(
        (issue) => issue.path === "fields.name.transforms[0].pattern",
      ),
    ).toBe(true);
    const badLength = baseDocument();
    badLength.fields.name.transforms = [{ op: "max_length", value: 0 }];
    expect(
      validateManualDocument(badLength).some(
        (issue) => issue.code === "INVALID_TRANSFORM",
      ),
    ).toBe(true);
    const xpath = baseDocument();
    xpath.fields.name.sources = [{ type: "xpath_text", xpath: "//h3" }];
    expect(
      validateManualDocument(xpath).some((issue) => issue.code === "INVALID_SELECTOR"),
    ).toBe(true);
  });

  it("reports duplicate output columns and incomplete sources", () => {
    const doc = baseDocument();
    doc.fields.link = {
      label: "链接",
      type: "url",
      required: false,
      output: "名称",
      sources: [{ type: "css_attr", selector: "a", attr: "href" }],
      transforms: [],
    };
    const issues = validateManualDocument(doc);
    expect(issues.some((issue) => issue.code === "DUPLICATE_OUTPUT")).toBe(true);
    doc.fields.link.output = "链接";
    doc.fields.link.sources = [{ type: "css_text", selector: "" }];
    expect(
      validateManualDocument(doc).some(
        (issue) => issue.path === "fields.link.sources[0].selector",
      ),
    ).toBe(true);
  });

  it("derives key fields, builds yaml and builds picked sources", () => {
    const doc = baseDocument();
    doc.fields.link = {
      label: "链接",
      type: "url",
      required: false,
      output: "链接",
      sources: [{ type: "css_attr", selector: "a", attr: "href" }],
      transforms: [],
    };
    expect(effectiveKeyFields(doc)).toEqual(["link"]);
    expect(buildManualYaml(doc)).toContain("schema_version: manual-v1");
    const source = makeSourceFromChoice(
      {
        selector: "a.product-link",
        rowIndex: 1,
        tag: "a",
        text: "Voir",
        html: "Voir",
        link: { selector: "a.product-link", href: "https://shop.example/p/1" },
        image: null,
        attrs: [{ name: "href", value: "/p/1" }],
      },
      { kind: "link", label: "链接地址" },
    );
    expect(source).toEqual({
      source: {
        type: "css_attr",
        selector: "a.product-link",
        attr: "href",
        absolute: true,
      },
      fieldType: "url",
      addTrim: false,
    });
  });
});
