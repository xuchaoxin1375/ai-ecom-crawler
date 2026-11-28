import { describe, expect, it } from "vitest";
import { attributeValueCount, parseAttributeGroups } from "./attributes";

describe("attribute parsing", () => {
  it("parses groups and values from the compatibility string", () => {
    expect(parseAttributeGroups("Taille#S|M~Couleur#Rouge|Bleu")).toEqual([
      { name: "Taille", values: ["S", "M"] },
      { name: "Couleur", values: ["Rouge", "Bleu"] },
    ]);
  });

  it("keeps escaped separators and backslashes inside values", () => {
    expect(parseAttributeGroups("Size#S\\|M~Color#Red\\\\Blue")).toEqual([
      { name: "Size", values: ["S|M"] },
      { name: "Color", values: ["Red\\Blue"] },
    ]);
    expect(parseAttributeGroups("Col\\#or#Pa\\~le")).toEqual([
      { name: "Col#or", values: ["Pa~le"] },
    ]);
  });

  it("skips empty and malformed groups without losing valid ones", () => {
    expect(parseAttributeGroups("Size#S|M~broken~Color#~Fit#")).toEqual([
      { name: "Size", values: ["S", "M"] },
    ]);
  });

  it("returns no groups for blank input", () => {
    expect(parseAttributeGroups("")).toEqual([]);
    expect(parseAttributeGroups("   ")).toEqual([]);
  });

  it("counts values across groups", () => {
    const groups = parseAttributeGroups("Taille#S|M~Couleur#Rouge|Bleu");
    expect(attributeValueCount(groups)).toBe(4);
    expect(attributeValueCount([])).toBe(0);
  });
});
