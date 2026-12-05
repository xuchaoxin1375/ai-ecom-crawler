import { describe, expect, it } from "vitest";
import { copyRowAsCsv, isCompleteHttpUrl } from "./csvSearch";

describe("csvSearch", () => {
  it("recognizes only complete http(s) URLs", () => {
    expect(isCompleteHttpUrl("https://example.test/p/1")).toBe(true);
    expect(isCompleteHttpUrl("http://example.test")).toBe(true);
    expect(isCompleteHttpUrl("ftp://example.test/p/1")).toBe(false);
    expect(isCompleteHttpUrl("/p/1")).toBe(false);
    expect(isCompleteHttpUrl("example.test/p/1")).toBe(false);
    expect(isCompleteHttpUrl("")).toBe(false);
  });

  it("copies one CSV row with escaping and formula protection", () => {
    const columns = ["name", "description", "price_amount"];
    const text = copyRowAsCsv(
      {
        name: 'Robe, "été"',
        description: "ligne 1\nligne 2",
        price_amount: "=1+1",
      },
      columns,
    );
    expect(text).toBe('"Robe, ""été""","ligne 1\nligne 2",\'=1+1');
  });
});
