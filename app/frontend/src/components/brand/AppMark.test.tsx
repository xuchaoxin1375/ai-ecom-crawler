import { render } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { AppMark } from "./AppMark";

describe("AppMark", () => {
  it("uses the shared spider favicon as a decorative image", () => {
    const { container } = render(<AppMark className="h-6 w-6" />);
    const image = container.querySelector("img");

    expect(image).not.toBeNull();
    expect(image).toHaveAttribute("src", "/favicon.svg?v=4");
    expect(image).toHaveAttribute("alt", "");
    expect(image).toHaveClass("h-6", "w-6");
  });
});
